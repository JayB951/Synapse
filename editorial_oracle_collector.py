"""Collect the daily Taurus horoscope from Sigastra for the Editorial Oracle.

The API response is retained as source material; the processor rewrites its meaning
in Hungarian using the requested INTJ editorial voice.
"""
import json
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from edition_schedule import edition_manifest
from resilient_storage import create_resilient_client

LOG = logging.getLogger("editorial-oracle")
TZ = ZoneInfo("Europe/Budapest")
API_URL = "https://sigastra.com/api/v1/daily"
TIMEOUT = 25
DEFAULT_REFERER = "https://jayb951.github.io/Synapse/"


def get_client():
    return create_resilient_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_SECRET_KEY"),
    )


def fetch_taurus_horoscope(http_get=requests.get):
    referer = (os.getenv("SIGASTRA_REFERER") or DEFAULT_REFERER).strip()
    response = http_get(
        API_URL,
        params={"lang": "en", "sign": "taurus", "full": "1"},
        headers={"Referer": referer, "Accept": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, (dict, list)) or not payload:
        raise RuntimeError("A Sigastra API üres vagy nem értelmezhető napi választ adott.")
    return payload


def make_record(manifest, payload):
    date_label = manifest["edition_date"]
    source_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return {
        "section_code": "editorial_oracle",
        "title": "Bika – napi horoszkóp",
        "summary": "A Bika napi előrejelzése hét életterületre bontva, INTJ-szerkesztői hangon.",
        "body": source_text,
        "source_name": "Sigastra",
        "source_url": ((payload.get("attribution") or {}).get("localizedHref") if isinstance(payload, dict) else None) or "https://sigastra.com/partners/api",
        "source_language": "en",
        "status": "candidate",
        "relevance_score": 100,
        "metadata": {
            "edition_date": date_label,
            "zodiac_sign": "taurus",
            "source_provider": "sigastra",
            "internal_source_endpoint": API_URL,
            "canonical_tag": ((payload.get("attribution") or {}).get("canonicalTag") if isinstance(payload, dict) else None),
            "canonical_required": ((payload.get("attribution") or {}).get("canonicalRequired") if isinstance(payload, dict) else None),
            "source_language": "en",
            "editorial_voice": "INTJ",
            "preedited_record": False,
        },
    }


def save_record(client, record):
    existing = (
        client.table("shard_content_items").select("id")
        .eq("section_code", "editorial_oracle")
        .contains("metadata", {"edition_date": record["metadata"]["edition_date"]})
        .limit(1).execute()
    )
    if existing.data:
        LOG.info("A mai Szerkesztői jósda már létezik; változatlanul megőrzöm.")
        return
    client.table("shard_content_items").insert(record).execute()
    LOG.info("A napi Szerkesztői jósda forrásrekordja elmentve.")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
    manifest = edition_manifest(edition_date)
    payload = fetch_taurus_horoscope()
    save_record(get_client(), make_record(manifest, payload))


if __name__ == "__main__":
    main()
