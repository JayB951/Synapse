"""Persist provider daily-quota exhaustion flags for the manual partial-publish gate."""
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Budapest")
TODAY = datetime.now(TZ).date().isoformat()


def read_json_marker(path, date_key="date"):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data.get(date_key) == TODAY, str(data.get("detail") or "")[:500]
    except (OSError, ValueError, TypeError):
        return False, ""


def main():
    groq_ok, groq_detail = read_json_marker(".world-shards-groq-quota-exhausted")
    gemini_path = Path(".world-shards-gemini-quota-exhausted")
    gemini_ok = gemini_path.is_file()
    gemini_detail = gemini_path.read_text(encoding="utf-8")[:500] if gemini_ok else ""
    cloudflare_ok, cloudflare_detail = read_json_marker(".world-shards-cloudflare-quota-exhausted")

    base = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SECRET_KEY", "")
    if not base or not key:
        raise RuntimeError("A napi AI-kvótaállapot nem menthető: hiányzik a Supabase-konfiguráció.")

    payload = {
        "edition_date": TODAY,
        "groq_exhausted": groq_ok,
        "gemini_exhausted": gemini_ok,
        "cloudflare_exhausted": cloudflare_ok,
        "details": {
            "groq": groq_detail,
            "gemini": gemini_detail,
            "cloudflare": cloudflare_detail,
            "recorded_at": datetime.now(TZ).isoformat(),
        },
        "updated_at": datetime.now(TZ).isoformat(),
    }
    response = requests.post(
        base + "/rest/v1/shard_ai_quota_status?on_conflict=edition_date",
        headers={
            "apikey": key,
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        json=payload,
        timeout=25,
    )
    if not response.ok:
        raise RuntimeError(
            f"Az AI-kvótaállapot mentése sikertelen (HTTP {response.status_code}): "
            + (response.text or "")[:1000]
        )
    all_exhausted = groq_ok and gemini_ok and cloudflare_ok
    print(
        f"AI_KVOTA_STATUS date={TODAY} groq={groq_ok} "
        f"gemini={gemini_ok} cloudflare={cloudflare_ok} all_exhausted={all_exhausted}"
    )


if __name__ == "__main__":
    main()
