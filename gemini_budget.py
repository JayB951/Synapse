"""Budapest-date Gemini circuit breaker with accurate quota classification.

Any HTTP 429 blocks further Gemini calls for the current edition date so the
same prompt is not retried against the secondary Gemini model or later rovat.
Only provider messages that explicitly indicate a daily quota set exhausted=True.
"""
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Europe/Budapest")
DAILY_QUOTA_MARKERS = (
    "free_tier_requests", "per day limit", "daily limit",
    "daily quota", "requests per day", "per day",
)


def flag_path():
    return Path(os.getenv("WORLD_SHARDS_GEMINI_QUOTA_FLAG", ".world-shards-gemini-quota-exhausted"))


def _today_marker():
    path = flag_path()
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        # Legacy undated markers cannot safely block a new daily edition.
        return {}
    if not isinstance(payload, dict):
        return {}
    today = datetime.now(TIMEZONE).date().isoformat()
    return payload if payload.get("date") == today else {}


def gemini_unavailable():
    """True when Gemini has been blocked for any 429 during today's edition."""
    marker = _today_marker()
    return marker.get("blocked") is True or marker.get("exhausted") is True


def quota_exhausted():
    """True only for a provider-confirmed daily quota exhaustion."""
    return _today_marker().get("exhausted") is True


def _write_marker(reason, *, daily_quota):
    payload = {
        "date": datetime.now(TIMEZONE).date().isoformat(),
        "blocked": True,
        "exhausted": bool(daily_quota),
        "category": "daily_quota" if daily_quota else "rate_limited",
        "reason": str(reason)[:1000],
    }
    flag_path().write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def mark_quota_exhausted(reason="Gemini daily quota exhausted"):
    _write_marker(reason, daily_quota=True)


def mark_rate_limited(reason="Gemini HTTP 429"):
    _write_marker(reason, daily_quota=False)


def mark_http_429(reason="Gemini HTTP 429"):
    """Block Gemini after any 429, but only label daily quota when evidenced."""
    lowered = str(reason or "").casefold()
    per_minute_limit = "per minute" in lowered or "per-minute" in lowered
    daily_quota = not per_minute_limit and any(marker in lowered for marker in DAILY_QUOTA_MARKERS)
    _write_marker(reason, daily_quota=daily_quota)
    return daily_quota
