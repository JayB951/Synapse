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

from gemini_budget import mark_quota_exhausted, quota_exhausted as gemini_quota_exhausted
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from agora_historical_matching import match_figure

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
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        self.fallback_model = (
            fallback_model or os.getenv("GEMINI_FALLBACK_MODEL") or ""
        ).strip()
        self.session = session or requests.Session()
        self.sleep = sleep
        self.last_used_model = None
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

    def _generate_cloudflare_json(self, system_instruction, payload):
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
                        system_instruction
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
            raise GeminiError(f"Cloudflare Workers AI tartalékmodell hálózati/API-hibája: {exc}") from exc
        if data.get("success") is False:
            raise GeminiError(
                "Cloudflare Workers AI tartalékmodell-hiba: "
                + _safe_json(data.get("errors") or data)[:1200]
            )
        result = data.get("result") or {}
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
        parsed = _parse_json_object(raw, "Cloudflare Workers AI")
        self.last_used_model = f"cloudflare:{self.cloudflare_model}"
        LOGGER.warning("AGORA Cloudflare Workers AI tartalékmodellre váltott: %s", self.cloudflare_model)
        return parsed

    def _generate_groq_json(self, system_instruction, payload):
        if not groq_configured() or groq_quota_exhausted():
            raise GeminiError("A Groq tartalékmodell nincs konfigurálva vagy a napi kvótája kimerült.")
        parsed = groq_generate_json(
            _safe_json(payload),
            system_prompt=(
                system_instruction
                + "\\n\\nReturn exactly one valid JSON object. "
                "Do not use Markdown fences or add commentary."
            ),
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
            max_tokens=8192,
            temperature=0.25,
            timeout=TIMEOUT_SECONDS,
        )
        self.last_used_model = "groq:" + os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
        LOGGER.warning("AGORA GroqCloud tartalékmodellre váltott: %s", self.last_used_model)
        return parsed

    def generate_json(self, system_instruction, payload, response_schema):
        if not self.api_key or gemini_quota_exhausted():
            LOGGER.warning("AGORA: Gemini nem használható; Cloudflare Workers AI tartalékmodell indul.")
            if self.cloudflare_account_id and self.cloudflare_api_token:
                try:
                    return self._generate_cloudflare_json(system_instruction, payload)
                except Exception as cloudflare_error:
                    LOGGER.warning("AGORA Cloudflare fallback hiba; Groq következik: %s", cloudflare_error)
            return self._generate_groq_json(system_instruction, payload)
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
                    response = self.session.post(
                        url,
                        params={"key": self.api_key},
                        json=body,
                        timeout=TIMEOUT_SECONDS,
                    )
                    status = response.status_code
                    if status in (429, 500, 502, 503, 504):
                        detail = (response.text or "")[:1200]
                        last_error = f"Gemini átmeneti HTTP-hiba: {status}: {detail}"
                        quota_exhausted = status == 429 and any(
                            marker in detail.lower()
                            for marker in ("free_tier_requests", "quota exceeded", "per day limit", "daily limit")
                        )
                        if quota_exhausted:
                            mark_quota_exhausted(detail)
                            LOGGER.warning(
                                "AGORA: Gemini napi kvóta kimerült; Cloudflare Workers AI tartalékmodell indul."
                            )
                            try:
                                return self._generate_cloudflare_json(system_instruction, payload)
                            except Exception as cloudflare_error:
                                LOGGER.warning("AGORA Cloudflare quota-fallback hiba; Groq következik: %s", cloudflare_error)
                                return self._generate_groq_json(system_instruction, payload)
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
                    if not candidates:
                        raise GeminiError("A Gemini nem adott vissza használható jelöltet.")
                    parts = candidates[0].get("content", {}).get("parts", [])
                    raw = "".join(part.get("text", "") for part in parts if part.get("text"))
                    if not raw:
                        raise GeminiError("A Gemini válasza üres.")
                    parsed = _parse_json_object(raw, "Gemini")
                    self.last_used_model = model
                    if model != self.model:
                        LOGGER.warning("Gemini fallback model used successfully: %s", model)
                    return parsed
                except (GeminiError, ValueError) as exc:
                    last_error = f"Gemini válasz-/JSON-hiba ({model}): {exc}"
                    LOGGER.warning("AGORA Gemini-válaszhiba; következő modell vagy failover: %s", last_error)
                    break
                except requests.HTTPError as exc:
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
                    last_error = f"Gemini hálózati/API-hiba: {exc}"
                    LOGGER.warning("AGORA Gemini hálózati hiba; következő modell vagy failover: %s", last_error)
                    break
        if self.cloudflare_account_id and self.cloudflare_api_token:
            LOGGER.warning(
                "AGORA: a Gemini-modellek átmenetileg nem elérhetők; Cloudflare Workers AI tartalékmodell indul. Utolsó hiba: %s",
                last_error or "ismeretlen Gemini-hiba",
            )
            try:
                return self._generate_cloudflare_json(system_instruction, payload)
            except Exception as cloudflare_error:
                LOGGER.warning("AGORA Cloudflare fallback sikertelen; Groq következik: %s", cloudflare_error)
        return self._generate_groq_json(system_instruction, payload)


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
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "draft_text": {"type": "STRING"},
                    "evidence_notes": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "source_titles": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "provocative_question": {"type": "STRING"},
                },
                "required": ["id", "draft_text", "evidence_notes", "source_titles", "provocative_question"],
            },
        },
        "historical_disclosure": {"type": "STRING"},
        "provocative_question": {"type": "STRING"},
        "direct_quote_used": {"type": "BOOLEAN"},
    },
    "required": ["sections", "historical_disclosure", "provocative_question", "direct_quote_used"],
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


