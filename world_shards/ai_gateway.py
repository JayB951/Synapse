"""Provider transport layer for the World Shards edition pipeline.

This module owns provider HTTP calls only. It deliberately does not choose a
provider, perform editorial retries, or interpret quality verdicts. The caller
owns the per-section provider stage and passes explicit configuration.
"""
import json
import logging
import os
import time

import requests

from ai_usage_telemetry import record_usage
from world_shards.provider_errors import is_cloudflare_daily_quota_exhausted
from world_shards.quota_policy import provider_budget_status

LOGGER = logging.getLogger("world-shards-ai-gateway")
CLOUDFLARE_DEFAULT_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
DEFAULT_GEMINI_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "summary": {"type": "STRING"},
        "body": {"type": "STRING"},
    },
    "required": ["title", "summary", "body"],
    "propertyOrdering": ["title", "summary", "body"],
}


def generate_cloudflare_text(
    prompt,
    *,
    max_output_tokens=4096,
    temperature=0.2,
    timeout=(15, 180),
    quota_marker=None,
):
    """Call Cloudflare Workers AI and return its raw text response."""
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not token:
        raise RuntimeError(
            "A Gemini modellek nem elérhetők, és a Cloudflare Workers AI harmadik "
            "szintű tartalékmodell hitelesítése hiányzik."
        )

    model_name = (
        os.getenv("CLOUDFLARE_TEXT_MODEL", CLOUDFLARE_DEFAULT_MODEL).strip()
        or CLOUDFLARE_DEFAULT_MODEL
    )
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        f"/ai/run/{model_name}"
    )
    request_payload = {
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a precise Hungarian-language editorial assistant. "
                    "Follow the user prompt exactly. Return only one valid JSON object, "
                    "without markdown fences or commentary."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "max_tokens": int(max_output_tokens),
        "temperature": float(temperature),
        "response_format": {"type": "json_object"},
    }

    response = None
    request_started_at = None
    for attempt in range(1, 4):
        request_started_at = time.monotonic()
        try:
            response = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=request_payload,
                timeout=timeout,
            )
            break
        except requests.RequestException as error:
            record_usage(
                "cloudflare", model_name, status="provider_error", error=error,
                duration_ms=int((time.monotonic() - request_started_at) * 1000),
                metadata={"attempt": attempt, "token_usage": "unknown", "retrying": attempt < 3},
            )
            if attempt >= 3 or not isinstance(
                error, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
            ):
                raise
            delay = 5 * attempt
            LOGGER.warning(
                "Cloudflare Workers AI hálózati időtúllépés/kapcsolati hiba "
                "(%s/3); újrapróbálkozás %s másodperc múlva.",
                attempt,
                delay,
            )
            time.sleep(delay)

    if response.status_code >= 400:
        detail = (response.text or "")[:1200]
        error_payload = None
        try:
            error_payload = response.json()
        except (ValueError, TypeError, AttributeError):
            error_payload = None
        record_usage(
            "cloudflare", model_name, status="provider_error", error=detail,
            duration_ms=int((time.monotonic() - request_started_at) * 1000),
            metadata={"token_usage": "unknown"},
            request_id=(getattr(response, "headers", {}) or {}).get("cf-ray"),
        )
        if is_cloudflare_daily_quota_exhausted(payload=error_payload, detail=detail):
            if quota_marker is not None:
                quota_marker(detail)
            LOGGER.error(
                "Cloudflare napi Workers AI keret kimerült; a mai futásban "
                "nem próbáljuk újra ezt a szolgáltatót."
            )
        raise RuntimeError(
            f"Cloudflare Workers AI fallback HTTP {response.status_code}: {detail}"
        )

    try:
        payload = response.json()
    except (ValueError, TypeError) as error:
        detail = (response.text or str(error))[:1200]
        record_usage(
            "cloudflare", model_name, status="provider_error", error=detail,
            duration_ms=int((time.monotonic() - request_started_at) * 1000),
            request_id=(getattr(response, "headers", {}) or {}).get("cf-ray"),
            metadata={"token_usage": "unknown", "response_json_invalid": True},
        )
        raise RuntimeError("Cloudflare Workers AI érvénytelen JSON-választ adott: " + detail) from error

    if payload.get("success") is False:
        error_payload = payload.get("errors") or payload
        detail = json.dumps(error_payload, ensure_ascii=False)[:1200]
        record_usage(
            "cloudflare", model_name, status="provider_error", error=detail,
            duration_ms=int((time.monotonic() - request_started_at) * 1000),
            request_id=(getattr(response, "headers", {}) or {}).get("cf-ray"),
            metadata={"token_usage": "unknown", "provider_success": False},
        )
        if is_cloudflare_daily_quota_exhausted(payload=payload, detail=detail):
            if quota_marker is not None:
                quota_marker(detail)
            LOGGER.error(
                "Cloudflare napi Workers AI keret kimerült (HTTP %s / success=false); "
                "a mai futásban nem próbáljuk újra ezt a szolgáltatót.",
                response.status_code,
            )
        raise RuntimeError("Cloudflare Workers AI fallback hiba: " + detail)

    result_data = payload.get("result") or {}
    generated_text = result_data.get("response") or ""
    choices = result_data.get("choices") or payload.get("choices") or []
    if not generated_text and choices and isinstance(choices[0], dict):
        choice = choices[0]
        message = choice.get("message") or {}
        delta = choice.get("delta") or {}
        generated_text = (
            message.get("content")
            or message.get("reasoning_content")
            or message.get("reasoning")
            or delta.get("content")
            or choice.get("text")
            or ""
        )

    if not generated_text:
        generated_text = (
            result_data.get("text")
            or result_data.get("output")
            or payload.get("response")
            or ""
        )

    if isinstance(generated_text, list):
        generated_text = "\n".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in generated_text
        )
    generated_text = str(generated_text).strip()

    if not generated_text:
        first_choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        first_message = first_choice.get("message") or {}
        first_delta = first_choice.get("delta") or {}
        response_shape = {
            "top_level_keys": sorted(payload.keys()),
            "result_keys": sorted(result_data.keys()) if isinstance(result_data, dict) else [],
            "choice_count": len(choices),
            "choice_keys": sorted(first_choice.keys()),
            "message_keys": sorted(first_message.keys()) if isinstance(first_message, dict) else [],
            "delta_keys": sorted(first_delta.keys()) if isinstance(first_delta, dict) else [],
            "finish_reason": first_choice.get("finish_reason"),
            "content_type": type(first_message.get("content")).__name__ if isinstance(first_message, dict) else None,
            "model": model_name,
        }
        detail = json.dumps(response_shape, ensure_ascii=False)
        record_usage(
            "cloudflare", model_name, usage=result_data.get("usage") or payload.get("usage") or {},
            prompt=prompt, output="", status="provider_error", error=detail,
            duration_ms=int((time.monotonic() - request_started_at) * 1000),
            request_id=(getattr(response, "headers", {}) or {}).get("cf-ray"),
        )
        raise RuntimeError(
            "A Cloudflare Workers AI fallback nem tartalmazott kinyerhető szöveget: "
            + detail
        )

    usage = result_data.get("usage") or payload.get("usage") or {}
    record_usage(
        "cloudflare", model_name, usage=usage, prompt=prompt, output=generated_text,
        duration_ms=int((time.monotonic() - request_started_at) * 1000),
        request_id=getattr(response, "headers", {}).get("cf-ray"),
    )
    LOGGER.warning(
        "Gemini modellek átmeneti hibája/kvótakorlátja miatt Cloudflare Workers AI fallback használva: %s",
        model_name,
    )
    return generated_text


