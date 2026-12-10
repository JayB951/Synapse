"""Cross-section, 365-day publication deduplication for WORLD SHARDS.

Only content whose own status is published AND which is linked to an edition
whose status is published is eligible for the historical exclusion list.
Candidate/selected rows and orphaned content records are never treated as
publication history.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import urlsplit, urlunsplit

HISTORY_DAYS = 365
HISTORY_PAGE_SIZE = 500
HISTORY_LIMIT = 10000
IDENTIFIER_BATCH_SIZE = 200
MIN_TITLE_MATCH_LENGTH = 24
TRACKING_PARAMS = {
    "fbclid", "gclid", "mc_cid", "mc_eid",
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
}
LOGGER = logging.getLogger("world-shards-content-deduplication")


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
    provider = str(
        metadata.get("source_provider") or item.get("source_name") or ""
    ).strip().casefold()

    for source in (metadata, nested):
        for key in ("doi", "DOI", "track_id"):
            value = source.get(key)
            if value is not None and str(value).strip():
                normalized = str(value).strip().lower()
                if key.lower() == "doi":
                    normalized = re.sub(
                        r"^https?://(dx\\.)?doi\\.org/", "", normalized, flags=re.I
                    )
                values.add((key.lower(), normalized))

        for key in (
            "artwork_id", "article_id", "story_id", "external_id",
            "publication_id", "wikipedia_page_id", "joke_id", "comic_number",
        ):
            value = source.get(key)
            if value is not None and str(value).strip():
                values.add((key.lower(), f"{provider}:{str(value).strip().lower()}"))

    return values


def _title_key(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").casefold()))


def _is_recurring_curated_language_item(item):
    metadata = _metadata(item)
    return (
        str(item.get("section_code") or "") == "language_of_the_day"
        and metadata.get("preedited_record") is True
        and bool(metadata.get("language_of_day"))
        and metadata.get("language_variant_index") is not None
    )


def _is_cisa_question(item):
    # CISA questions are original daily items. Their source_url points to the
    # shared ISACA exam-outline reference, not to the individual question.
    return str(item.get("section_code") or "") == "cisa_daily_challenge"


def is_duplicate(candidate, history):
    candidate_url = canonical_url(candidate.get("source_url"))
    candidate_ids = _identifiers(candidate)
    candidate_title = _title_key(candidate.get("title"))
    candidate_section = str(candidate.get("section_code") or "")
    candidate_is_recurring_lesson = _is_recurring_curated_language_item(candidate)
    candidate_is_cisa = _is_cisa_question(candidate)
    candidate_fingerprint = str(_metadata(candidate).get("question_fingerprint") or "").strip()

    for previous in history:
        if candidate.get("id") and str(candidate.get("id")) == str(previous.get("id")):
            continue

        # Language of the Day is a date-scoped, pre-edited recurring lesson.
        # Its source_url is a shared image/license attribution page, not a
        # unique article URL; a 365-day URL/title rule would exhaust its finite
        # curated rotation after the first few appearances. Same-day selection
        # remains idempotent through edition_date and the collector's save guard.
        if candidate_is_recurring_lesson or _is_recurring_curated_language_item(previous):
            continue

        previous_is_cisa = _is_cisa_question(previous)
        if candidate_is_cisa or previous_is_cisa:
            previous_fingerprint = str(_metadata(previous).get("question_fingerprint") or "").strip()
            if (
                candidate_is_cisa and previous_is_cisa
                and candidate_fingerprint and previous_fingerprint
                and candidate_fingerprint == previous_fingerprint
            ):
                return True
            # A shared syllabus/reference URL is not the identity of a CISA
            # question. Distinct question fingerprints remain eligible.
            continue

        previous_url = canonical_url(previous.get("source_url"))
        if candidate_url and previous_url and candidate_url == previous_url:
            return True

        previous_ids = _identifiers(previous)
        if candidate_ids and candidate_ids.intersection(previous_ids):
            return True

        # Titles are a weak identity signal. A short/generic title such as
        # "Justice" must never act as a global cross-section identity.
        previous_section = str(previous.get("section_code") or "")
        if candidate_section and candidate_section == previous_section:
            previous_title = _title_key(previous.get("title"))
            if (
                len(candidate_title) >= MIN_TITLE_MATCH_LENGTH
                and len(previous_title) >= MIN_TITLE_MATCH_LENGTH
            ):
                if candidate_title == previous_title:
                    return True
                if (
                    len(candidate_title) >= 40
                    and len(previous_title) >= 40
                    and SequenceMatcher(None, candidate_title, previous_title).ratio() >= 0.97
                ):
                    return True
    return False


def _read_pages(query_factory, page_size=HISTORY_PAGE_SIZE, max_rows=HISTORY_LIMIT):
    rows = []
    offset = 0
    while offset < max_rows:
        response = query_factory().range(
            offset, min(offset + page_size - 1, max_rows - 1)
        ).execute()
        page = response.data or []
        rows.extend(page)
        if len(page) < page_size:
            break
        offset += page_size
    return rows


def _chunks(values, size=IDENTIFIER_BATCH_SIZE):
    values = list(values)
    for start in range(0, len(values), size):
        yield values[start:start + size]


def load_recently_published(supabase, now=None):
    """Load actually published content from published editions in the previous 365 days.

    Both publication signals are required: the edition must be published and
    the content row must have been marked published by the publication step.
    A candidate row linked to an abandoned/reused edition item is not proof
    that readers received it. If remote history cannot be verified, fail open.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=HISTORY_DAYS)).date().isoformat()
    remote = getattr(supabase, "remote", supabase)
    if remote is None:
        LOGGER.warning(
            "A globális duplikációs előzmény nem ellenőrizhető (nincs távoli adatbázis); "
            "a téves kizárás elkerülésére az előzménylista üres."
        )
        return []

    try:
        editions = _read_pages(
            lambda: (
                remote.table("shard_editions")
                .select("id,edition_date,status")
                .eq("status", "published")
                .gte("edition_date", cutoff)
                .order("edition_date", desc=True)
            )
        )
        edition_ids = [
            str(row["id"]) for row in editions
            if row.get("id") is not None and row.get("status") == "published"
        ]
        if not edition_ids:
            return []

        edition_item_rows = []
        for batch in _chunks(edition_ids):
            response = (
                remote.table("shard_edition_items")
                .select("edition_id,content_item_id")
                .in_("edition_id", batch)
                .execute()
            )
            edition_item_rows.extend(response.data or [])

        content_ids = list(dict.fromkeys(
            str(row["content_item_id"])
            for row in edition_item_rows
            if row.get("content_item_id") is not None
        ))
        if not content_ids:
            return []

        published_content = []
        for batch in _chunks(content_ids):
            response = (
                remote.table("shard_content_items")
                .select(
                    "id,section_code,title,summary,source_name,source_url,"
                    "collected_at,status,metadata"
                )
                .in_("id", batch)
                .execute()
            )
            published_content.extend(response.data or [])

        # Require both signals. A relation left behind by a draft/recovery path
        # must not suppress a candidate that was never actually published.
        by_id = {
            str(row.get("id")): row
            for row in published_content
            if row.get("id") is not None and row.get("status") == "published"
        }
        return [by_id[item_id] for item_id in content_ids if item_id in by_id]

    except Exception as error:
        LOGGER.warning(
            "A 365 napos publikációs előzmény nem ellenőrizhető; "
            "a téves tartalomkizárás elkerülése érdekében nem alkalmazok "
            "bizonytalan előzménylistát: %s",
            error,
        )
        return []


def filter_recent_duplicates(candidates, history):
    """Return fresh candidates and true repeats, also deduplicating within the batch."""
    fresh, duplicates = [], []
    seen = list(history or [])
    for item in candidates:
        if is_duplicate(item, seen):
            duplicates.append(item)
        else:
            fresh.append(item)
            seen.append(item)
    return fresh, duplicates
