"""AGORA Gemini engine: news-specific historical selection and persona-consistent simulation.

Uses a configurable AI provider chain for isolated editorial roles:
1) shortlist 5–8 possible historical figures;
2) independently verify the relevance of every candidate and select exactly two;
3) generate one event-specific opinion per selected person, plus a short debate verdict.

The module never publishes. Normal output is an opinion, not historical roleplay; deterministic output is reserved for emergency use after a validated pair exists.
"""
import ast
import json
import logging
import os
import re
import time
from urllib.parse import urlparse

import requests

from ai_usage_telemetry import record_usage, set_usage_context, mark_last_usage_outcome

from gemini_budget import mark_http_429, gemini_unavailable
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from agora_historical_matching import match_figure
from world_shards.ai_gateway import cloudflare_quota_exhausted, mark_cloudflare_quota_exhausted
from world_shards.provider_errors import is_cloudflare_daily_quota_exhausted

DEFAULT_MODEL = "gemini-3.8-flash"
API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
TIMEOUT_SECONDS = 90
MAX_ATTEMPTS = 1
DIMENSIONS = ("position",)
LOGGER = logging.getLogger(__name__)


class GeminiError(RuntimeError):
    """Gemini request or response validation failed."""


def _safe_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _extract_first_object(raw):
    """Extract the first balanced object, including Python-style quoted keys."""
    text = str(raw or "").strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = text[len(fence):].strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    if text.endswith(fence):
        text = text[:-len(fence)].strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    start = text.find("{")
    if start < 0:
        return text
    depth = 0
    quote = None
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return text[start:]


def _schema_contract_text(system_instruction, response_schema):
    """Give OpenAI-compatible fallback providers the exact operation schema."""
    if not isinstance(response_schema, dict):
        return system_instruction
    return (
        str(system_instruction or "").rstrip()
        + "\n\nKÖTELEZŐ VÁLASZSZERZŐDÉS: pontosan az alábbi JSON-sémának megfelelő objektumot adj vissza. "
        "Minden required mező kötelező, nem lehet üres vagy kihagyott. Ne használj más mezőnevet, "
        "ne csomagold át sections/data/result objektumba. A JSON-on kívül ne írj semmit.\n"
        + _safe_json(response_schema)
    )


def _validate_response_schema(value, schema, path="$"):
    """Validate required keys and nested JSON types for every provider."""
    if not isinstance(schema, dict):
        return
    expected = str(schema.get("type") or "").upper()
    type_map = {
        "OBJECT": dict, "ARRAY": list, "STRING": str, "BOOLEAN": bool,
        "INTEGER": int, "NUMBER": (int, float),
    }
    expected_type = type_map.get(expected)
    if expected_type and (
        not isinstance(value, expected_type)
        or (expected == "INTEGER" and isinstance(value, bool))
        or (expected == "NUMBER" and isinstance(value, bool))
    ):
        raise GeminiError(f"{path}: a válasz típusa nem felel meg a sémának (elvárt: {expected}).")
    if expected == "OBJECT":
        for key in schema.get("required") or []:
            if key not in value:
                raise GeminiError(f"{path}: hiányzik a kötelező '{key}' mező.")
        for key, child_schema in (schema.get("properties") or {}).items():
            if key in value:
                _validate_response_schema(value[key], child_schema, f"{path}.{key}")
    elif expected == "ARRAY" and schema.get("items"):
        for index, item in enumerate(value):
            _validate_response_schema(item, schema["items"], f"{path}[{index}]")


def _parse_json_object(raw, provider_name):
    """Parse strict JSON, then safely recover common Python-literal model output."""
    candidate = _extract_first_object(raw)
    errors = []
    try:
        parsed = json.loads(candidate)
    except (TypeError, json.JSONDecodeError) as exc:
        errors.append(str(exc))
        try:
            parsed = ast.literal_eval(candidate)
        except (ValueError, SyntaxError) as literal_error:
            errors.append(str(literal_error))
            quoted_keys = re.sub(
                r'([{\[,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:',
                r'\1"\2":',
                candidate,
            )
            try:
                parsed = json.loads(quoted_keys)
            except (TypeError, json.JSONDecodeError):
                try:
                    parsed = ast.literal_eval(quoted_keys)
                except (ValueError, SyntaxError) as final_error:
                    errors.append(str(final_error))
                    preview = candidate[:500].replace("\n", " ")
                    raise GeminiError(
                        f"{provider_name} nem adott feldolgozható JSON-objektumot. "
                        f"Parser hibák: {' | '.join(errors)}. Válaszkezdet: {preview}"
                    ) from final_error
    if not isinstance(parsed, dict):
        raise GeminiError(f"{provider_name} JSON-válaszának objektumnak kell lennie.")
    return parsed


