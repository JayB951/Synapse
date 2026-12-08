"""Shared provider-error classification for WORLD SHARDS.

Keep quota exhaustion distinct from transient rate limits and service failures.
"""
import json

CLOUDFLARE_DAILY_QUOTA_CODES = frozenset({4006})
CLOUDFLARE_DAILY_QUOTA_MARKERS = (
    "daily free allocation", "daily allocation", "daily quota",
    "daily limit", "neurons", "quota exceeded", "per day limit",
)

def is_cloudflare_daily_quota_exhausted(payload=None, detail=None):
    """Recognize daily Workers AI exhaustion, including HTTP 200 / error 4006.

    Cloudflare can return HTTP 200 with success=false and error code 4006.
    A generic HTTP 429 or transient rate-limit message is not sufficient.
    """
    values = []
    if payload is not None:
        values.append(payload)
        try:
            values.append(json.dumps(payload, ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            values.append(str(payload))
    if detail is not None:
        values.append(detail)

    for value in values:
        if isinstance(value, dict):
            errors = value.get("errors") or []
            if isinstance(errors, dict):
                errors = [errors]
            if isinstance(errors, list):
                for error in errors:
                    if not isinstance(error, dict):
                        continue
                    try:
                        if int(error.get("code")) in CLOUDFLARE_DAILY_QUOTA_CODES:
                            return True
                    except (TypeError, ValueError):
                        pass
        text = str(value or "").casefold()
        if any(marker in text for marker in CLOUDFLARE_DAILY_QUOTA_MARKERS):
            return True
    return False

