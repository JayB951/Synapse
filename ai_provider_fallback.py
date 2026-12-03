"""Shared Cloudflare Workers AI JSON fallback used between Gemini and Groq."""
import json
import logging
import os
import re
import requests
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

LOGGER = logging.getLogger("world-shards-ai-failover")
DEFAULT_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
QUOTA_MARKER = Path(".world-shards-cloudflare-quota-exhausted")
TZ = ZoneInfo("Europe/Budapest")


def configured():
    return bool(os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip() and os.getenv("CLOUDFLARE_API_TOKEN", "").strip())


def generate_json(prompt, system_prompt=None, max_tokens=4096, temperature=0.2, timeout=120):
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not token:
        raise RuntimeError("Cloudflare Workers AI nincs konfigurálva.")
    model = os.getenv("CLOUDFLARE_TEXT_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
    payload = {
        "messages": [
            {"role": "system", "content": (system_prompt or "You are a precise Hungarian-language editorial assistant.") + "\n\nReturn exactly one valid JSON object, without Markdown fences or commentary."},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
        "response_format": {"type": "json_object"},
    }
    response = requests.post(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, json=payload, timeout=timeout)
    if response.status_code >= 400:
        detail = (response.text or "")[:1200]
        lowered = detail.lower()
        if response.status_code == 429 and any(
            marker in lowered for marker in (
                "daily free allocation", "daily quota", "daily limit",
                "neurons", "quota exceeded",
            )
        ):
            try:
                QUOTA_MARKER.write_text(json.dumps({
                    "date": datetime.now(TZ).date().isoformat(),
                    "detail": detail[:500],
                }, ensure_ascii=False), encoding="utf-8")
            except OSError as error:
                LOGGER.warning("Cloudflare kvótajelző nem menthető: %s", error)
        raise RuntimeError(f"Cloudflare Workers AI HTTP {response.status_code}: {detail}")
    data = response.json()
    if data.get("success") is False:
        raise RuntimeError("Cloudflare Workers AI hiba: " + json.dumps(data.get("errors") or data, ensure_ascii=False)[:1200])
    result = data.get("result") or {}
    choices = result.get("choices") or data.get("choices") or []
    raw = result.get("response") or result.get("text") or result.get("output") or data.get("response") or ""
    if not raw and choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or {}
        delta = choices[0].get("delta") or {}
        raw = message.get("content") or message.get("reasoning_content") or delta.get("content") or choices[0].get("text") or ""
    if isinstance(raw, list):
        raw = "\n".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in raw)
    raw = re.sub(r"^\s*\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60\s*$", "", str(raw).strip(), flags=re.IGNORECASE)
    if not raw:
        raise RuntimeError(f"Cloudflare Workers AI üres választ adott ({model}).")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Cloudflare Workers AI válasza nem érvényes JSON: {raw[:500]}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("Cloudflare Workers AI válaszának JSON-objektumnak kell lennie.")
    LOGGER.warning("Cloudflare Workers AI fallback sikeres: %s", model)
    return parsed