def generate_gemini_text(
    prompt,
    *,
    api_key,
    model_name,
    response_schema=None,
    max_output_tokens=4096,
    timeout=60,
    quota_marker=None,
):
    """Call one explicitly selected Gemini model and return its raw text."""
    if not api_key:
        raise RuntimeError("Hiányzik a GEMINI_API_KEY; a Gemini-próbálkozás nem indítható.")
    if not model_name:
        raise RuntimeError("A Gemini-modell neve nincs beállítva.")

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": max_output_tokens,
            "responseMimeType": "application/json",
            "responseSchema": response_schema or DEFAULT_GEMINI_SCHEMA,
        },
    }
    model_url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_name}:generateContent"
    )
    LOGGER.info("Gemini transport request: %s", model_name)
    started_at = time.monotonic()
    try:
        response = requests.post(
            model_url,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except requests.RequestException as error:
        record_usage("gemini", model_name, status="provider_error", error=error)
        raise RuntimeError(f"Gemini hálózati hiba ({model_name}): {error}") from error

    if response.status_code >= 400:
        detail = (response.text or "")[:1500]
        record_usage(
            "gemini", model_name, status="provider_error", error=detail,
            metadata={
                "http_status": response.status_code,
                "retryable": response.status_code in (408, 500, 502, 503, 504),
                "quota_or_rate_limit": response.status_code == 429,
            },
        )
        if response.status_code == 429 and quota_marker is not None:
            # Do not retry the same prompt against Gemini's secondary model after
            # a 429. The per-day breaker skips both Gemini tiers for this edition
            # and lets the orchestrator continue with Cloudflare, then Groq.
            quota_marker(f"Gemini HTTP 429 ({model_name}): {detail}")
        raise RuntimeError(
            f"Gemini API hiba ({response.status_code}, {model_name}): {detail}"
        )

    try:
        result = response.json()
    except (ValueError, TypeError) as error:
        record_usage(
            "gemini", model_name, status="provider_error", error=error,
            duration_ms=int((time.monotonic() - started_at) * 1000),
            request_id=(getattr(response, "headers", {}) or {}).get("x-request-id"),
            metadata={"token_usage": "unknown", "response_json_invalid": True},
        )
        raise RuntimeError(
            f"A Gemini API érvénytelen JSON-választ adott ({model_name}): {error}"
        ) from error

    if not isinstance(result, dict):
        detail = "A Gemini API válaszának JSON-objektumnak kell lennie."
        record_usage(
            "gemini", model_name, status="provider_error", error=detail,
            prompt=prompt, output="", duration_ms=int((time.monotonic() - started_at) * 1000),
            request_id=(getattr(response, "headers", {}) or {}).get("x-request-id"),
        )
        raise RuntimeError(detail)

    record_usage(
        "gemini", model_name, usage=result.get("usageMetadata") or {},
        prompt=prompt,
        output="\n".join(part.get("text", "") for candidate in (result.get("candidates") or [])
                         for part in candidate.get("content", {}).get("parts", []) if part.get("text")),
        duration_ms=int((time.monotonic() - started_at) * 1000),
        request_id=(getattr(response, "headers", {}) or {}).get("x-request-id"),
    )
    try:
        candidates = result.get("candidates", [])
        if not candidates:
            raise RuntimeError("A Gemini API nem adott vissza feldolgozható választ.")
        candidate = candidates[0]
        finish_reason = candidate.get("finishReason")
        if finish_reason == "MAX_TOKENS":
            raise RuntimeError("A Gemini válasza elérte a kimeneti tokenkorlátot.")
        parts = candidate.get("content", {}).get("parts", [])
        generated_text = "\n".join(
            part.get("text", "") for part in parts if part.get("text")
        ).strip()
        if not generated_text:
            raise RuntimeError("A Gemini API üres választ adott.")
        return generated_text
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise RuntimeError(
            f"A Gemini API válaszának feldolgozása sikertelen ({model_name}): {error}"
        ) from error


def generate_groq_text(
    prompt,
    *,
    generator,
    system_prompt,
    model,
    max_tokens,
    temperature=0.2,
    json_mode=True,
    timeout=120,
):
    """Delegate Groq transport to the established quota-aware Groq client."""
    return generator(
        prompt,
        system_prompt=system_prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        json_mode=json_mode,
        timeout=timeout,
    )



# Provider state and availability live here so the processor remains provider-agnostic.
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from gemini_budget import gemini_unavailable, quota_exhausted as gemini_quota_exhausted, mark_http_429
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_text as groq_generate_text
CLOUDFLARE_QUOTA_MARKER = Path(".world-shards-cloudflare-quota-exhausted")
_ACTIVE_PROVIDER = "gemini_primary"
_ACTIVE_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
_ACTIVE_SECTION = None
_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()
UNSOLVED_GROQ_MODEL = os.getenv("UNSOLVED_GROQ_MODEL", "openai/gpt-oss-20b").strip()
UNSOLVED_GROQ_MAX_TOKENS = 1800

def set_active_provider(provider, model, section=None):
    global _ACTIVE_PROVIDER, _ACTIVE_MODEL, _ACTIVE_SECTION
    _ACTIVE_PROVIDER, _ACTIVE_MODEL = str(provider or "gemini_primary"), str(model or "")
    if section is not None: _ACTIVE_SECTION = str(section)
    return get_active_context()

def reset_active_provider():
    global _ACTIVE_PROVIDER, _ACTIVE_MODEL, _ACTIVE_SECTION
    _ACTIVE_PROVIDER, _ACTIVE_MODEL, _ACTIVE_SECTION = "gemini_primary", os.getenv("GEMINI_MODEL", "gemini-3.8-flash"), None

def get_active_provider(): return _ACTIVE_PROVIDER
def get_active_model(): return _ACTIVE_MODEL
def get_active_context(): return {"provider": _ACTIVE_PROVIDER, "model": _ACTIVE_MODEL, "section": _ACTIVE_SECTION}

def cloudflare_quota_exhausted():
    try:
        marker = json.loads(CLOUDFLARE_QUOTA_MARKER.read_text(encoding="utf-8"))
        return marker.get("date") == datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
    except (OSError, ValueError, TypeError): return False

def mark_cloudflare_quota_exhausted(detail=""):
    payload = {"date": datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat(), "detail": str(detail)[:500]}
    try: CLOUDFLARE_QUOTA_MARKER.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError as error: LOGGER.warning("Cloudflare kvótajelző nem menthető: %s", error)

def provider_available(provider, model=None, section=None, estimated_tokens=0):
    # Gemini 429 blocks both Gemini tiers for this Budapest-local edition day.
    # The quota marker still distinguishes per-minute limits from daily exhaustion.
    if provider in ("gemini_primary", "gemini_secondary"):
        if provider == "gemini_secondary" and not (model or _FALLBACK_MODEL): return False, "A második Gemini-modell nincs konfigurálva."
        if gemini_unavailable():
            if gemini_quota_exhausted(): return False, "A Gemini napi kvótája kimerült."
            return False, "A Gemini HTTP 429 miatt a mai kiadásban letiltva."
        budget = provider_budget_status("gemini", section_code=section or _ACTIVE_SECTION, minimum_required=estimated_tokens)
        if not budget["allowed"]: return False, budget["reason"]
        return True, ""
    if provider == "cloudflare":
        if not (os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip() and os.getenv("CLOUDFLARE_API_TOKEN", "").strip()): return False, "Cloudflare tartalék hitelesítése hiányzik."
        if cloudflare_quota_exhausted(): return False, "Cloudflare napi ingyenes kerete már kimerült."
        budget = provider_budget_status("cloudflare", section_code=section or _ACTIVE_SECTION, minimum_required=estimated_tokens)
        if not budget["allowed"]: return False, budget["reason"]
        return True, ""
    if provider == "groq":
        if not groq_configured(): return False, "Groq nincs konfigurálva."
        if groq_quota_exhausted(): return False, "A Groq napi kvótája kimerült."
        budget = provider_budget_status("groq", section_code=section or _ACTIVE_SECTION, minimum_required=estimated_tokens)
        if not budget["allowed"]: return False, budget["reason"]
        return True, ""
    return False, f"Ismeretlen AI-szolgáltató: {provider}"

def generate_active_text(prompt, *, response_schema=None, max_output_tokens=4096, model_override=None, gemini_timeout=60, cloudflare_timeout=(15, 180)):
    provider = _ACTIVE_PROVIDER
    if provider in ("gemini_primary", "gemini_secondary") and gemini_unavailable():
        raise RuntimeError("A Gemini ebben a budapesti kiadási napon HTTP 429 után letiltva; a Cloudflare/Groq fallback következik.")
    if provider == "cloudflare":
        return generate_cloudflare_text(prompt, max_output_tokens=max_output_tokens, temperature=0.2, timeout=cloudflare_timeout, quota_marker=mark_cloudflare_quota_exhausted)
    if provider == "groq":
        unsolved = _ACTIVE_SECTION == "unsolved"
        return generate_groq_text(prompt, generator=groq_generate_text,
            system_prompt="You are a precise Hungarian-language editorial assistant. Follow the prompt exactly and return one valid JSON object only.",
            model=model_override or _ACTIVE_MODEL,
            max_tokens=(UNSOLVED_GROQ_MAX_TOKENS if unsolved and max_output_tokens == 4096 else max_output_tokens),
            temperature=0.2, json_mode=not unsolved, timeout=120)
    model_name = _ACTIVE_MODEL or (os.getenv("GEMINI_MODEL", "gemini-3.8-flash") if provider == "gemini_primary" else _FALLBACK_MODEL)
    return generate_gemini_text(prompt, api_key=os.getenv("GEMINI_API_KEY", "").strip(), model_name=model_override or model_name,
        response_schema=response_schema, max_output_tokens=max_output_tokens, timeout=gemini_timeout, quota_marker=mark_http_429)