class GeminiClient:
    def __init__(
        self, api_key=None, model=None, session=None, sleep=time.sleep,
        fallback_model=None,
    ):
        set_usage_context(section_code="agora", edition_date=os.getenv("EDITION_DATE"), operation="agora_editorial")
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        self.fallback_model = (
            fallback_model or os.getenv("GEMINI_FALLBACK_MODEL") or ""
        ).strip()
        self.session = session or requests.Session()
        self.sleep = sleep
        self.last_used_model = None
        self.last_attempted_model = None
        self.cloudflare_account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
        self.cloudflare_api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        self.cloudflare_model = os.getenv(
            "CLOUDFLARE_TEXT_MODEL",
            "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        ).strip()
        if not self.api_key and not (self.cloudflare_account_id and self.cloudflare_api_token) and not groq_configured():
            raise GeminiError(
                "Sem Gemini-, sem Cloudflare-, sem Groq-hitelesítés nincs beállítva."
            )

    def _generate_cloudflare_json(self, system_instruction, payload, response_schema=None):
        if not self.cloudflare_account_id or not self.cloudflare_api_token:
            raise GeminiError(
                "A Gemini nem használható, és a Cloudflare Workers AI tartalék-hitelesítése hiányzik."
            )
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{self.cloudflare_account_id}"
            f"/ai/run/{self.cloudflare_model}"
        )
        request_payload = {
            "messages": [
                {
                    "role": "system",
                    "content": (
                        _schema_contract_text(system_instruction, response_schema)
                + "\n\nReturn exactly one valid JSON object. "
                        "Do not use Markdown fences or add commentary."
                    ),
                },
                {"role": "user", "content": _safe_json(payload)},
            ],
            "max_tokens": 8192,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        self.last_attempted_model = f"cloudflare:{self.cloudflare_model}"
        started_at = time.monotonic()
        try:
            response = self.session.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.cloudflare_api_token}",
                    "Content-Type": "application/json",
                },
                json=request_payload,
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            error_response = getattr(exc, "response", None)
            error_detail = (getattr(error_response, "text", "") or str(exc))[:1200]
            error_payload = None
            if error_response is not None:
                try:
                    error_payload = error_response.json()
                except (ValueError, TypeError, AttributeError):
                    error_payload = None
            record_usage("cloudflare", self.cloudflare_model, status="provider_error", error=error_detail)
            if is_cloudflare_daily_quota_exhausted(payload=error_payload, detail=error_detail):
                mark_cloudflare_quota_exhausted(error_detail)
                LOGGER.error(
                    "AGORA: Cloudflare napi Workers AI keret kimerült; a szolgáltató "
                    "a mai napon kihagyásra kerül."
                )
            raise GeminiError(f"Cloudflare Workers AI tartalékmodell hálózati/API-hibája: {error_detail}") from exc
        if data.get("success") is False:
            error_payload = data.get("errors") or data
            error_detail = _safe_json(error_payload)[:1200]
            record_usage("cloudflare", self.cloudflare_model, status="provider_error", error=error_detail)
            if is_cloudflare_daily_quota_exhausted(payload=data, detail=error_detail):
                mark_cloudflare_quota_exhausted(error_detail)
                LOGGER.error(
                    "AGORA: Cloudflare napi Workers AI keret kimerült (success=false); "
                    "a szolgáltató a mai napon kihagyásra kerül."
                )
            raise GeminiError("Cloudflare Workers AI tartalékmodell-hiba: " + error_detail)
        result = data.get("result") or {}
        raw_usage = result.get("usage") or data.get("usage") or {}
        choices = result.get("choices") or data.get("choices") or []
        raw = result.get("response") or result.get("text") or result.get("output") or ""
        if not raw and choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            raw = message.get("content") or message.get("reasoning_content") or choices[0].get("text") or ""
        if isinstance(raw, list):
            raw = "\n".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in raw
            )
        raw = str(raw).strip()
        raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw, flags=re.IGNORECASE)
        record_usage(
            "cloudflare", self.cloudflare_model, usage=raw_usage,
            prompt=system_instruction + "\n" + _safe_json(payload), output=raw,
            duration_ms=int((time.monotonic() - started_at) * 1000),
            request_id=getattr(response, "headers", {}).get("cf-ray"),
        )
        parsed = _parse_json_object(raw, "Cloudflare Workers AI")
        _validate_response_schema(parsed, response_schema)
        mark_last_usage_outcome("accepted_by_json_parser_and_schema")
        self.last_used_model = f"cloudflare:{self.cloudflare_model}"
        LOGGER.warning("AGORA Cloudflare Workers AI tartalékmodellre váltott: %s", self.cloudflare_model)
        return parsed

    def _generate_groq_json(self, system_instruction, payload, response_schema=None):
        if not groq_configured() or groq_quota_exhausted():
            raise GeminiError("A Groq tartalékmodell nincs konfigurálva vagy a napi kvótája kimerült.")
        model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
        self.last_attempted_model = "groq:" + model_name
        parsed = groq_generate_json(
            _safe_json(payload),
            system_prompt=(
                _schema_contract_text(system_instruction, response_schema)
                + "\n\nReturn exactly one valid JSON object. "
                "Do not use Markdown fences or add commentary."
            ),
            model=model_name,
            max_tokens=8192,
            temperature=0.25,
            timeout=TIMEOUT_SECONDS,
        )
        _validate_response_schema(parsed, response_schema)
        self.last_used_model = "groq:" + model_name
        mark_last_usage_outcome("accepted_by_json_parser_and_schema")
        LOGGER.warning("AGORA GroqCloud tartalékmodellre váltott: %s", self.last_used_model)
        return parsed

    def generate_json(self, system_instruction, payload, response_schema):
        if not self.api_key or gemini_unavailable():
            LOGGER.warning("AGORA: Gemini nem használható; Cloudflare Workers AI tartalékmodell indul.")
            if self.cloudflare_account_id and self.cloudflare_api_token and not cloudflare_quota_exhausted():
                try:
                    return self._generate_cloudflare_json(system_instruction, payload, response_schema)
                except Exception as cloudflare_error:
                    LOGGER.warning("AGORA Cloudflare fallback hiba; Groq következik: %s", cloudflare_error)
            elif cloudflare_quota_exhausted():
                LOGGER.warning("AGORA: Cloudflare napi kvótája már kimerült; közvetlen Groq failover indul.")
            return self._generate_groq_json(system_instruction, payload, response_schema)
        models = [self.model]
        if self.fallback_model and self.fallback_model not in models:
            models.append(self.fallback_model)
        body = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": _safe_json(payload)}]}],
            "generationConfig": {
                "temperature": 0.25,
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }
        last_error = None
        for model_index, model in enumerate(models):
            url = f"{API_ROOT}/{model}:generateContent"
            for attempt in range(MAX_ATTEMPTS):
                try:
                    self.last_attempted_model = model
                    request_started_at = time.monotonic()
                    response = self.session.post(
                        url,
                        headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                        json=body,
                        timeout=TIMEOUT_SECONDS,
                    )
                    status = response.status_code
                    if status in (429, 500, 502, 503, 504):
                        detail = (response.text or "")[:1200]
                        record_usage(
                            "gemini", model, status="provider_error", error=detail,
                            metadata={
                                "http_status": status,
                                "retryable": status in (408, 500, 502, 503, 504),
                                "quota_or_rate_limit": status == 429,
                            },
                        )
                        last_error = f"Gemini átmeneti HTTP-hiba: {status}: {detail}"
                        # AGORA must obey the same per-edition 429 circuit breaker:
                        # no retry and no second Gemini model after a rate-limit response.
                        quota_exhausted = status == 429
                        if quota_exhausted:
                            mark_http_429(f"Gemini HTTP 429 ({model}): {detail}")
                            LOGGER.warning(
                                "AGORA: Gemini napi kvóta kimerült; Cloudflare Workers AI tartalékmodell indul."
                            )
                            if self.cloudflare_account_id and self.cloudflare_api_token and not cloudflare_quota_exhausted():
                                try:
                                    return self._generate_cloudflare_json(system_instruction, payload, response_schema)
                                except Exception as cloudflare_error:
                                    LOGGER.warning("AGORA Cloudflare quota-fallback hiba; Groq következik: %s", cloudflare_error)
                            else:
                                LOGGER.warning("AGORA: Cloudflare napi kvótája már kimerült vagy nincs konfigurálva; Groq következik.")
                            return self._generate_groq_json(system_instruction, payload, response_schema)
                        if model_index == 0 and len(models) > 1 and status in (429, 503, 504):
                            LOGGER.warning(
                                "Gemini primary model %s unavailable (HTTP %s); switching to %s.",
                                model, status, models[1],
                            )
                            break
                        if attempt < MAX_ATTEMPTS - 1:
                            self.sleep(2 ** attempt)
                            continue
                        break
                    response.raise_for_status()
                    data = response.json()
                    candidates = data.get("candidates") or []
                    raw_text = "".join(
                        part.get("text", "") for candidate in candidates
                        for part in candidate.get("content", {}).get("parts", []) if part.get("text")
                    )
                    record_usage(
                        "gemini", model, usage=data.get("usageMetadata") or {},
                        prompt=system_instruction + "\n" + _safe_json(payload), output=raw_text,
                        duration_ms=int((time.monotonic() - request_started_at) * 1000),
                        request_id=getattr(response, "headers", {}).get("x-request-id"),
                    )
                    if not candidates:
                        raise GeminiError("A Gemini nem adott vissza használható jelöltet.")
                    parts = candidates[0].get("content", {}).get("parts", [])
                    raw = "".join(part.get("text", "") for part in parts if part.get("text"))
                    if not raw:
                        raise GeminiError("A Gemini válasza üres.")
                    parsed = _parse_json_object(raw, "Gemini")
                    _validate_response_schema(parsed, response_schema)
                    mark_last_usage_outcome("accepted_by_json_parser_and_schema")
                    self.last_used_model = model
                    if model != self.model:
                        LOGGER.warning("Gemini fallback model used successfully: %s", model)
                    return parsed
                except (GeminiError, ValueError) as exc:
                    mark_last_usage_outcome("rejected_by_provider_parser", exc)
                    last_error = f"Gemini válasz-/JSON-hiba ({model}): {exc}"
                    LOGGER.warning("AGORA Gemini-válaszhiba; következő modell vagy failover: %s", last_error)
                    break
                except requests.HTTPError as exc:
                    record_usage("gemini", model, status="provider_error", error=exc)
                    status = exc.response.status_code if exc.response is not None else "unknown"
                    detail = (exc.response.text[:500] if exc.response is not None else str(exc))
                    last_error = f"Gemini HTTP-hiba ({status}): {detail}"
                    if model_index == 0 and len(models) > 1:
                        LOGGER.warning(
                            "Gemini primary model %s unavailable (HTTP %s); switching to %s.",
                            model, status, models[1],
                        )
                    else:
                        LOGGER.warning("AGORA Gemini HTTP-hiba; Cloudflare/Groq failover következik: %s", last_error)
                    break
                except requests.RequestException as exc:
                    record_usage("gemini", model, status="provider_error", error=exc)
                    last_error = f"Gemini hálózati/API-hiba: {exc}"
                    LOGGER.warning("AGORA Gemini hálózati hiba; következő modell vagy failover: %s", last_error)
                    break
        if self.cloudflare_account_id and self.cloudflare_api_token and not cloudflare_quota_exhausted():
            LOGGER.warning(
                "AGORA: a Gemini-modellek átmenetileg nem elérhetők; Cloudflare Workers AI tartalékmodell indul. Utolsó hiba: %s",
                last_error or "ismeretlen Gemini-hiba",
            )
            try:
                return self._generate_cloudflare_json(system_instruction, payload, response_schema)
            except Exception as cloudflare_error:
                LOGGER.warning("AGORA Cloudflare fallback sikertelen; Groq következik: %s", cloudflare_error)
        elif cloudflare_quota_exhausted():
            LOGGER.warning("AGORA: Cloudflare napi kvótája már kimerült; közvetlen Groq failover indul.")
        return self._generate_groq_json(system_instruction, payload, response_schema)


