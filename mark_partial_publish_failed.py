"""Make a failed manual partial-publish attempt retryable from the frontend."""
import os
import requests


def main():
    base = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SECRET_KEY", "")
    date = os.getenv("EDITION_DATE", "")
    if not base or not key or not date:
        raise RuntimeError("Hiányzó Supabase- vagy kiadásdátum-konfiguráció.")
    response = requests.patch(
        base + "/rest/v1/shard_partial_publish_requests",
        params={"edition_date": "eq." + date, "status": "in.(requested,processing)"},
        headers={
            "apikey": key,
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        json={"status": "failed", "error_message": "A kézi részleges publikálási workflow hibával leállt."},
        timeout=20,
    )
    if not response.ok:
        raise RuntimeError(f"A sikertelen kézi publikálási kísérlet állapotfrissítése nem sikerült: HTTP {response.status_code}")
    print("A hibás kézi kísérlet újrapróbálható állapotba került, ha a kiadás továbbra is draft.")


if __name__ == "__main__":
    main()
