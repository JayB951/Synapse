"""GroqCloud text-generation fallback for WORLD SHARDS.

Uses Groq's OpenAI-compatible Chat Completions API. Only genuine daily
quota exhaustion is persisted; short-lived per-minute throttling is retried.
"""
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from ai_usage_telemetry import record_usage, mark_last_usage_outcome

LOGGER = logging.getLogger("world-shards-groq")
API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-120b"
QUOTA_MARKER = Path(".world-shards-groq-quota-exhausted")
TZ = ZoneInfo("Europe/Budapest")
TPM_RETRIES = 3
GROQ_MAX_COMPLETION_TOKENS = 1800


def configured():
    return bool(os.getenv("GROQ_API_KEY", "").strip())


def _is_daily_quota_error(detail):
    lowered = str(detail or "").lower()
    daily_markers = (
        "tokens per day",
        "requests per day",
        "tokens_per_day",
        "requests_per_day",
        "per day limit",
        "daily limit",
        "daily quota",
        "daily token quota",
        "daily request quota",
    )
    return any(marker in lowered for marker in daily_markers)


def quota_exhausted():
    try:
        data = json.loads(QUOTA_MARKER.read_text(encoding="utf-8"))
        if data.get("date") != datetime.now(TZ).date().isoformat():
            return False
        # Older versions incorrectly persisted generic "rate limit reached"
        # errors. A TPM marker is temporary and must not block today's run.
        detail = str(data.get("detail") or "")
        if "tokens per minute" in detail.lower() or "tokens_per_minute" in detail.lower():
            return False
        return data.get("scope", "daily") == "daily"
    except (OSError, ValueError, TypeError):
        return False


def mark_quota_exhausted(detail=""):
    payload = {
        "date": datetime.now(TZ).date().isoformat(),
        "scope": "daily",
        "detail": str(detail)[:500],
    }
    try:
        QUOTA_MARKER.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        LOGGER.warning("Groq kvótajelző nem menthető: %s", error)


def _retry_delay(response, detail):
    header = response.headers.get("retry-after") if getattr(response, "headers", None) else None
    if header:
        try:
            return max(1.0, min(float(header), 60.0))
        except (TypeError, ValueError):
            pass
    match = re.search(r"try again in\s+([0-9]+(?:\.[0-9]+)?)s", str(detail), re.IGNORECASE)
    if match:
        return max(1.0, min(float(match.group(1)) + 0.5, 60.0))
    reset = response.headers.get("x-ratelimit-reset-tokens") if getattr(response, "headers", None) else None
    if reset:
        match = re.match(r"([0-9]+(?:\.[0-9]+)?)s", str(reset))
        if match:
            return max(1.0, min(float(match.group(1)) + 0.5, 60.0))
    return 5.0