SELECTION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "selected_figure_ids": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "internal_rationale": {"type": "STRING"},
    },
    "required": ["selected_figure_ids", "internal_rationale"],
}

SIMULATION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "position": {"type": "STRING"},
        "evidence_notes": {"type": "ARRAY", "items": {"type": "STRING"}},
        "source_titles": {"type": "ARRAY", "items": {"type": "STRING"}},
        "provocative_question": {"type": "STRING"},
        "historical_disclosure": {"type": "STRING"},
        "direct_quote_used": {"type": "BOOLEAN"},
    },
    "required": [
        "position", "evidence_notes", "source_titles", "provocative_question",
        "historical_disclosure", "direct_quote_used",
    ],
}


TRANSLATION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "event_title_hu": {"type": "STRING"},
        "articles": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title_hu": {"type": "STRING"},
                    "summary_hu": {"type": "STRING"},
                },
                "required": ["title_hu", "summary_hu"],
            },
        },
    },
    "required": ["event_title_hu", "articles"],
}

TRANSLATION_QA_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "approved": {"type": "BOOLEAN"},
        "factual_fidelity": {"type": "BOOLEAN"},
        "natural_hungarian": {"type": "BOOLEAN"},
        "complete_translation": {"type": "BOOLEAN"},
        "title_approved": {"type": "BOOLEAN"},
        "summary_approved": {"type": "BOOLEAN"},
        "reason": {"type": "STRING"},
    },
    "required": ["approved", "factual_fidelity", "natural_hungarian", "complete_translation", "title_approved", "summary_approved", "reason"],
}


