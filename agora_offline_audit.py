"""Post-publication, AI-free AGORA audit against the exact records stored in Supabase."""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from agora_offline_qa import evaluate_export_records

BUDAPEST = ZoneInfo("Europe/Budapest")


def resolve_edition_date(explicit_date=None, run_started_at=None):
    if explicit_date:
        return explicit_date
    if run_started_at:
        parsed = datetime.fromisoformat(run_started_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(BUDAPEST).date().isoformat()
    return datetime.now(BUDAPEST).date().isoformat()


def fetch_agora_records(edition_date):
    base_url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    secret_key = os.getenv("SUPABASE_SECRET_KEY") or ""
    if not base_url or not secret_key:
        raise RuntimeError("SUPABASE_URL vagy SUPABASE_SECRET_KEY nincs konfigurálva.")

    response = requests.get(
        base_url + "/rest/v1/shard_content_items",
        params={
            "select": "id,title,body,status,source_url,metadata",
            "section_code": "eq.research_frontier",
            "metadata->>edition_date": "eq." + edition_date,
            "metadata->>content_type": "in.(agora_hungary,agora_world)",
            "order": "collected_at.asc",
        },
        headers={
            "apikey": secret_key,
            "Authorization": "Bearer " + secret_key,
            "Accept": "application/json",
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError("A Supabase nem rekordlistát adott vissza.")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition-date", default=os.getenv("EDITION_DATE"))
    parser.add_argument("--run-started-at", default=os.getenv("EDITION_RUN_STARTED_AT"))
    parser.add_argument("--output", default="agora_offline_qa_report.json")
    args = parser.parse_args()

    edition_date = resolve_edition_date(args.edition_date, args.run_started_at)
    try:
        records = fetch_agora_records(edition_date)
    except Exception as error:
        report = {
            "qa_engine": "AGORA_OFFLINE_EXPORT_QA_M1",
            "status": "unknown",
            "approved": None,
            "edition_date": edition_date,
            "ai_calls": 0,
            "content_modified": False,
            "error": str(error)[:700],
        }
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"AGORA_OFFLINE_QA status=unknown edition_date={edition_date} error={type(error).__name__}")
        return 2

    report = evaluate_export_records(
        records,
        edition_date=edition_date,
        require_published=True,
    )
    report["edition_date"] = edition_date
    report["records_found"] = len(records)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        "AGORA_OFFLINE_QA "
        f"status={report['status']} edition_date={edition_date} "
        f"records={len(records)} checks={report['summary']['check_count']} "
        f"failed={report['summary']['error_count']} ai_calls=0 content_modified=false"
    )
    if report["errors"]:
        for error in report["errors"]:
            print("AGORA_OFFLINE_QA_ERROR " + str(error))
    return 0 if report["approved"] else 1


if __name__ == "__main__":
    sys.exit(main())