def translate_event_to_hungarian(event, client):
    """Translate the international news presentation into fluent Hungarian, retaining source facts."""
    articles = event.get("articles") or []
    if not articles:
        raise GeminiError("A nemzetközi hír fordításához nincs cikkanyag.")
    system = (
        "Fordítóként dolgozol a WORLD SHARDS magyar nyelvű magazinjának. "
        "Fordítsd magyarra a nemzetközi esemény címét és minden cikk címét, összefoglalóját. "
        "Ne hagyj meg idegen nyelvű címet vagy összefoglalót. Ne adj hozzá új tényt, "
        "ne rövidíts lényeges információt, ne változtasd meg a neveket, számokat, dátumokat "
        "vagy állítások jelentését. Természetes, pontos, szerkesztett magyar nyelvet használj. "
        "Az articles tömb sorrendje és elemszáma egyezzen a bemenettel. Csak JSON-t adj."
    )
    payload = {
        "event_title": event.get("representative_title") or event.get("title"),
        "articles": [
            {"title": item.get("title"), "summary": item.get("summary")}
            for item in articles
        ],
    }
    result = client.generate_json(system, payload, TRANSLATION_SCHEMA)
    translated = result.get("articles")
    if not isinstance(translated, list) or len(translated) != len(articles):
        raise GeminiError("A nemzetközi hír fordítása hiányos: a cikkek száma nem egyezik.")
    title = str(result.get("event_title_hu") or "").strip()
    clean_articles = []
    for original, translated_article in zip(articles, translated):
        translated_title = str(translated_article.get("title_hu") or "").strip()
        translated_summary = str(translated_article.get("summary_hu") or "").strip()
        if not translated_title or (original.get("summary") and not translated_summary):
            raise GeminiError("A nemzetközi hír valamelyik címe vagy összefoglalója nem lett lefordítva.")
        clean_articles.append({
            "title": translated_title,
            "summary": translated_summary,
        })

    # Some otherwise usable model responses omit only the event-level headline.
    # Reuse the first translated article headline rather than discarding the
    # entire AGORA package and leaving the daily edition two items short.
    if not title:
        title = next((item["title"] for item in clean_articles if item.get("title")), "")
        if title:
            LOGGER.warning(
                "A fordító nem adott külön eseménycímet; az első lefordított cikkcím lett használva."
            )
        else:
            title = "Nemzetközi hírek"
            LOGGER.warning(
                "A fordító nem adott eseménycímet; semleges magyar AGORA-cím lett használva."
            )

    return {"event_title": title, "articles": clean_articles, "language": "hu"}