def _translate_text_free(text):
    """Translate public news text to Hungarian without consuming an LLM quota."""
    value = str(text or "").strip()
    if not value:
        return ""
    response = requests.get(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": "auto", "tl": "hu", "dt": "t", "q": value},
        headers={"User-Agent": "WorldShards/1.0"},
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    segments = payload[0] if isinstance(payload, list) and payload else []
    translated = "".join(
        str(segment[0]) for segment in segments
        if isinstance(segment, list) and segment and segment[0]
    ).strip()
    if not translated:
        raise GeminiError("Az ingyenes fordító üres választ adott.")
    return translated


def review_hungarian_translation(event, translation, client):
    """Independently review a newly generated or previously accepted Hungarian translation."""
    articles = (event.get("articles") or [])[:1]
    translated_articles = (translation.get("articles") or [])[:1]
    if not articles or not translated_articles:
        raise GeminiError("A fordítás ellenőrzéséhez hiányzik az eredeti vagy a magyar cikk.")
    original = articles[0]
    translated = translated_articles[0]
    review = client.generate_json(
        "Független magyar nyelvi és tényhűségi szerkesztő vagy. "
        "Hasonlítsd össze az eredeti angol címet és összefoglalót a magyar fordítással. "
        "Ellenőrizd, hogy minden tény, szereplő, tisztség, szám, dátum és bizonytalanság megmaradt-e; "
        "nem került-e bele új állítás; a magyar szöveg természetes, idiomatikus, magyaros-e, "
        "nem angol mondatszerkezet szó szerinti átvétele-e; és nem maradt-e benne lefordítatlan rész. "
        "Csak akkor approved=true, ha mindhárom részfeltétel igaz. Hibás vagy nehézkes fordítás esetén "
        "approved=false. Röviden indokold. Csak JSON.",
        {
            "original": {
                "event_title": event.get("representative_title") or event.get("title"),
                "title": original.get("title"), "summary": original.get("summary"),
            },
            "translation": {
                "event_title": translation.get("event_title"),
                "title": translated.get("title"), "summary": translated.get("summary"),
            },
        },
        TRANSLATION_QA_SCHEMA,
    )
    required = ("approved", "factual_fidelity", "natural_hungarian", "complete_translation", "title_approved", "summary_approved")
    if any(review.get(field) is not True for field in required):
        raise GeminiError(
            "A nemzetközi AGORA magyar fordítása nem ment át a független nyelvi/tényhűségi kapun: "
            + str(review.get("reason") or "az ellenőrzés elutasította")
        )
    return review


def translate_event_to_hungarian(event, client):
    """Translate and validate each displayed field independently.

    A defective title does not force regeneration of a sound summary, and
    vice versa. Every repaired field is reviewed again by a different provider.
    """
    articles = (event.get("articles") or [])[:1]
    if not articles:
        raise GeminiError("A nemzetközi hír fordításához nincs elsődleges cikkanyag.")
    original = articles[0]
    original_title = str(original.get("title") or event.get("representative_title") or "").strip()
    original_summary = str(original.get("summary") or "").strip()
    if not original_title or not original_summary:
        raise GeminiError("A nemzetközi hír fordításához hiányzik az eredeti cím vagy összefoglaló.")

    system = (
        "Fordítóként dolgozol a WORLD SHARDS magyar nyelvű magazinjának. "
        "Fordítsd magyarra az esemény címét és az elsődleges cikk címét, összefoglalóját. "
        "Ne hagyj meg idegen nyelvű részt, ne adj hozzá új tényt, ne rövidíts lényeges információt, "
        "ne változtasd meg a neveket, tisztségeket, számokat, dátumokat vagy az állítások jelentését. "
        "A magyar szöveg legyen természetes, idiomatikus, pontos. Csak JSON-t adj."
    )
    payload = {
        "event_title": event.get("representative_title") or event.get("title"),
        "articles": [{"title": original_title, "summary": original_summary}],
    }
    result = client.generate_json(system, payload, TRANSLATION_SCHEMA)
    initial_provider = getattr(client, "last_used_model", None)
    translation_failover_used = bool(initial_provider and any(
        provider in str(initial_provider).casefold() for provider in ("cloudflare", "groq")
    ))
    translation_repair_used = False
    last_repair_provider = None

    rows = result.get("articles") if isinstance(result, dict) else None
    row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
    translated_title = str(row.get("title_hu") or "").strip()
    translated_summary = str(row.get("summary_hu") or "").strip()
    event_title = str(result.get("event_title_hu") or translated_title).strip()

    def repair_only_fields(fields, reason):
        nonlocal translated_title, translated_summary, event_title
        nonlocal translation_failover_used, translation_repair_used, last_repair_provider
        translation_repair_used = True
        field_labels = {
            "title": ("title_hu", original_title, translated_title),
            "summary": ("summary_hu", original_summary, translated_summary),
        }
        properties = {}
        for field in fields:
            properties[field_labels[field][0]] = {"type": "STRING"}
        field_schema = {
            "type": "OBJECT",
            "properties": properties,
            "required": list(properties),
        }
        repair_system = (
            "Tapasztalt magyar hírszerkesztő és fordító vagy. Kizárólag a megjelölt mezőket javítsd. "
            "A már elfogadott másik mezőt ne írd újra és ne változtasd meg. "
            "Őrizd meg az eredeti tényeket, neveket, tisztségeket, számokat, dátumokat és bizonytalanságot. "
            "A magyar szöveg legyen teljes, természetes és pontos. Csak a kért JSON-mezőket add vissza."
        )
        repair_payload = {
            "original": {"title": original_title, "summary": original_summary},
            "current_translation": {
                "title_hu": translated_title,
                "summary_hu": translated_summary,
            },
            "fields_to_repair": {
                field_labels[field][0]: {
                    "source_text": field_labels[field][1],
                    "current_translation": field_labels[field][2],
                }
                for field in fields
            },
            "quality_review": {"approved": False, "reason": reason},
        }
        if hasattr(client, "_generate_groq_json"):
            repaired = client._generate_groq_json(repair_system, repair_payload)
            translation_failover_used = True
        else:
            repaired = client.generate_json(repair_system, repair_payload, field_schema)
        last_repair_provider = getattr(client, "last_used_model", None)
        if not isinstance(repaired, dict):
            raise GeminiError("Az AGORA mezőszintű fordításjavítása nem JSON-objektumot adott.")
        repaired_rows = repaired.get("articles") if isinstance(repaired.get("articles"), list) else None
        repaired_row = repaired_rows[0] if repaired_rows and isinstance(repaired_rows[0], dict) else repaired
        for field in fields:
            key = field_labels[field][0]
            value = str(repaired_row.get(key) or "").strip()
            if not value and len(fields) == 1:
                value = str(repaired.get("translated_text") or "").strip()
            if not value:
                raise GeminiError(f"Az AGORA célzott fordításjavítása hiányos mezőt adott: {key}.")
            if field == "title":
                translated_title = value
            else:
                translated_summary = value
        event_title = event_title or translated_title

    missing_fields = []
    if not translated_title:
        missing_fields.append("title")
    if not translated_summary:
        missing_fields.append("summary")
    if missing_fields:
        repair_only_fields(
            missing_fields,
            "A fordítási válaszból szerkezetileg hiányzott: " + ", ".join(missing_fields),
        )

    review_system = (
        "Független magyar nyelvi és tényhűségi szerkesztő vagy. Hasonlítsd össze az eredeti szöveget "
        "a magyar fordítással. Ellenőrizd a tények, szereplők, tisztségek, számok, dátumok és bizonytalanság "
        "megőrzését, az új állítások hiányát és a természetes magyar nyelvet. "
        "A title_approved mezőben kizárólag a címet, a summary_approved mezőben kizárólag az összefoglalót "
        "értékeld. Az approved csak akkor true, ha minden részfeltétel és mindkét mező megfelel. "
        "Hibát konkrétan nevezz meg. Csak a megadott JSON-sémát add."
    )
    review_payload = {
        "original": {"title": original_title, "summary": original_summary},
        "translation": {
            "event_title": event_title,
            "title": translated_title,
            "summary": translated_summary,
        },
    }

    def obtain_review():
        nonlocal translation_failover_used
        review = client.generate_json(review_system, review_payload, TRANSLATION_QA_SCHEMA)
        required = (
            "approved", "factual_fidelity", "natural_hungarian",
            "complete_translation", "title_approved", "summary_approved",
        )
        if not isinstance(review, dict) or any(not isinstance(review.get(key), bool) for key in required):
            if hasattr(client, "_generate_groq_json"):
                review = client._generate_groq_json(review_system, review_payload)
                translation_failover_used = True
            if not isinstance(review, dict) or any(not isinstance(review.get(key), bool) for key in required):
                raise GeminiError("Az AGORA független fordításellenőrzése hiányos mezőszintű bírálatot adott.")
        if not str(review.get("reason") or "").strip():
            raise GeminiError("Az AGORA fordításellenőrzése nem indokolta a döntést.")
        return review, getattr(client, "last_used_model", None)

    translation_review, reviewer_provider = obtain_review()
    if last_repair_provider and reviewer_provider and str(last_repair_provider).casefold() == str(reviewer_provider).casefold():
        raise GeminiError("Az AGORA fordításjavítása után nem érhető el a javítótól független ellenőrző szolgáltató.")
    failed_fields = []
    if translation_review.get("title_approved") is not True:
        failed_fields.append("title")
    if translation_review.get("summary_approved") is not True:
        failed_fields.append("summary")
    overall_failed = any(
        translation_review.get(field) is not True
        for field in ("approved", "factual_fidelity", "natural_hungarian", "complete_translation")
    )
    if overall_failed and not failed_fields:
        failed_fields = ["title", "summary"]
    if failed_fields:
        repair_only_fields(
            failed_fields,
            str(translation_review.get("reason") or "A független fordításellenőrzés javítást kért."),
        )
        repair_provider_after = last_repair_provider
        review_payload["translation"] = {
            "event_title": event_title,
            "title": translated_title,
            "summary": translated_summary,
        }
        translation_review, final_reviewer_provider = obtain_review()
        if (
            repair_provider_after
            and final_reviewer_provider
            and str(repair_provider_after).casefold() == str(final_reviewer_provider).casefold()
        ):
            raise GeminiError(
                "Az AGORA fordításjavítása után nem érhető el a javítótól független ellenőrző szolgáltató."
            )
        if any(
            translation_review.get(field) is not True
            for field in (
                "approved", "factual_fidelity", "natural_hungarian",
                "complete_translation", "title_approved", "summary_approved",
            )
        ):
            raise GeminiError(
                "A nemzetközi AGORA magyar fordítása nem ment át a független nyelvi/tényhűségi kapun: "
                + str(translation_review.get("reason") or "az ellenőrzés elutasította")
            )
    elif not translation_review.get("approved"):
        raise GeminiError(
            "A nemzetközi AGORA magyar fordítása nem ment át a független nyelvi/tényhűségi kapun: "
            + str(translation_review.get("reason") or "az ellenőrzés elutasította")
        )

    return {
        "event_title": event_title or translated_title,
        "articles": [{"title": translated_title, "summary": translated_summary}],
        "language": "hu",
        "translation_mode": "ai_contextual_translation",
        "translation_provider": initial_provider,
        "translation_failover_used": translation_failover_used,
        "translation_review": translation_review,
        "translation_repair_used": translation_repair_used,
    }


def _clean_news_title(value):
    """Remove live-blog suffixes from the headline field only."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return re.sub(
        r"\s*[-–|]\s*(?:élőben(?:\s+az?\s+\w+)?|percről percre|folyamatosan frissülő).*?$",
        "", text, flags=re.IGNORECASE,
    ).strip()


def _clean_news_context(value):
    """Remove feed/editorial boilerplate before news text reaches AI or publication."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        return ""
    boilerplate = (
        r"az?\s+[A-ZÁÉÍÓÖŐÚÜŰ][\wÁÉÍÓÖŐÚÜŰáéíóöőúüű.-]*"
        r"\s+(?:folyamatosan frissülő|percről percre frissülő) cikkben"
        r"\s+(?:számol be|tudósít|követi) .*$",
        r"az?\s+elhangzottakról\s+(?:számol be|tudósít).*$",
        r"(?:kövesse|kövesd)\s+(?:élőben|folyamatosan)\s+.*$",
    )
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        candidate = sentence.strip()
        if not candidate:
            continue
        if any(re.search(pattern, candidate, flags=re.IGNORECASE) for pattern in boilerplate):
            continue
        if re.match(r"^a hír szerint\b", candidate, flags=re.IGNORECASE):
            continue
        kept.append(candidate)
    return " ".join(kept).strip()


def _event_payload(event):
    articles = []
    for item in event.get("articles", [])[:1]:
        articles.append({
            "title": _clean_news_title(item.get("title")),
            "summary": _clean_news_context(item.get("summary")),
        })
    return {
        "event_id": event.get("event_id"),
        "title": _clean_news_title(event.get("representative_title") or event.get("title")),
        "scope": event.get("scope"),
        "latest_published_at": event.get("latest_published_at"),
        # Only factual headline/context enters editorial generation; feed boilerplate and
        # publisher attribution stay out of the model's writing context.
        "articles": articles,
    }


class NoRelevantHistoricalPair(GeminiError):
    """Raised when the independent relevance gate cannot validate two people."""


CANDIDATE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "candidate_figure_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
        "internal_rationale": {"type": "STRING"},
    },
    "required": ["candidate_figure_ids", "internal_rationale"],
}

