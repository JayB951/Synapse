"""GroqCloud text-generation fallback for WORLD SHARDS.

Uses Groq's OpenAI-compatible Chat Completions API. The daily quota marker is
shared by sequential GitHub Actions steps through the workspace.
"""
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

LOGGER = logging.getLogger("world-shards-groq")
API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-120b"
QUOTA_MARKER = Path(".world-shards-groq-quota-exhausted")
TZ = ZoneInfo("Europe/Budapest")


def configured():
    return bool(os.getenv("GROQ_API_KEY", "").strip())


def quota_exhausted():
    try:
        data = json.loads(QUOTA_MARKER.read_text(encoding="utf-8"))
        return data.get("date") == datetime.now(TZ).date().isoformat()
    except (OSError, ValueError, TypeError):
        return False


def mark_quota_exhausted(detail=""):
    payload = {
        "date": datetime.now(TZ).date().isoformat(),
        "detail": str(detail)[:500],
    }
    try:
        QUOTA_MARKER.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        LOGGER.warning("Groq kvótajelző nem menthető: %s", error)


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
    # Groq requires the provider namespace for GPT-OSS model IDs.
    if model_name == "gpt-oss-120b":
        model_name = "openai/gpt-oss-120b"
    body = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": str(prompt)},
        ],
        "temperature": temperature,
        "max_completion_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}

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
        raise RuntimeError(f"Groq hálózati hiba: {error}") from error

    if response.status_code == 429:
        detail = (response.text or "")[:1200]
        lowered = detail.lower()
        if any(marker in lowered for marker in (
            "tokens per day", "requests per day", "rate limit reached",
            "daily limit", "tokens_per_day", "requests_per_day",
        )):
            mark_quota_exhausted(detail)
        raise RuntimeError(f"Groq HTTP 429: {detail}")
    if response.status_code >= 400:
        raise RuntimeError(f"Groq HTTP {response.status_code}: {(response.text or '')[:1200]}")

    data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Groq nem adott vissza választ.")
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, list):
        content = "\\n".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    content = str(content or "").strip()
    if not content:
        raise RuntimeError("Groq üres választ adott.")

    usage = data.get("usage") or {}
    LOGGER.info(
        "AI_USAGE provider=groq model=%s prompt_tokens=%s output_tokens=%s total_tokens=%s",
        model_name,
        usage.get("prompt_tokens", 0),
        usage.get("completion_tokens", 0),
        usage.get("total_tokens", 0),
    )
    return content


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
