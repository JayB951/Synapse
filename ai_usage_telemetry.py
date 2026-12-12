"""Per-request AI token telemetry for WORLD SHARDS.

Only token counts and operational metadata are persisted; prompts and generated
content are never stored. Telemetry failures never interrupt publication.
"""
import contextvars
import json
import logging
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

LOGGER = logging.getLogger("world-shards-ai-usage")
_CONTEXT = contextvars.ContextVar("world_shards_ai_usage_context", default={})
_LAST_EVENT_ID = contextvars.ContextVar("world_shards_ai_usage_last_event", default=None)
_TZ = ZoneInfo("Europe/Budapest")


def set_usage_context(section_code=None, edition_date=None, operation=None, section_detail=None):
    current = dict(_CONTEXT.get() or {})
    if section_code is not None:
        current["section_code"] = str(section_code)
    if edition_date:
        current["edition_date"] = str(edition_date)
    if operation is not None:
        current["operation"] = str(operation)
    if section_detail is not None:
        current["section_detail"] = str(section_detail)
    _CONTEXT.set(current)
    return current


def get_usage_context():
    current = dict(_CONTEXT.get() or {})
    current.setdefault("edition_date", os.getenv("EDITION_DATE") or datetime.now(_TZ).date().isoformat())
    current.setdefault("section_code", "unclassified")
    current.setdefault("operation", "content_generation")
    return current


def _integer(value):
    try:
        number = int(value)
        return number if number >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _estimated_tokens(value):
    if value is None:
        return None
    return max(0, (len(str(value)) + 3) // 4)


def _database_insert(row):
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SECRET_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("Supabase telemetry credentials are not configured")
    response = requests.post(
        url + "/rest/v1/shard_ai_usage_events",
        headers={
            "apikey": key,
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        },
        json=row,
        timeout=8,
    )
    response.raise_for_status()
    try:
        payload = response.json()
        return payload[0].get("id") if payload else None
    except (ValueError, TypeError, IndexError, AttributeError):
        return None


def _database_patch(event_id, patch):
    if not event_id:
        return
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SECRET_KEY", "").strip()
    if not url or not key:
        return
    response = requests.patch(
        url + "/rest/v1/shard_ai_usage_events",
        params={"id": "eq." + str(event_id)},
        headers={
            "apikey": key,
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        json=patch,
        timeout=8,
    )
    response.raise_for_status()


def _redact_sensitive_error(value):
    """Remove API credentials from transport exceptions before logs/telemetry persist."""
    text = str(value or "")
    text = re.sub(r"([?&]key=)[^&\\s]+", r"\\1[REDACTED]", text, flags=re.IGNORECASE)
    text = re.sub(r"(x-goog-api-key\\s*[:=]\\s*)[^\\s,;]+", r"\\1[REDACTED]", text, flags=re.IGNORECASE)
    text = re.sub(r"\\bAIza[0-9A-Za-z_-]{20,}\\b", "[REDACTED]", text)
    return text


def record_usage(provider, model, *, usage=None, prompt=None, output=None,
                 status="response_received", duration_ms=None, error=None,
                 request_id=None, operation=None, section_detail=None,
                 metadata=None):
    """Persist one provider API attempt; exact usage is preferred over estimates."""
    context = get_usage_context()
    usage = usage if isinstance(usage, dict) else {}
    if provider == "gemini":
        input_tokens = _integer(usage.get("promptTokenCount", usage.get("prompt_tokens")))
        output_tokens = _integer(usage.get("candidatesTokenCount", usage.get("completion_tokens", usage.get("output_tokens"))))
        total_tokens = _integer(usage.get("totalTokenCount", usage.get("total_tokens")))
    else:
        input_tokens = _integer(usage.get("prompt_tokens", usage.get("input_tokens")))
        output_tokens = _integer(usage.get("completion_tokens", usage.get("output_tokens")))
        total_tokens = _integer(usage.get("total_tokens"))

    estimated = False
    if input_tokens is None and prompt is not None:
        input_tokens = _estimated_tokens(prompt)
        estimated = True
    if output_tokens is None and output is not None:
        output_tokens = _estimated_tokens(output)
        estimated = True
    if total_tokens is None and (input_tokens is not None or output_tokens is not None):
        total_tokens = (input_tokens or 0) + (output_tokens or 0)
        estimated = True

    row = {
        "edition_date": context["edition_date"],
        "section_code": context["section_code"],
        "section_detail": section_detail or context.get("section_detail"),
        "provider": str(provider),
        "model": str(model or "unknown"),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "tokens_estimated": estimated,
        "status": str(status),
        "operation": str(operation or context["operation"]),
        "request_id": str(request_id)[:200] if request_id else None,
        "duration_ms": _integer(duration_ms),
        "error_message": _redact_sensitive_error(error)[:1000] if error else None,
        "workflow_run_id": os.getenv("GITHUB_RUN_ID") or None,
        "input_characters": len(str(prompt)) if prompt is not None else None,
        "output_characters": len(str(output)) if output is not None else None,
        "metadata": metadata or {},
    }
    event_id = None
    try:
        event_id = _database_insert(row)
    except Exception as exc:
        # Keep a log-visible fallback; telemetry must never break content creation.
        LOGGER.warning("AI usage telemetry DB write failed (%s/%s): %s", provider, model, exc)
        try:
            with open("world_shards_ai_usage_fallback.jsonl", "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError as file_error:
            LOGGER.warning("AI usage fallback file write failed: %s", file_error)
    _LAST_EVENT_ID.set(event_id)
    LOGGER.info(
        "AI_USAGE provider=%s model=%s section=%s input_tokens=%s output_tokens=%s total_tokens=%s estimated=%s status=%s",
        provider, model, row["section_code"], input_tokens, output_tokens,
        total_tokens, estimated, status,
    )
    return event_id


def mark_last_usage_outcome(outcome, error=None):
    event_id = _LAST_EVENT_ID.get()
    if not event_id:
        return
    try:
        _database_patch(event_id, {
            "content_outcome": str(outcome),
            "content_error": str(error)[:1000] if error else None,
        })
    except Exception as exc:
        LOGGER.warning("AI usage outcome update failed: %s", exc)


def reset_last_usage_event():
    _LAST_EVENT_ID.set(None)