RELEVANCE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "relevance_checks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "figure_id": {"type": "STRING"},
                    "is_relevant": {"type": "BOOLEAN"},
                    "news_connection": {"type": "STRING"},
                    "opinion_angle": {"type": "STRING"},
                    "supporting_profile_fields": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["figure_id", "is_relevant", "news_connection", "opinion_angle", "supporting_profile_fields"],
            },
        },
        "selected_figure_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
        "internal_rationale": {"type": "STRING"},
    },
    "required": ["relevance_checks", "selected_figure_ids", "internal_rationale"],
}


def _profile_text(profile):
    fields = (
        "domains", "topics", "keywords", "core_ideas", "perspective_breadth",
        "decision_lens", "values_under_conflict", "cross_domain_relevance",
        "modern_applications",
    )
    return " ".join(
        str(value)
        for key in fields
        for value in (profile.get(key) if isinstance(profile.get(key), list) else [profile.get(key)])
        if value
    ).casefold()


def _broad_profile_score(event, profile):
    """Supplement exact keyword matching with the expanded intellectual profile."""
    news = _event_payload(event)
    news_text = " ".join(
        [str(news.get("title") or "")] +
        [str(a.get("title") or "") + " " + str(a.get("summary") or "") for a in news.get("articles", [])]
    ).casefold()
    profile_text = _profile_text(profile)
    phrases = []
    for key in ("perspective_breadth", "decision_lens", "values_under_conflict",
                "cross_domain_relevance", "modern_applications", "core_ideas", "keywords", "topics"):
        values = profile.get(key) or []
        if not isinstance(values, list):
            values = [values]
        phrases.extend(str(value).strip().casefold() for value in values if len(str(value).strip()) >= 4)
    hits = {phrase for phrase in phrases if phrase in news_text}
    return min(60, len(hits) * 8)


def _selection_profile(profile):
    """Compact catalogue entry for provider calls; full profiles remain local."""
    scalar_keys = ("id", "name", "role", "nationality", "hungarian_tradition", "lifespan")
    result = {key: profile.get(key) for key in scalar_keys}
    list_keys = (
        "domains", "topics", "keywords", "core_ideas", "perspective_breadth",
        "decision_lens", "values_under_conflict", "cross_domain_relevance",
        "modern_applications",
    )
    for key in list_keys:
        values = profile.get(key) or []
        if not isinstance(values, list):
            values = [values]
        result[key] = [str(value)[:100] for value in values[:1] if value]
    result["works"] = [
        {"title": str(work.get("title") or "")[:80], "type": work.get("type")}
        for work in (profile.get("works") or [])[:1]
    ]
    result["limits"] = str(profile.get("limits") or "")[:120]
    return result


def _selection_event_payload(event):
    """Keep enough article evidence for selection without sending full RSS bodies."""
    payload = _event_payload(event)
    payload["articles"] = [
        {
            "publisher": item.get("publisher"),
            "title": str(item.get("title") or "")[:150],
            "published_at": item.get("published_at"),
            "summary": str(item.get("summary") or "")[:400],
        }
        for item in payload.get("articles", [])[:2]
    ]
    return payload


def select_historical_figures(event, catalog, client=None, excluded_figure_ids=None,
                              prefer_hungarian=False, recent_figure_ids=None):
    """Deterministic two-person selection from the curated catalogue; no AI relevance gate."""
    excluded = set(excluded_figure_ids or [])
    recent = set(recent_figure_ids or []) | excluded
    figures = [item for item in (catalog.get("figures") or []) if item.get("id") not in excluded]
    fresh = [item for item in figures if item.get("id") not in recent]
    if len(fresh) >= 2:
        figures = fresh
    ranked = []
    for profile in figures:
        exact = int((match_figure(event, profile) or {}).get("score") or 0)
        broad = _broad_profile_score(event, profile)
        hungarian = bool(profile.get("hungarian_tradition") or profile.get("nationality") == "magyar")
        ranked.append((profile, exact * 3 + broad, exact, broad, hungarian))
    ranked.sort(key=lambda row: (-row[1], -(int(row[4]) if prefer_hungarian else 0), str(row[0].get("id") or "")))
    if len(ranked) < 2:
        raise NoRelevantHistoricalPair("A katalógusban nincs két különböző történelmi személy.")
    first = ranked[0]
    domains = set(first[0].get("domains") or [])
    rest = sorted(ranked[1:], key=lambda row: (
        -(row[1] + (8 if domains and not domains.intersection(row[0].get("domains") or []) else 0)),
        -(int(row[4]) if prefer_hungarian else 0), str(row[0].get("id") or "")))
    chosen = [first, rest[0]]
    selected = []
    for profile, score, exact, broad, _ in chosen:
        ideas = profile.get("decision_lens") or profile.get("core_ideas") or profile.get("perspective_breadth") or []
        idea = str(ideas[0] if ideas else profile.get("role") or "dokumentált elemzési keret")
        selected.append({
            "figure_id": profile["id"], "name": profile.get("name"), "role": profile.get("role"),
            "nationality": profile.get("nationality"), "core_ideas": profile.get("core_ideas", []),
            "works": profile.get("works", []), "limits": profile.get("limits"),
            "perspective_breadth": profile.get("perspective_breadth", []),
            "decision_lens": profile.get("decision_lens", []),
            "cross_domain_relevance": profile.get("cross_domain_relevance", []),
            "relevance_check": {
                "is_relevant": bool(exact or broad),
                "connection_type": "topic_match" if (exact or broad) else "indirect_analytical_lens",
                "news_connection": f"A hír témáját a személy dokumentált elemzési keretén keresztül vizsgáljuk: {idea}",
                "opinion_angle": f"A személy dokumentált nézőpontja ({idea}) alapján a hír következményeit és az ütköző érdekeket elemezzük."
            },
            "selection_score": score,
        })
    return {
        "event_id": event.get("event_id"), "candidate_count": len(ranked), "selected_count": 2,
        "figures": selected,
        "selection_policy": {
            "method": "deterministic_catalog_topic_and_perspective_score",
            "ai_selection_calls": 0, "recent_figure_ids_considered": sorted(recent),
            "hungarian_preference": bool(prefer_hungarian), "quality_gate": False,
        },
        "status": "matched",
    }



def _validate_agora_position(text, figure_name):
    sentences=[x.strip() for x in re.split(r"(?<=[.!?])\s+",str(text or "").strip()) if len(x.split())>=4]
    words=len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b",str(text or "")))
    if not 4<=len(sentences)<=5 or not 60<=words<=150:
        raise GeminiError(f"{figure_name}: 4–5 összetett mondat és 60–150 szó szükséges (mondat: {len(sentences)}, szó: {words}).")


