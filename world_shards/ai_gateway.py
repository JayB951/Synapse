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
    for attempt in range(1, 4):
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
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt >= 3:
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
        lowered = detail.lower()
        if response.status_code == 429 and any(
            marker in lowered for marker in (
                "daily free allocation", "daily quota", "daily limit",
                "neurons", "quota exceeded",
            )
        ):
            if quota_marker is not None:
                quota_marker(detail)
            LOGGER.error(
                "Cloudflare napi Workers AI keret kimerült; a mai futásban "
                "nem próbáljuk újra ezt a szolgáltatót."
            )
        raise RuntimeError(
            f"Cloudflare Workers AI fallback HTTP {response.status_code}: {detail}"
        )

    payload = response.json()
    if payload.get("success") is False:
        raise RuntimeError(
            "Cloudflare Workers AI fallback hiba: "
            + json.dumps(payload.get("errors") or payload, ensure_ascii=False)[:1200]
        )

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
        raise RuntimeError(
            "A Cloudflare Workers AI fallback nem tartalmazott kinyerhető szöveget: "
            + json.dumps(response_shape, ensure_ascii=False)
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
    try:
        response = requests.post(
            model_url,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except requests.RequestException as error:
        raise RuntimeError(f"Gemini hálózati hiba ({model_name}): {error}") from error

    if response.status_code >= 400:
        detail = (response.text or "")[:1500]
        if response.status_code == 429 and any(
            marker in detail.lower()
            for marker in ("free_tier_requests", "quota exceeded", "per day limit", "daily limit")
        ):
            if quota_marker is not None:
                quota_marker(detail)
        raise RuntimeError(
            f"Gemini API hiba ({response.status_code}, {model_name}): {detail}"
        )

    try:
        result = response.json()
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
    except (ValueError, KeyError, TypeError) as error:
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