def _event_payload(event):
    return {
        "event_id": event.get("event_id"),
        "title": event.get("representative_title") or event.get("title"),
        "scope": event.get("scope"),
        "latest_published_at": event.get("latest_published_at"),
        "articles": [
            {
                "publisher": item.get("source_name") or item.get("source_code"),
                "title": item.get("title"),
                "published_at": item.get("published_at"),
                "url": item.get("url"),
                "summary": item.get("summary"),
            }
            for item in event.get("articles", [])
        ],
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


def select_historical_figures(event, catalog, client, excluded_figure_ids=None,
                              prefer_hungarian=False, recent_figure_ids=None):
    """Select two distinct people using a names-only shortlist and a separate relevance check.

    If all providers fail the relevance request, retain two catalogue-backed analytical
    voices, but explicitly mark their connection as indirect rather than inventing relevance.
    """
    excluded = set(excluded_figure_ids or [])
    recent = set(recent_figure_ids or []) | excluded
    figures = [x for x in (catalog.get("figures") or []) if x.get("id") not in excluded]
    fresh = [x for x in figures if x.get("id") not in recent]
    if len(fresh) >= 2:
        figures = fresh

    ranked = []
    for profile in figures:
        match = match_figure(event, profile)
        exact_score = int((match or {}).get("score") or 0)
        broad_score = _broad_profile_score(event, profile)
        hungarian = bool(profile.get("hungarian_tradition") or profile.get("nationality") == "magyar")
        ranked.append((profile, exact_score + broad_score, exact_score, broad_score, hungarian))
    ranked.sort(key=lambda row: (
        -row[1], -(int(row[4]) if prefer_hungarian else 0), str(row[0].get("id") or "")
    ))
    shortlist = ranked[:12]
    if prefer_hungarian:
        present = {row[0].get("id") for row in shortlist}
        shortlist.extend([
            row for row in ranked
            if row[4] and row[0].get("id") not in present
        ][:4])
    if len(shortlist) < 2:
        raise NoRelevantHistoricalPair("A katalógusban nincs két különböző, használható történelmi személy.")

    by_id = {row[0]["id"]: row[0] for row in shortlist}
    profiles = [_selection_profile(row[0]) for row in shortlist]

    # Pass 1 is deliberately small: names and short identifiers only. This avoids
    # sending the full historical catalogue into a token-limited provider.
    catalogue_index = [
        {
            "id": item["id"],
            "name": item.get("name"),
            "role": item.get("role"),
            "domains": (item.get("domains") or [])[:2],
            "topics": (item.get("topics") or [])[:2],
        }
        for item in profiles
    ]
    candidate_prompt = (
        "Első kiválasztási kör. A hír és az alábbi névjegyzék alapján válassz 5–8 lehetséges "
        "történelmi személyt további vizsgálatra. Most csak neveket, rövid szerepleírásokat és "
        "azonosítókat látsz; ne hozz végleges relevanciadöntést. A hír konfliktusát, intézményi, "
        "társadalmi, gazdasági vagy technológiai összefüggését mérlegeld. Magyar hírnél a magyar "
        "gondolkodók előnyt élvezhetnek, de nem automatikusan. Csak katalógusazonosítókat adj vissza JSON-ban."
    )
    candidate_payload = {
        "news": _selection_event_payload(event),
        "historical_name_index": catalogue_index,
        "prefer_hungarian_thinkers": bool(prefer_hungarian),
        "recent_figure_ids": sorted(recent),
        "required_candidate_count": "5–8, ha ennyi jelölt rendelkezésre áll",
    }
    candidate_result = {}
    try:
        candidate_result = client.generate_json(candidate_prompt, candidate_payload, CANDIDATE_SCHEMA)
    except Exception as error:
        LOGGER.warning("AGORA név szerinti előválasztás nem érhető el; helyi rangsor következik: %s", error)
    candidate_ids = candidate_result.get("candidate_figure_ids") if isinstance(candidate_result, dict) else None
    valid_candidates = (
        isinstance(candidate_ids, list)
        and 2 <= len(candidate_ids) <= 8
        and len(set(candidate_ids)) == len(candidate_ids)
        and all(item in by_id for item in candidate_ids)
    )
    if valid_candidates:
        candidates = [by_id[item] for item in candidate_ids]
    else:
        candidates = [row[0] for row in shortlist[:8]]
        LOGGER.warning("AGORA: hibás vagy hiányzó név szerinti shortlist; a helyi rangsor legjobb jelöltjei kerülnek vizsgálatra.")

    # Pass 2 sends full compact profiles only for the shortlist and requires a
    # separately evidenced connection for every candidate.
    relevance_prompt = (
        "Második kiválasztási kör – FÜGGETLEN RELEVANCIAVIZSGÁLAT. Minden jelöltet külön értékelj. "
        "A news_connection nevezze meg a hír pontos elemét és a profil konkrét gondolati elemét. "
        "Az opinion_angle mutassa meg, milyen sajátos, hírhez kötött álláspont következne a dokumentált "
        "gondolkodásából. Ha csak általános vagy távoli asszociáció van, is_relevant=false, és ezt mondd ki. "
        "A selected_figure_ids pontosan két különböző személyt tartalmazzon, ha van két érdemben kapcsolható "
        "jelölt. Ne találj ki történelmi tényt vagy személyes álláspontot. Csak JSON."
    )
    relevance_payload = {
        "news": _selection_event_payload(event),
        "candidate_profiles": [_selection_profile(item) for item in candidates],
        "required_checks_per_candidate": [
            "is_relevant", "news_connection", "opinion_angle", "supporting_profile_fields"
        ],
        "minimum_connection_words": 8,
        "minimum_opinion_angle_words": 8,
        "required_final_count": 2,
    }
    gate = {}
    try:
        gate = client.generate_json(relevance_prompt, relevance_payload, RELEVANCE_SCHEMA)
    except Exception as error:
        LOGGER.warning("AGORA részletes relevanciavizsgálat nem érhető el: %s", error)

    def complete_relevance_checks(candidate_gate):
        candidate_checks = candidate_gate.get("relevance_checks") if isinstance(candidate_gate, dict) else None
        if not isinstance(candidate_checks, list):
            return False
        candidate_by_id = {
            item.get("figure_id"): item for item in candidate_checks if isinstance(item, dict)
        }
        expected_ids = {item.get("id") for item in candidates}
        return len(candidate_by_id) == len(candidate_checks) and set(candidate_by_id) == expected_ids

    if not complete_relevance_checks(gate):
        groq_fallback = getattr(client, "_generate_groq_json", None)
        if callable(groq_fallback) and groq_configured() and not groq_quota_exhausted():
            LOGGER.warning("AGORA: hiányos relevanciaválasz; egyszeri Groq-ellenőrzés következik.")
            try:
                gate = groq_fallback(relevance_prompt, relevance_payload)
            except Exception as error:
                LOGGER.warning("AGORA Groq relevancia-visszaellenőrzés sikertelen: %s", error)

    checks = gate.get("relevance_checks") if isinstance(gate, dict) else None
    checks_by_id = {}
    if isinstance(checks, list):
        checks_by_id = {
            item.get("figure_id"): item for item in checks if isinstance(item, dict)
        }
    expected_candidate_ids = {item.get("id") for item in candidates}
    checks_complete = (
        isinstance(checks, list)
        and len(checks_by_id) == len(checks)
        and set(checks_by_id) == expected_candidate_ids
    )
    allowed_support_fields = {
        "core_ideas", "perspective_breadth", "decision_lens", "values_under_conflict",
        "cross_domain_relevance", "modern_applications", "topics", "domains", "keywords",
    }
    valid = []
    if checks_complete:
        for candidate in candidates:
            check = checks_by_id.get(candidate.get("id")) or {}
            connection = str(check.get("news_connection") or "").strip()
            angle = str(check.get("opinion_angle") or "").strip()
            supported_fields = check.get("supporting_profile_fields")
            supported_fields_valid = (
                isinstance(supported_fields, list)
                and bool(supported_fields)
                and all(field in allowed_support_fields and bool(candidate.get(field)) for field in supported_fields)
            )
            if (
                check.get("is_relevant") is True
                and len(connection.split()) >= 8
                and len(angle.split()) >= 8
                and supported_fields_valid
            ):
                valid.append((candidate, check))

    selected = []
    selected_ids = gate.get("selected_figure_ids") if isinstance(gate, dict) else None
    valid_by_id = {profile.get("id"): (profile, check) for profile, check in valid}
    if (
        isinstance(selected_ids, list)
        and len(selected_ids) == 2
        and len(set(selected_ids)) == 2
        and all(item in valid_by_id for item in selected_ids)
    ):
        selected = [valid_by_id[item] for item in selected_ids]
    elif len(valid) >= 2:
        selected = valid[:2]
        LOGGER.warning("AGORA: a két külön releváns jelöltet a validált rangsorból választottuk ki.")

    # The publication contract requires two named participants. If the providers
    # cannot validate a pair, use the two best remaining catalogue profiles as
    # explicitly INDIRECT analytical lenses. Never label this as direct relevance.
    indirect_fallback = False
    if len(selected) < 2:
        selected_profiles = {item[0].get("id") for item in selected}
        ranked_fallback = [
            row[0] for row in ranked
            if row[0].get("id") not in selected_profiles
        ]
        for profile in ranked_fallback:
            if len(selected) == 2:
                break
            ideas = profile.get("decision_lens") or profile.get("core_ideas") or profile.get("perspective_breadth") or []
            idea = str(ideas[0] if ideas else profile.get("role") or "dokumentált gondolkodási keret")
            event_title = str(event.get("representative_title") or event.get("title") or "a közölt hír")
            check = {
                "is_relevant": False,
                "connection_type": "indirect_analytical_lens",
                "news_connection": (
                    f"A hír konkrét tárgya: {event_title}. {profile.get('name')} esetében ez nem "
                    "közvetlen történelmi párhuzam; a kapcsolat kizárólag az alábbi általános elemzési "
                    f"szempontból áll: {idea}"
                ),
                "opinion_angle": (
                    f"A dokumentált gondolkodási keret ({idea}) alapján a hír következményeit "
                    "ezen a szemponton keresztül lehet kritikusan megvizsgálni; ez nem a személy "
                    "tényleges, mai eseményről szóló véleménye."
                ),
                "supporting_profile_fields": (
                    ["decision_lens"] if profile.get("decision_lens")
                    else ["core_ideas"] if profile.get("core_ideas")
                    else ["perspective_breadth"] if profile.get("perspective_breadth")
                    else ["domains"]
                ),
            }
            selected.append((profile, check))
            indirect_fallback = True

    if len(selected) != 2 or len({item[0].get("id") for item in selected}) != 2:
        raise NoRelevantHistoricalPair("A katalógusból nem állítható össze két különböző történelmi szereplő.")

    selected_current_ids = {item[0].get("id") for item in selected}
    if selected_current_ids & recent:
        fresh_selected = [item for item in selected if item[0].get("id") not in recent]
        fresh_ranked = [
            row[0] for row in ranked
            if row[0].get("id") not in recent and row[0].get("id") not in selected_current_ids
        ]
        if len(fresh_selected) + len(fresh_ranked) >= 2:
            replacement_profiles = fresh_selected + [
                (profile, {
                    "is_relevant": False,
                    "connection_type": "indirect_analytical_lens",
                    "news_connection": (
                        f"A hír ({event.get('representative_title') or event.get('title') or 'közölt esemény'}) "
                        "és a személy dokumentált elemzési kerete között csak közvetett kapcsolat áll fenn."
                    ),
                    "opinion_angle": (
                        f"A személy dokumentált gondolkodási kerete ({(profile.get('decision_lens') or profile.get('core_ideas') or ['általános elemzési szempont'])[0]}) "
                        "egy lehetséges kritikai nézőpontot ad, nem bizonyított személyes álláspontot."
                    ),
                    "supporting_profile_fields": ["decision_lens"] if profile.get("decision_lens") else ["core_ideas"],
                })
                for profile in fresh_ranked[:2 - len(fresh_selected)]
            ]
            if len(replacement_profiles) == 2:
                selected = replacement_profiles
                indirect_fallback = True

    return {
        "event_id": event.get("event_id"),
        "candidate_count": len(candidates),
        "selected_count": 2,
        "figures": [
            {
                "figure_id": profile["id"], "name": profile["name"],
                "role": profile.get("role"), "nationality": profile.get("nationality"),
                "core_ideas": profile.get("core_ideas", []), "works": profile.get("works", []),
                "limits": profile.get("limits"),
                "perspective_breadth": profile.get("perspective_breadth", []),
                "decision_lens": profile.get("decision_lens", []),
                "cross_domain_relevance": profile.get("cross_domain_relevance", []),
                "selection_rationale_internal": (gate.get("internal_rationale", "") if isinstance(gate, dict) else ""),
                "relevance_check": {
                    **(checks_by_id.get(profile["id"], {}) if isinstance(checks_by_id.get(profile["id"]), dict) else {}),
                    "news_connection": check.get("news_connection"),
                    "opinion_angle": check.get("opinion_angle"),
                    "supporting_profile_fields": check.get("supporting_profile_fields"),
                    "is_relevant": check.get("is_relevant", False),
                    "connection_type": check.get("connection_type", "direct" if check.get("is_relevant") else "indirect_analytical_lens"),
                },
            }
            for profile, check in selected
        ],
        "selection_policy": {
            "method": "names_only_shortlist_then_profile_relevance_check",
            "shortlist_count": len(candidates),
            "relevance_checks_completed": len(checks_by_id),
            "recent_figure_ids_considered": sorted(recent),
            "political_affinity_used": False,
            "forced_fill": indirect_fallback,
            "indirect_fallback_count": sum(1 for _, check in selected if check.get("connection_type") == "indirect_analytical_lens"),
            "independent_relevance_gate": True,
        },
        "status": "matched_with_indirect_fallback" if indirect_fallback else "matched",
    }

def _validate_agora_position(text, figure_name):
    sentences=[x.strip() for x in re.split(r"(?<=[.!?])\s+",str(text or "").strip()) if len(x.split())>=4]
    words=len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b",str(text or "")))
    if not 2<=len(sentences)<=5 or not 35<=words<=120:
        raise GeminiError(f"{figure_name}: 2–5 mondat és 35–120 szó szükséges (mondat: {len(sentences)}, szó: {words}).")


SIMULATION_SCHEMA = {
 "type":"OBJECT","properties":{
  "position":{"type":"STRING"},"evidence_notes":{"type":"ARRAY","items":{"type":"STRING"}},
  "source_titles":{"type":"ARRAY","items":{"type":"STRING"}},"provocative_question":{"type":"STRING"},
  "historical_disclosure":{"type":"STRING"},"direct_quote_used":{"type":"BOOLEAN"}},
 "required":["position","evidence_notes","source_titles","provocative_question","historical_disclosure","direct_quote_used"]}


def _simulation_result_is_valid(result, figure_name):
    if not isinstance(result, dict):
        return False
    position = str(result.get("position") or "").strip()
    question = str(result.get("provocative_question") or "").strip()
    if not position or not question.endswith("?") or len(question.split()) < 6:
        return False
    if result.get("direct_quote_used") is True:
        return False
    try:
        _validate_agora_position(position, figure_name)
    except GeminiError:
        return False
    return True


def _fallback_historical_simulation(event, profile, source_titles):
    """Last-resort, explicitly disclosed reconstruction when a model omits required fields."""
    name = str(profile.get("name") or "A történelmi vitapartner")
    core = profile.get("core_ideas") or []
    documented_basis = str(core[0] if core else profile.get("role") or "dokumentált történelmi szerep")
    event_title = str(event.get("representative_title") or event.get("title") or "a közölt esemény")
    position = (
        f"{name} dokumentált történelmi szerepéből és nézeteiből ({documented_basis}) kiindulva "
        "a hírben szereplő döntésnél a hatalom, az intézményi felelősség és a következmények viszonyát kell vizsgálni. "
        f"A hír címe: {event_title}. Ez önmagában nem bizonyítja a döntéshozók szándékát; "
        "a közölt tényeket és az intézkedés tényleges hatását külön kell mérlegelni."
    )
    return {
        "position": position,
        "provocative_question": "Milyen ellenőrizhető tény igazolja a közölt indokot, és ki ellenőrzi a döntéshozót?",
        "evidence_notes": ["A tartalék a hírben közölt címre és a történelmi profil dokumentált alapelveire támaszkodik; nem állít nem közölt tényt."],
        "source_titles": [source_titles[0]] if source_titles else [],
        "historical_disclosure": "A modell hiányos válasza miatt dokumentált történelmi profilból készült hipotetikus szerkesztői rekonstrukció.",
        "direct_quote_used": False,
        "deterministic_fallback": True,
    }


def simulate_historical_figure(event, profile, client):
    allowed=profile.get("works",[])
    titles=[x.get("title") for x in allowed if x.get("title")]
    system=("Írj MAGYARUL egy karakteres, konkrét VÉLEMÉNYT a hírről 2–5 összetett mondatban, 35–120 szóban. "
      "Kizárólag a hír tényeire reagálj, ne írj általános esszét. Pontosítsd az intézkedés tárgyát, az időrendet, "
      "a bevezető és módosító/kivezető döntéshozót, az eredeti célt és a most közölt indokot, amennyiben a hír ezeket közli. "
      "Gazdasági hírnél ne mosd össze a termelőt, beszállítót, kiskereskedelmi láncot, fogyasztót, államot és szabályozót; "
      "nevezd meg, kinek a költsége, bevétele, árrése vagy piaci ereje változik. Ha adat hiányzik, jelezd a bizonytalanságot. "
      "TILOS tényt, motivációt vagy oksági kapcsolatot kitalálni. Különítsd el a közölt tényt, értelmezést és feltételes kockázatot. "
      "NE játssz szerepet, ne írj első személyű történelmi szerepjátékot, és ne fogalmazz általános világnézeti esszét. "
      "A személy dokumentált értékrendje és döntési logikája alapján mondd ki a sajátos ítéletet a konkrét hírről: "
      "mi a helyes vagy hibás döntés, kinek kedvez, milyen következménnyel jár, és miben vitatkozna a másik emberrel. "
      "A szöveg legyen karakteres, konkrét és provokatív, ne mai pártpolitikai szócső. "
      "Kerüld az üres AI-közhelyeket és a másik vitapartner álláspontjának ismétlését. Egy éles, konkrét kérdést külön mezőben adj meg. "
      "Ne használj szó szerinti idézetet; csak a megadott történeti forrásokat használd. A szöveg hipotetikus rekonstrukció. "
      "Minden kötelező mezőt tölts ki; a provocative_question legalább hat szóból álló, kérdőjellel záruló kérdés legyen. Csak JSON.")
    payload={"news":_event_payload(event),"historical_person":{"id":profile.get("id"),"name":profile.get("name"),"role":profile.get("role"),"nationality":profile.get("nationality"),"lifespan":profile.get("lifespan"),"domains":profile.get("domains",[]),"topics":profile.get("topics",[]),"documented_core_ideas":profile.get("core_ideas",[]),"perspective_breadth":profile.get("perspective_breadth",[]),"decision_lens":profile.get("decision_lens",[]),"values_under_conflict":profile.get("values_under_conflict",[]),"cross_domain_relevance":profile.get("cross_domain_relevance",[]),"modern_applications":profile.get("modern_applications",[]),"documented_works":allowed,"historical_limits":profile.get("limits")},"required_analysis":["pontos intézkedés és mechanizmus","döntéshozók és időrend, ha ismert","eredeti cél és mostani indok, ha közölt","érintett szereplők és ütköző érdekek","a személy saját dokumentált elveiből fakadó ítélet"],"allowed_historical_source_titles":titles}
    try:
        result=client.generate_json(system,payload,SIMULATION_SCHEMA)
    except GeminiError as exc:
        LOGGER.warning("AGORA %s első kommentárgenerálása nem sikerült: %s",profile.get("name"),exc)
        result={}

    if not _simulation_result_is_valid(result,profile.get("name")):
        raise GeminiError(
            f"AGORA {profile.get('name')}: a normál véleménygenerálás nem ment át a minőségellenőrzésen; "
            "a vészhelyzeti véleménygenerálásra kell váltani."
        )

    position=str(result.get("position") or "").strip()
    question=str(result.get("provocative_question") or "").strip()
    notes=result.get("evidence_notes")
    cited=result.get("source_titles")
    if result.get("direct_quote_used") is True:
        raise GeminiError(f"{profile.get('name')}: a normál véleménygenerálás ellenőrizetlen szó szerinti idézetet jelölt.")
    _validate_agora_position(position,profile.get("name"))
    if not titles: raise GeminiError(f"{profile.get('name')}: nincs dokumentált katalógusforrás.")
    if not isinstance(cited,list) or not cited or any(x not in titles for x in cited): cited=[titles[0]]
    if not isinstance(notes,list) or not any(str(x).strip() for x in notes): notes=["A nézőpont a katalógusban rögzített dokumentált alapelvekre épül."]
    urls=[x["url"] for x in allowed if x.get("title") in cited and str(x.get("url","")).startswith("https://")]
    if not urls: urls=[x["url"] for x in allowed if str(x.get("url","")).startswith("https://")]
    if not urls: raise GeminiError(f"{profile.get('name')}: nincs érvényes történeti forrás URL.")
    news_urls=sorted({x.get("url") for x in event.get("articles",[]) if str(x.get("url") or "").startswith(("http://","https://"))})
    return {"figure_id":profile.get("id"),"figure_name":profile.get("name"),"figure_role":profile.get("role"),"figure_nationality":profile.get("nationality"),
      "event_id":event.get("event_id"),"event_title":event.get("representative_title") or event.get("title"),
      "historical_basis":{"core_ideas":profile.get("core_ideas",[]),"works":allowed,"profile_limitations":profile.get("limits")},
      "position":position,"provocative_question":question,"evidence_notes":[str(x).strip() for x in notes if str(x).strip()],
      "historical_source_urls":sorted(set(urls)),"news_source_urls":news_urls,
      "historical_disclosure":result.get("historical_disclosure") or "Dokumentált történelmi nézetek alapján készült hipotetikus rekonstrukció.",
      "deterministic_fallback":bool(result.get("deterministic_fallback",False)),
      "publication_status":"awaiting_automated_quality_gate"}




DEBATE_SCHEMA={"type":"OBJECT","properties":{"verdict":{"type":"STRING"}},"required":["verdict"]}


def build_inter_persona_debate(event, briefs, profiles, client):
    if len(briefs) != 2 or len(profiles) != 2 or profiles[0].get("id") == profiles[1].get("id"):
        raise GeminiError("A vitához pontosan két különböző történelmi személy szükséges.")

    system = (
        "Írj magyar nyelvű VITA-összegzést a két konkrét vélemény után. "
        "A szöveg természetes terjedelmű, egy vagy két jól felépített bekezdés legyen; "
        "ne igazodj mesterséges mondat- vagy szószámhoz. "
        "Érdemben ütköztesd a két álláspontot: mutasd meg, melyik érvelés melyik ponton meggyőző, "
        "hol téved vagy hagy figyelmen kívül fontos következményt, és mi az a valódi ellentét, "
        "amelyet nem lehet egyszerű középutas mondattal feloldani. "
        "A hír konkrét tényeiből és a két már megírt véleményből indulj ki; "
        "ne ismételd el a hírt vagy a kommentárokat, ne találj ki tényt, "
        "és ne próbálj mindenáron győztest hirdetni. "
        "A végén adj világos, tartalmi mérleget arról, mi marad nyitott kérdés. Csak JSON-t adj."
    )
    result = client.generate_json(
        system,
        {
            "news": _event_payload(event),
            "opinions": [
                {
                    "figure_id": brief.get("figure_id"),
                    "name": brief.get("figure_name"),
                    "core_ideas": (brief.get("historical_basis") or {}).get("core_ideas", []),
                    "opinion": brief.get("position"),
                }
                for brief in briefs
            ],
        },
        DEBATE_SCHEMA,
    )
    verdict = str(result.get("verdict") or "").strip()
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", verdict) if part.strip()]
    if not verdict or not 1 <= len(paragraphs) <= 2:
        raise GeminiError("A VITA összegzésnek egy vagy két érdemi, magyar nyelvű bekezdésből kell állnia.")
    return verdict

def build_gemini_commentary_package(event, selection, client):
    profiles=[{**x,"id":x.get("id") or x.get("figure_id")} for x in (selection.get("figures") or [])]
    if len(profiles)!=2 or any(not x.get("id") for x in profiles) or len({x["id"] for x in profiles})!=2:
        raise GeminiError("Az AGORA csomag pontosan két különböző személyt igényel.")
    briefs=[simulate_historical_figure(event,x,client) for x in profiles]
    for brief, profile in zip(briefs, profiles):
        brief["relevance_check"] = profile.get("relevance_check") or {}
        brief["selection_rationale_internal"] = profile.get("selection_rationale_internal") or ""
    verdict=build_inter_persona_debate(event,briefs,profiles,client)
    return {"engine":"AGORA_GEMINI_TWO_POSITION_DEBATE_M2.0","event_id":event.get("event_id"),
      "event_title":event.get("representative_title") or event.get("title"),"figure_count":2,
      "commentary_count":2,"debate_count":1,"debate_enabled":True,"briefs":briefs,"verdict":verdict,
      "status":"awaiting_automated_quality_gate","publishing":False}