SIMULATION_SCHEMA = {
 "type":"OBJECT","properties":{
  "position":{"type":"STRING"},"evidence_notes":{"type":"ARRAY","items":{"type":"STRING"}},
  "source_titles":{"type":"ARRAY","items":{"type":"STRING"}},"provocative_question":{"type":"STRING"},
  "historical_disclosure":{"type":"STRING"},"direct_quote_used":{"type":"BOOLEAN"}},
 "required":["position","evidence_notes","source_titles","provocative_question","historical_disclosure","direct_quote_used"]}


def _simulation_result_is_valid(result, figure_name):
    """Reject leaked prompts and source boilerplate without imposing a prose template."""
    if not isinstance(result, dict):
        return False
    position = str(result.get("position") or "").strip()
    question = str(result.get("provocative_question") or "").strip()
    if not position or not question.endswith("?") or len(question.split()) < 6:
        return False
    try:
        _validate_agora_position(position, figure_name)
    except GeminiError:
        return False
    forbidden = (
        r"^a hír szerint\b", r"folyamatosan frissülő cikkben",
        r"számol be az elhangzottakról", r"gondolkodásának egyik dokumentált kiindulópontja",
        r"az alábbi utasítás", r"írj magyarul", r"vélemény helyett",
    )
    return not any(re.search(pattern, position, flags=re.IGNORECASE) for pattern in forbidden)


def _fallback_historical_simulation(event, profile, source_titles):
    """Create a concise, event-linked hypothetical position without copying source prose."""
    name = str(profile.get("name") or "A történelmi vitapartner")
    core = profile.get("core_ideas") or []
    lens = str(core[0] if core else profile.get("role") or "a hatalom és a közösségi felelősség viszonya").strip()
    title = _clean_news_title(event.get("representative_title") or event.get("title") or "a közölt esemény")
    # Source summaries often contain publisher boilerplate. Never copy them into an opinion.
    position = (
        f"A „{title}” ügyében {name} nem fogadná el önmagában a döntéshozó magyarázatát: "
        f"azt vizsgálná, milyen rendet és milyen érdekeket szolgál a döntés. "
        f"A mérlegelés középpontjába {lens} kérdését állítaná, mert a hatalom célja önmagában "
        f"nem igazolja az alkalmazott eszközöket. "
        f"Ebből az következik, hogy a döntés mércéje a közösség hosszú távú érdeke, "
        f"az arányosság és a felelősségre vonhatóság. "
        f"Ha a döntés új jogosítványt vagy mozgásteret ad valakinek, annak korlátait "
        f"és az érintettek jogait is nyilvánosan rögzíteni kell."
    )
    question = (
        f"A „{title}” ügyében milyen konkrét bizonyíték mutatja meg, hogy a döntés valóban a meghirdetett célt szolgálja?"
    )
    return {
        "position": position,
        "provocative_question": question,
        "evidence_notes": [f"A hipotetikus vélemény a hír címére és a személy dokumentált alapelvére épül: {lens}"],
        "source_titles": [source_titles[0]] if source_titles else [],
        "historical_disclosure": "Dokumentált történelmi nézetekből készült hipotetikus szerkesztői vélemény.",
        "direct_quote_used": False,
        "deterministic_fallback": True,
    }

def _extract_opinion_fields(result):
    """Accept the canonical fields and common structured-provider aliases."""
    if not isinstance(result, dict):
        return "", ""
    position = (
        result.get("position") or result.get("opinion") or result.get("reflection")
        or result.get("commentary") or result.get("opinion_text")
        or result.get("draft_text") or result.get("text") or ""
    )
    question = result.get("provocative_question") or result.get("question") or ""
    if not position and isinstance(result.get("sections"), list):
        for section in result["sections"]:
            if not isinstance(section, dict):
                continue
            if str(section.get("id") or "").casefold() in {"position", "opinion", "reflection"}:
                position = section.get("draft_text") or section.get("text") or ""
                question = question or section.get("provocative_question") or ""
                break
    return str(position or "").strip(), str(question or "").strip()


def simulate_historical_figure(event, profile, client):
    """Generate an event-specific opinion; retain a transparent local fallback on provider failure."""
    allowed = profile.get("works") or []
    titles = [item.get("title") for item in allowed if item.get("title")]
    system = (
        "KIZÁRÓLAG KÉSZ, OLVASHATÓ MAGYAR VÉLEMÉNYT írj, ne utasítást, ne elemzési tervet, "
        "ne a személy gondolkodásának bemutatását. A történelmi személy értékrendje csak a gondolatmenet "
        "rejtett kiindulópontja legyen: NE magyarázd el, hogy mit gondolt általában, és NE írj olyan "
        "tankönyvi bevezetést, hogy 'X gondolkodásának dokumentált kiindulópontja'. "
        "Az első mondatban foglalj egyértelműen állást a KONKRÉT hír döntéséről vagy következményéről. "
        "Utána ütköztesd ezt a személy saját történeti elveivel, nevezd meg a nyerteseket, veszteseket, "
        "a hatalmi vagy erkölcsi tétet és a bizonyítékhiányt. Legyen karakteres, vitaképes, eseményspecifikus. "
        "A hír címét és tényeit használd, de a forrás összefoglalóját soha ne másold át. "
        "TILOS a 'A hír szerint' fordulat, a kiadó vagy hírportál említése, a forrás szerkesztőségi "
        "működésének leírása, valamint a cikkfrissítésről/tudósításról szóló mondat. "
        "Ne találj ki tényt vagy motivációt; ha a hír nem bizonyít valamit, mondd ki röviden. "
        "A vélemény pontosan 4–5 összetett, eseményspecifikus mondat legyen, legalább 60 szóban. "
        "Az érvelésnek legyen felismerhető lánca: konkrét állítás a döntésről; az állítást alátámasztó, "
        "a személy dokumentált elvéből következő ok; ennek alkalmazása a hír egy konkrét tényére; "
        "majd a következmény vagy a vállalt kockázat. Minden mondat ugyanazt az alapállítást vigye tovább. "
        "Ne tulajdoníts a személynek olyan elvet, amely ellentétes a megadott dokumentált nézeteivel. "
        "Ha a hír tényei nem támasztanak alá egy történelmi párhuzamot, hagyd el, ne erőltesd. "
        "Ne váltogass egymásnak ellentmondó álláspontokat, és ne írj egymás mellé független bölcsességeket. "
        "A kérdés külön mezőbe kerüljön. A position mezőbe kizárólag a kész véleményszöveg kerüljön. Csak JSON."
    )
    payload = {
        "news": _event_payload(event),
        "historical_person": {
            "id": profile.get("id") or profile.get("figure_id"), "name": profile.get("name"),
            "role": profile.get("role"), "documented_core_ideas": profile.get("core_ideas", []),
            "perspective_breadth": profile.get("perspective_breadth", []),
            "decision_lens": profile.get("decision_lens", []),
            "values_under_conflict": profile.get("values_under_conflict", []),
            "documented_works": allowed, "historical_limits": profile.get("limits"),
        },
    }
    result = {}
    try:
        result = client.generate_json(system, payload, SIMULATION_SCHEMA) if client else {}
    except Exception as exc:
        LOGGER.warning("AGORA %s elsődleges véleménygenerálás nem érhető el: %s", profile.get("name"), exc)
    raw_position, raw_question = _extract_opinion_fields(result)
    position = _clean_news_context(raw_position)
    question = _clean_news_context(raw_question)
    valid = _simulation_result_is_valid(
        {"position": position, "provocative_question": question},
        profile.get("name") or "történelmi személy",
    )
    if (not valid and client and hasattr(client, "_generate_groq_json")
            and not str(getattr(client, "last_used_model", "")).startswith("groq:")
            and not str(getattr(client, "last_attempted_model", "")).startswith("groq:")):
        LOGGER.warning(
            "AGORA %s: az elsődleges szolgáltató üres/hibás véleményt adott; "
            "közvetlen Groq failover indul.",
            profile.get("name"),
        )
        try:
            groq_system = (
                system + " A JSON objektumban a position mező kötelező és nem lehet üres. "
                "A provocative_question mező legalább négy szavas kérdés legyen."
            )
            groq_result = client._generate_groq_json(groq_system, payload)
            groq_position, groq_question = _extract_opinion_fields(groq_result)
            groq_position = _clean_news_context(groq_position)
            groq_question = _clean_news_context(groq_question)
            if _simulation_result_is_valid(
                {"position": groq_position, "provocative_question": groq_question},
                profile.get("name") or "történelmi személy",
            ):
                result = groq_result
                position, question = groq_position, groq_question
                valid = True
        except Exception as groq_error:
            LOGGER.warning("AGORA %s Groq vélemény-failover sikertelen: %s", profile.get("name"), groq_error)
    fallback_used = not valid
    if fallback_used and result:
        LOGGER.warning(
            "AGORA %s: a modellválasz nem használható véleményként (mezők=%s); "
            "ellenőrzött helyi tartalék következik.",
            profile.get("name"), sorted(str(key) for key in result.keys()),
        )
    if fallback_used:
        fallback = _fallback_historical_simulation(event, profile, titles)
        position, question = fallback["position"], fallback["provocative_question"]
        result = {**fallback, **(result or {})}
    if not question:
        question = "Melyik következményt nem hajlandók vállalni a döntés felelősei?"
    urls = [str(item.get("url") or "") for item in allowed if str(item.get("url") or "").startswith("https://")]
    news_urls = sorted({item.get("url") for item in event.get("articles", [])
                        if str(item.get("url") or "").startswith(("http://", "https://"))})
    return {
        "figure_id": profile.get("id") or profile.get("figure_id"), "figure_name": profile.get("name"),
        "figure_role": profile.get("role"), "figure_lifespan": profile.get("lifespan"),
        "figure_nationality": profile.get("nationality"),
        "event_id": event.get("event_id"), "event_title": event.get("representative_title") or event.get("title"),
        "historical_basis": {"core_ideas": profile.get("core_ideas", []), "works": allowed,
                             "profile_limitations": profile.get("limits")},
        "position": position, "provocative_question": question,
        "evidence_notes": (result or {}).get("evidence_notes") or [
            "A vélemény a katalógusban rögzített történeti gondolatokra és a megadott hírre épül."],
        "historical_source_urls": urls[:3], "news_source_urls": news_urls,
        "historical_disclosure": (result or {}).get("historical_disclosure")
            or "Dokumentált történelmi nézetek alapján készült hipotetikus szerkesztői rekonstrukció.",
        "deterministic_fallback": fallback_used, "publication_status": "generated",
    }