def generate_text(
    prompt,
    system_prompt="You are a precise Hungarian-language editorial assistant. Follow the prompt exactly.",
    model=None,
    max_tokens=4096,
    temperature=0.25,
    json_mode=True,
    timeout=120,
):
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Hiányzik a GROQ_API_KEY.")
    if quota_exhausted():
        raise RuntimeError("A Groq napi kvótája ebben a budapesti naptári napon már kimerült.")

    model_name = (model or os.getenv("GROQ_MODEL") or DEFAULT_MODEL).strip()
    if model_name == "gpt-oss-120b":
        model_name = "openai/gpt-oss-120b"

    # Keep one large request from consuming most of the free 8K TPM window.
    completion_limit = min(max(1, int(max_tokens)), GROQ_MAX_COMPLETION_TOKENS)
    body = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": str(prompt)},
        ],
        "temperature": temperature,
        "max_completion_tokens": completion_limit,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    # GPT-OSS spends part of its completion budget on hidden reasoning.
    # Low reasoning leaves enough of the free-tier completion budget for the
    # actual structured editorial JSON, especially for the compact Unsolved item.
    if "gpt-oss" in model_name.lower():
        body["reasoning_effort"] = "low"

    json_mode_retry_used = False
    for attempt in range(TPM_RETRIES + 2):
        request_started_at = time.monotonic()
        try:
            response = requests.post(
                API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=timeout,
            )
        except requests.RequestException as error:
            record_usage(
                "groq", model_name, status="provider_error", error=error,
                duration_ms=int((time.monotonic() - request_started_at) * 1000),
                metadata={"attempt": attempt + 1, "token_usage": "unknown"},
            )
            raise RuntimeError(f"Groq hálózati hiba: {error}") from error

        if (
            response.status_code == 400
            and json_mode
            and not json_mode_retry_used
            and "json_validate_failed" in (response.text or "").lower()
        ):
            detail = (response.text or "")[:1200]
            record_usage(
                "groq", model_name, status="provider_error", error=detail,
                duration_ms=int((time.monotonic() - request_started_at) * 1000),
                request_id=(getattr(response, "headers", {}) or {}).get("x-request-id"),
                metadata={
                    "attempt": attempt + 1,
                    "token_usage": "unknown",
                    "retry_reason": "json_validate_failed",
                },
            )
            json_mode_retry_used = True
            body.pop("response_format", None)
            body["messages"][-1]["content"] = (
                str(body["messages"][-1]["content"])
                + "\n\nReturn exactly one syntactically valid JSON object. "
                  "Do not use Markdown fences, comments, or text outside the JSON."
            )
            LOGGER.warning(
                "Groq json_validate_failed; retrying once without constrained JSON mode."
            )
            continue

        if response.status_code == 429:
            detail = (response.text or "")[:1200]
            if _is_daily_quota_error(detail):
                mark_quota_exhausted(detail)
                record_usage("groq", model_name, status="provider_error", error=detail)
                raise RuntimeError(f"Groq napi kvótakorlát: {detail}")
            lowered = detail.lower()
            is_tpm = "tokens per minute" in lowered or "tokens_per_minute" in lowered
            if is_tpm and attempt < TPM_RETRIES:
                record_usage("groq", model_name, status="provider_error", error=detail)
                delay = _retry_delay(response, detail)
                LOGGER.warning(
                    "Groq perces tokenkorlát (TPM); %.1f másodperc várakozás, újrapróbálkozás %s/%s.",
                    delay, attempt + 1, TPM_RETRIES,
                )
                time.sleep(delay)
                continue
            record_usage("groq", model_name, status="provider_error", error=detail)
            raise RuntimeError(f"Groq HTTP 429 (nem napi kvóta): {detail}")
        if response.status_code >= 400:
            detail = (response.text or "")[:1200]
            record_usage("groq", model_name, status="provider_error", error=detail)
            raise RuntimeError(f"Groq HTTP {response.status_code}: {detail}")

        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            record_usage("groq", model_name, usage=data.get("usage") or {},
                         prompt=str(system_prompt) + "\n" + str(prompt), output="")
            mark_last_usage_outcome("rejected_empty_response")
            raise RuntimeError("Groq nem adott vissza választ.")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        content = str(content or "").strip()
        usage = data.get("usage") or {}
        if not content:
            record_usage("groq", model_name, usage=usage,
                         prompt=str(system_prompt) + "\n" + str(prompt), output="")
            mark_last_usage_outcome("rejected_empty_response")
            finish_reason = choices[0].get("finish_reason") or "unknown"
            raise RuntimeError(
                "Groq üres választ adott "
                f"(finish_reason={finish_reason}, "
                f"completion_tokens={usage.get('completion_tokens', 'unknown')}, "
                f"message_keys={','.join(sorted(message.keys()))})."
            )

        record_usage(
            "groq", model_name, usage=usage,
            prompt=str(system_prompt) + "\n" + str(prompt), output=content,
            duration_ms=int((time.monotonic() - request_started_at) * 1000),
            request_id=data.get("id"),
        )
        return content

    raise RuntimeError("Groq TPM újrapróbálkozások kimerültek.")


def generate_json(prompt, system_prompt=None, **kwargs):
    raw = generate_text(
        prompt,
        system_prompt=system_prompt or (
            "You are a precise editorial assistant. Return exactly one valid JSON object, "
            "without Markdown fences or commentary."
        ),
        json_mode=True,
        **kwargs,
    )
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Groq válasza nem érvényes JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise RuntimeError("Groq JSON-válaszának objektumnak kell lennie.")
    return parsed
