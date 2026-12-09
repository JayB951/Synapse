"""Date-scoped circuit breaker for exhausted Gemini quota.

The marker is persisted with the daily workflow artifact so separate hourly
workflow runs do not keep spending a quota already exhausted on the same day.
A marker from an earlier Budapest calendar day must never disable Gemini today.
"""
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Europe/Budapest")


def flag_path():
    return Path(os.getenv("WORLD_SHARDS_GEMINI_QUOTA_FLAG", ".world-shards-gemini-quota-exhausted"))


def quota_exhausted():
    path = flag_path()
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        # Legacy plain-text markers have no trustworthy date; do not let them
        # disable Gemini indefinitely across future daily editions.
        return False
    if not isinstance(payload, dict):
        return False
    today = datetime.now(TIMEZONE).date().isoformat()
    return payload.get("date") == today and payload.get("exhausted") is True


def mark_quota_exhausted(reason="Gemini daily quota exhausted"):
    path = flag_path()
    payload = {
        "date": datetime.now(TIMEZONE).date().isoformat(),
        "exhausted": True,
        "reason": str(reason)[:1000],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