DEBATE_SCHEMA={"type":"OBJECT","properties":{"verdict":{"type":"STRING"}},"required":["verdict"]}


def build_inter_persona_debate(event, briefs, profiles, client):
    """Generate a debate grounded in both actual opinions; mark every local fallback for QA rejection."""
    if client is not None:
        try:
            client._last_agora_debate_fallback = False
        except Exception:
            pass
    names = [str(item.get("name") or item.get("figure_name") or "a vitapartner") for item in profiles]
    opinions = [str(item.get("position") or "").strip() for item in briefs]
    first = opinions[0] if len(opinions) > 0 else ""
    second = opinions[1] if len(opinions) > 1 else ""
    title = str(event.get("representative_title") or event.get("title") or "a közölt ügy")
    if first and second:
        def opening_claim(text):
            parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
            return (parts[0] if parts else text[:180]).strip()

        first_claim = opening_claim(first)
        second_claim = opening_claim(second)
        short_title = re.sub(r"\s+", " ", title).strip()[:100] or "a közölt ügy"
        fallback = (
            f"{names[0]} álláspontja: {first_claim} "
            f"{names[1]} ellenvetése: {second_claim} "
            f"A „{short_title}” ügyében a döntő kérdés az, milyen bizonyíték igazolja a döntés eredményét, "
            "és ki viseli a következményeit."
        )
        if len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b", fallback)) > 70:
            # Preserve the actual opening claims when they fit; otherwise compress
            # each to its first 12 words without changing the debate's direction.
            def compact_claim(value):
                words = value.rstrip(".!?").split()
                return " ".join(words[:12]).rstrip(",;:") + "."
            first_claim = compact_claim(first_claim)
            second_claim = compact_claim(second_claim)
            fallback = (
                f"{names[0]} álláspontja: {first_claim} "
                f"{names[1]} ellenvetése: {second_claim} "
                f"A „{short_title}” ügyében a döntő kérdés az, milyen bizonyíték igazolja a döntés eredményét, "
                "és ki viseli a következményeit."
            )
    else:
        fallback = (
            "A vita csak akkor érdemi, ha mindkét álláspont konkrét, ellenőrizhető következményeket nevez meg. "
            "A hiányzó érvet nem szabad általános bölcsességgel pótolni; a kérdést a tények, "
            "nem a szereplők feltételezett szándékai alapján kell eldönteni."
        )

    def verdict_is_valid(text):
        sentences = [
            part.strip() for part in re.split(r"(?<=[.!?])\s+", str(text or "").strip())
            if len(part.strip().split()) >= 4
        ]
        words = len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b", str(text or "")))
        return 2 <= len(sentences) <= 3 and 25 <= words <= 70

    def use_local_fallback():
        if client is not None:
            try:
                client._last_agora_debate_fallback = True
            except Exception:
                pass
        return fallback

    if not client:
        return use_local_fallback()
    system = (
        "Írj magyarul valódi VITÁT, ne általános összefoglalót. Először azonosítsd mindkét megszólaló "
        "egy-egy konkrét fő állítását. A második megszólaló érve ténylegesen válaszoljon az első valamelyik "
        "premisszájára vagy következményére; nevezd meg, pontosan miben vitatja azt. Ezután mutasd meg, "
        "hogy az első álláspont milyen konkrét ellenérvet támaszt a másodikkal szemben. "
        "A két személy dokumentált alapelveit és a saját véleményükben már kifejtett érveket tartsd meg; "
        "ne adj nekik új, korábbi állításaikkal ellentétes nézetet. Ne békítsd össze mesterségesen az eltérést. "
        "A lezárás nevezze meg a valódi, feloldatlan ellentétet és azt a tényt/bizonyítékot, amely eldöntené. "
        "Tilos az olyan üres formula, mint 'mindkét oldalnak igaza van'. Ne találj ki tényt, "
        "ne ismételd el változtatás nélkül a véleményeket. 2–3 természetes magyar mondatban, 25–70 szóban válaszolj. Csak JSON."
    )
    try:
        result = client.generate_json(system, {
            "news": _event_payload(event),
            "opinions": [{
                "figure_id": brief.get("figure_id"), "name": brief.get("figure_name"),
                "core_ideas": (brief.get("historical_basis") or {}).get("core_ideas", []),
                "opinion": brief.get("position"),
                "historical_limits": (brief.get("historical_basis") or {}).get("profile_limitations"),
            } for brief in briefs],
        }, DEBATE_SCHEMA)
        verdict = str((result or {}).get("verdict") or "").strip()
        if verdict_is_valid(verdict):
            return verdict
        LOGGER.warning("AGORA vitaösszegzés nem teljesíti a 2–3 mondatos / 25–70 szavas kaput; helyi tartalék készül.")
        return use_local_fallback()
    except Exception as exc:
        LOGGER.warning("AGORA vitaösszegzés nem érhető el; helyi tartalék készül: %s", exc)
        return use_local_fallback()



