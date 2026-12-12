"""Manual RESTasaurus topic collector for World Explorer – Dinosaurs.

This module only retrieves and normalizes source records. It never calls an AI
provider and never generates articles. Persist returned topics separately.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit
import requests

BASE_URL = "https://restasaurus.onrender.com/api/v1"
SECTION_CODE = "world_explorer_dinosaurs"
MAX_BATCH_SIZE = 10
DEFAULT_TIMEOUT = (10, 75)
HEADERS = {"User-Agent": "WORLD-SHARDS-Topic-Studio/2.0 (+https://github.com/JayB951/Synapse)"}


def _text(value):
    return str(value).strip() if value is not None else ""


def _commons_direct_image_url(source_url):
    """Convert a documented Wikimedia File page URL into its direct file redirect."""
    value = _text(source_url)
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.netloc.lower() not in ("commons.wikimedia.org", "www.wikimedia.org"):
            return None
        prefix = "/wiki/File:"
        if not parsed.path.startswith(prefix):
            return None
        filename = unquote(parsed.path[len("/wiki/"):]).strip()
        if not filename or "/" in filename:
            return None
        return "https://commons.wikimedia.org/wiki/Special:FilePath/" + quote(filename, safe=":")
    except (TypeError, ValueError):
        return None


def _image_attribution(image):
    image = image if isinstance(image, dict) else {}
    return {
        "title": _text(image.get("title")),
        "description": _text(image.get("description")),
        "author": _text(image.get("author")),
        "author_url": _text(image.get("authorURL")),
        "source_url": _text(image.get("imageURL")),
        "display_url": _commons_direct_image_url(image.get("imageURL")),
        "license": _text(image.get("license")),
        "license_url": _text(image.get("licenseURL")),
        "date_created": image.get("dateCreated"),
        "date_accessed": image.get("dateAccessed"),
    }


def _source_attribution(source):
    source = source if isinstance(source, dict) else {}
    return {
        "page_title": _text(source.get("pageTitle")),
        "author": _text(source.get("author")),
        "publisher": _text(source.get("publisher")),
        "source": _text(source.get("source")),
        "url": _text(source.get("wikipediaURL")),
        "license": _text(source.get("license")),
        "license_url": _text(source.get("licenseURL")),
        "permalink": _text(source.get("permalink")),
        "revision_history_url": _text(source.get("revisionHistoryURL")),
        "last_revision": source.get("lastRevision"),
        "citation": _text(source.get("citation")),
        "date_accessed": source.get("dateAccessed"),
    }


def normalize_dinosaur(record, collected_at=None):
    if not isinstance(record, dict):
        raise ValueError("A RESTasaurus rekord nem JSON objektum.")
    name = _text(record.get("name"))
    source_id = record.get("id")
    if not name or source_id is None:
        raise ValueError("A RESTasaurus rekordból hiányzik az azonosító vagy a név.")

    image = _image_attribution(record.get("image"))
    source = _source_attribution(record.get("source"))
    image_reusable = bool(
        image["source_url"].startswith("https://")
        and image["author"]
        and image["license"]
        and image["license_url"].startswith("https://")
    )
    raw = dict(record)
    return {
        "section_code": SECTION_CODE,
        "title": name,
        "summary": _text(record.get("description"))[:1200],
        "source_name": "RESTasaurus / Wikipedia",
        "source_url": source["url"],
        "source_id": str(source_id),
        "deduplication_key": f"restasaurus:dinosaur:{source_id}",
        "status": "candidate",
        "collected_at": collected_at or datetime.now(timezone.utc).isoformat(),
        "source_payload": raw,
        "attribution": {
            "text_source": source,
            "image": image,
            "image_reusable": image_reusable,
            "text_license_notice": "Wikipedia-derived text; follow the record's licence, normally CC BY-SA 4.0.",
        },
        "topic_metadata": {
            "temporal_range": _text(record.get("temporalRange")),
            "diet": _text(record.get("diet")),
            "locomotion_type": _text(record.get("locomotionType")),
            "classification": record.get("classificationInfo") or {},
        },
    }


def collect_dinosaur_topics(count=5, *, session=None, timeout=DEFAULT_TIMEOUT):
    """Fetch 1–10 random dinosaurs and return one topic per dinosaur."""
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_BATCH_SIZE:
        raise ValueError("A dinoszauruszok száma 1 és 10 közötti egész szám lehet.")
    client = session or requests
    url = f"{BASE_URL}/dinosaurs/random/{count}"
    response = client.get(url, headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    records = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("A RESTasaurus válaszból hiányzik a data lista.")
    topics, seen = [], set()
    for record in records:
        topic = normalize_dinosaur(record)
        if topic["deduplication_key"] in seen:
            continue
        seen.add(topic["deduplication_key"])
        topics.append(topic)
    return topics
