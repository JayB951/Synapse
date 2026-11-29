"""Cross-section, 365-day publication deduplication for WORLD SHARDS."""
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import urlsplit, urlunsplit

HISTORY_DAYS = 365
HISTORY_PAGE_SIZE = 1000
HISTORY_LIMIT = 10000
TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"}


def canonical_url(value):
    value = str(value or "").strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
        if not parts.scheme or not parts.netloc:
            return value.rstrip("/")
        host = parts.netloc.lower()
        path = re.sub(r"/+", "/", parts.path or "/").rstrip("/")
        query = "&".join(
            part for part in parts.query.split("&")
            if part and part.split("=", 1)[0].lower() not in TRACKING_PARAMS
        )
        return urlunsplit((parts.scheme.lower(), host, path, query, ""))
    except Exception:
        return value.rstrip("/")


def _metadata(item):
    value = item.get("metadata") or {}
    return value if isinstance(value, dict) else {}


def _identifiers(item):
    metadata = _metadata(item)
    nested = metadata.get("synapse_metadata") or {}
    if not isinstance(nested, dict):
        nested = {}
    values = set()
    for source in (metadata, nested):
        for key in ("doi", "DOI", "track_id"):
            value = source.get(key)
            if value is not None and str(value).strip():
                values.add((key.lower(), str(value).strip().lower()))
        for key in ("artwork_id", "article_id", "story_id", "external_id", "publication_id"):
            value = source.get(key)
            if value is not None and str(value).strip():
                provider = str(metadata.get("source_provider") or item.get("source_name") or "").lower()
                values.add((key.lower(), f"{provider}:{str(value).strip().lower()}"))
    doi = item.get("doi") or metadata.get("doi") or nested.get("doi")
    if doi:
        values.add(("doi", re.sub(r"^https?://(dx\.)?doi\.org/", "", str(doi), flags=re.I).lower()))
    provider = str(metadata.get("source_provider") or item.get("source_name") or "").lower()
    comic = metadata.get("comic_number")
    if comic is not None:
        values.add(("comic_identity", f"{provider}:{comic}"))
    return values


def _title_key(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").casefold()))


def is_duplicate(candidate, history):
    candidate_url = canonical_url(candidate.get("source_url"))
    candidate_ids = _identifiers(candidate)
    candidate_title = _title_key(candidate.get("title"))
    for previous in history:
        if candidate.get("id") and str(candidate.get("id")) == str(previous.get("id")):
            continue
        previous_url = canonical_url(previous.get("source_url"))
        if candidate_url and previous_url and candidate_url == previous_url:
            return True
        previous_ids = _identifiers(previous)
        if candidate_ids and candidate_ids.intersection(previous_ids):
            return True
        previous_title = _title_key(previous.get("title"))
        if candidate_title and previous_title:
            if candidate_title == previous_title:
                return True
            if len(candidate_title) >= 24 and len(previous_title) >= 24:
                if SequenceMatcher(None, candidate_title, previous_title).ratio() >= 0.97:
                    return True
    return False


def load_recently_published(supabase, now=None):
    """Page through all selected/published records from the previous 365 days."""
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=HISTORY_DAYS)).isoformat()
    history = []
    offset = 0
    while offset < HISTORY_LIMIT:
        response = (
            supabase.table("shard_content_items")
            .select("id,section_code,title,summary,source_name,source_url,collected_at,status,metadata")
            .in_("status", ["selected", "published"])
            .gte("collected_at", cutoff)
            .order("collected_at", desc=True)
            .range(offset, offset + HISTORY_PAGE_SIZE - 1)
            .execute()
        )
        page = response.data or []
        history.extend(page)
        if len(page) < HISTORY_PAGE_SIZE:
            break
        offset += HISTORY_PAGE_SIZE
    return history

def filter_recent_duplicates(candidates, history):
    """Return fresh candidates and the records excluded as cross-edition repeats."""
    fresh, duplicates = [], []
    seen = list(history or [])
    for item in candidates:
        if is_duplicate(item, seen):
            duplicates.append(item)
        else:
            fresh.append(item)
            seen.append(item)
    return fresh, duplicates