QUESTION_PAIR_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "first_question": {"type": "STRING"},
        "second_question": {"type": "STRING"},
    },
    "required": ["first_question", "second_question"],
}


def _question_similarity(first, second):
    def tokens(value):
        return {
            token.casefold() for token in re.findall(r"[a-záéíóöőúüű0-9]+", str(value or ""))
            if len(token) > 3
        }
    a, b = tokens(first), tokens(second)
    return len(a & b) / max(1, len(a | b))


def _distinct_question_fallback(event, briefs):
    """Return publication-ready questions; never expose persona-selection instructions."""
    title = str(event.get("representative_title") or event.get("title") or "az ügy").strip()
    return [
        f"Milyen ellenőrizhető adat bizonyítaná, hogy a „{title}” ügyében hozott döntés valóban elérte a kitűzött célját?",
        f"Ha a „{title}” döntésének következményeit az érintettek viselik, milyen konkrét jogorvoslat vagy nyilvános elszámoltatás áll rendelkezésükre?",
    ]


def _assign_distinct_provocative_questions(event, briefs, profiles, client):
    """Create a deliberately contrasting question pair; never keep duplicate generic questions."""
    if len(briefs) != 2:
        return
    title = str(event.get("representative_title") or event.get("title") or "a hír")
    payload = {
        "news": _event_payload(event),
        "figures": [
            {
                "name": brief.get("figure_name"),
                "core_ideas": profile.get("core_ideas") or [],
                "decision_lens": profile.get("decision_lens") or [],
                "position": brief.get("position"),
                "existing_question": brief.get("provocative_question"),
            }
            for brief, profile in zip(briefs, profiles)
        ],
    }
    questions = []
    if client:
        system = (
            "Írj KÉT, egymástól tartalmilag élesen különböző, magyar provokatív kérdést ugyanahhoz a hírhez. "
            "Mindkettő közvetlenül a saját történelmi személy véleményéből következzen. "
            "Az ELSŐ kérdés kizárólag az első személy fő állítását támadja: kérjen számon konkrét bizonyítékot, "
            "mérhető eredményt vagy a döntés működőképességét. "
            "A MÁSODIK kérdés másik dimenziót vizsgáljon: a hatalom, jogok, felelősség, nyertesek-vesztesek "
            "vagy az ellenőrzés kérdését. Ne kérdezzen rá ugyanarra más szavakkal. "
            "Ne legyenek általános, bármely hírhez használható kérdések. Egy-egy rövid, éles kérdés legyen, "
            "ne tartalmazzon forrásnevet vagy a tudósítás módjára utalást. Csak JSON."
        )
        try:
            result = client.generate_json(system, payload, QUESTION_PAIR_SCHEMA)
            questions = [
                str((result or {}).get("first_question") or "").strip(),
                str((result or {}).get("second_question") or "").strip(),
            ]
        except Exception as exc:
            LOGGER.warning("AGORA: különböző provokatív kérdések generálása nem sikerült: %s", exc)
            if (hasattr(client, "_generate_groq_json")
                    and not str(getattr(client, "last_attempted_model", "")).startswith("groq:")
                    and not str(getattr(client, "last_used_model", "")).startswith("groq:")):
                try:
                    result = client._generate_groq_json(system, payload)
                    questions = [
                        str((result or {}).get("first_question") or "").strip(),
                        str((result or {}).get("second_question") or "").strip(),
                    ]
                except Exception as groq_error:
                    LOGGER.warning("AGORA: kérdéspár Groq failover sikertelen: %s", groq_error)
    persona_names = [
        str(brief.get("figure_name") or "").strip().casefold()
        for brief in briefs
    ]
    instruction_leaks = any(
        marker in question.casefold()
        for question in questions
        for marker in ("nézőpontjából", "szemszögéből", "szemszogebol", "utasítás szerint", "szerepében")
    ) or any(
        name and name in question.casefold()
        for question in questions
        for name in persona_names
    )
    valid = (
        len(questions) == 2
        and all(len(re.findall(r"\w+", question)) >= 6 and question.endswith("?") for question in questions)
        and _question_similarity(*questions) < 0.48
        and not instruction_leaks
    )
    used_deterministic_fallback = not valid
    if used_deterministic_fallback:
        questions = _distinct_question_fallback(event, briefs)
    for brief, question in zip(briefs, questions):
        brief["provocative_question"] = question
        brief["deterministic_question_fallback"] = used_deterministic_fallback


def build_gemini_commentary_package(event, selection, client):
    profiles=[{**x,"id":x.get("id") or x.get("figure_id")} for x in (selection.get("figures") or [])]
    if len(profiles)!=2 or any(not x.get("id") for x in profiles) or len({x["id"] for x in profiles})!=2:
        raise GeminiError("Az AGORA csomag pontosan két különböző személyt igényel.")
    frozen_positions = event.get("frozen_positions") or {}
    regenerate_setting = os.getenv("AGORA_REGENERATE_OPINIONS", "").strip().casefold()
    if regenerate_setting == "all":
        regenerate_ids = {profile["id"] for profile in profiles}
    else:
        regenerate_ids = {value.strip() for value in regenerate_setting.split(",") if value.strip()}
    briefs = []
    regenerated_any = False
    for profile in profiles:
        figure_id = profile["id"]
        saved = frozen_positions.get(figure_id) or {}
        if saved.get("position") and figure_id not in regenerate_ids:
            brief = {
                "figure_id": figure_id,
                "figure_name": saved.get("figure_name") or profile.get("name"),
                "figure_role": saved.get("figure_role") or profile.get("role"),
                "figure_lifespan": saved.get("figure_lifespan") or profile.get("lifespan"),
                "figure_nationality": saved.get("figure_nationality") or profile.get("nationality"),
                "event_id": event.get("event_id"),
                "event_title": event.get("representative_title") or event.get("title"),
                "historical_basis": {"core_ideas": profile.get("core_ideas", []),
                                     "works": profile.get("works") or [],
                                     "profile_limitations": profile.get("limits")},
                "position": saved["position"],
                "provocative_question": saved.get("provocative_question") or "",
                "historical_disclosure": "Korábban rögzített hipotetikus történelmi vélemény.",
                "deterministic_fallback": False,
                "publication_status": "reused_existing",
            }
        else:
            brief = simulate_historical_figure(event, profile, client)
            regenerated_any = True
        brief["relevance_check"] = profile.get("relevance_check") or {}
        brief["selection_rationale_internal"] = profile.get("selection_rationale_internal") or ""
        briefs.append(brief)
    _assign_distinct_provocative_questions(event, briefs, profiles, client)
    force_debate = os.getenv("AGORA_REGENERATE_DEBATE", "").strip().casefold() == "true"
    saved_verdict = str(event.get("frozen_verdict") or "").strip()
    deterministic_verdict_fallback = False
    if saved_verdict and not force_debate and not regenerated_any:
        verdict = saved_verdict
    else:
        verdict = build_inter_persona_debate(event, briefs, profiles, client)
        deterministic_verdict_fallback = bool(getattr(client, "_last_agora_debate_fallback", False))
    return {"engine":"AGORA_GEMINI_TWO_POSITION_DEBATE_M2.0","event_id":event.get("event_id"),
      "event_title":event.get("representative_title") or event.get("title"),"figure_count":2,
      "commentary_count":2,"debate_count":1,"debate_enabled":True,"briefs":briefs,"verdict":verdict,
      "deterministic_verdict_fallback":deterministic_verdict_fallback,
      "status":"awaiting_automated_quality_gate","publishing":False}
