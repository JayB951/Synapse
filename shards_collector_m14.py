
"""
WORLD SHARDS - M1.4 Content Collector
Version: 0.3.0

Sections:
- unsolved
- closing

Sources:
- English Wikipedia / MediaWiki Action API
- xkcd JSON API
- JokeAPI

JokeAPI content filtering: DISABLED
All records are stored as candidates.
"""

import os
import re
import html
import logging
import time
from datetime import date
from urllib.parse import quote, urlparse

import requests
from resilient_storage import create_resilient_client
from edition_schedule import edition_manifest
VERSION = "0.3.0"

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
XKCD_API = "https://xkcd.com/info.0.json"
JOKE_API = "https://v2.jokeapi.dev/joke/Any"

REQUEST_TIMEOUT = 30

UNSOLVED_LIMIT = 5
XKCD_LIMIT = 1
JOKE_LIMIT = 5

HEADERS = {
    "User-Agent": (
        "WorldShardsCollector/0.3.0 "
        "(content research project; contact via GitHub repository)"
    )
}

CURATED_UNSOLVED_CASES = [
    {
        "title": "The Isdal Woman",
        "summary": (
            "A woman found dead in Norway's Isdalen valley in 1970 was never identified; "
            "the circumstances of her death remain disputed."
        ),
        "extract": (
            "On 29 November 1970, hikers found the burned body of an unidentified woman "
            "in Isdalen near Bergen, Norway. Investigators discovered that identifying "
            "labels had been removed from clothing and belongings. Two suitcases at "
            "Bergen railway station were later linked to her through fingerprints; they "
            "contained wigs, clothes, cosmetics, foreign currency and travel records. "
            "Hotel records showed that she had used several aliases while travelling "
            "around Norway and Europe. Police concluded that her death was probably "
            "suicide, but the precise sequence of events and the reasons for the false "
            "identities were never established. Later DNA and isotope work narrowed her "
            "possible geographical background without publicly confirming her name. "
            "Her identity remains unknown, and the circumstances of her death remain "
            "unresolved; theories about espionage have not been proven."
        ),
        "source_name": "The Norwegian American",
        "source_url": "https://www.norwegianamerican.com/bergens-cold-case-isdal-woman/",
        "source_published_at": "2024-03-16",
        "source_language": "en",
        "open_question": "What was the woman's identity, and why did she travel under multiple aliases?",
        "source_license": "Copyrighted source; facts paraphrased",
        "search_query": "curated-direct:isdal-woman",
    },
]


UNSOLVED_DIRECT_CASE_TITLES = [
    "D. B. Cooper",
    "Mary Celeste",
    "Isdal Woman",
    "Roanoke Colony",
    "Sodder children disappearance",
    "Yuba County Five",
]


UNSOLVED_QUERIES = [
    # Prefer individually identifiable, well-documented mysteries over generic
    # search results. The AI editor still has to verify that the case is open.
    "D. B. Cooper disappearance identity remains unknown",
    "Mary Celeste abandoned ship crew disappearance mystery",
    "Roanoke Colony disappearance fate remains unknown",
    "Isdal Woman unidentified identity unresolved",
    "Sodder children disappearance unsolved case",
    "Yuba County Five disappearance unresolved",
    "Princes in the Tower fate remains unknown",
    "specific unsolved historical mystery named case",
]

# Wider discovery scopes are used only after all existing candidates fail.
# Each round broadens discovery while the candidate filter still requires
# one identifiable case and explicit unresolved evidence.
UNSOLVED_QUERY_SCOPES = {
    1: [
        "famous unresolved historical mystery specific named case",
        "famous unsolved disappearance named person ship aircraft",
        "unresolved shipwreck mystery named vessel missing crew",
        "unsolved aviation disappearance named flight",
        "unresolved archaeological discovery named site artifact",
        "historical identity mystery remains unknown named person",
        "unresolved historical event cause remains unknown",
        "unexplained manuscript authorship origin named manuscript",
    ],
    2: [
        "historical mystery unresolved evidence named incident",
        "missing expedition unresolved fate named expedition",
        "lost colony disappearance unexplained named settlement",
        "unidentified historical person identity unresolved named case",
        "unexplained disaster cause unresolved named event",
        "ancient artifact purpose unknown named artifact",
        "unresolved scientific anomaly named observation",
        "famous cold case historical disappearance unresolved",
    ],
    3: [
        "what happened to named historical person remains unknown",
        "cause of named historical event remains unexplained",
        "where is named lost ship unresolved disappearance",
        "origin of named ancient object remains unknown",
        "identity of named historical figure remains unknown",
        "unresolved mystery named location historical evidence",
        "unexplained historical incident competing explanations",
        "unexplained scientific observation named phenomenon",
    ],
}

UNSOLVED_TITLE_TERMS = (
    "mystery", "mysterious", "unsolved", "unexplained",
    "open problem", "unresolved", "disappearance", "missing",
    "vanished", "lost", "unidentified", "signal", "shipwreck",
    "expedition", "colony", "artifact", "manuscript", "flight",
    "incident", "anomaly", "cold case", "fate", "whereabouts",
)

UNSOLVED_GENERIC_TITLES = {
    "historical mysteries", "history s greatest mysteries",
    "unsolved mysteries", "mysteries of history",
    "unexplained phenomena", "mysteries", "historical enigmas",
    "list of unsolved problems", "list of unsolved questions",
}

UNSOLVED_SPECIFICITY_PATTERNS = (
    r"\b(?:the )?(?:origin|cause|identity|location|fate|whereabouts) of .{3,100} (?:unknown|unexplained|unresolved)\b",
    r"\b(?:identity|fate|cause|whereabouts) (?:remains?|is) (?:still )?(?:unknown|unresolved|unexplained)\b",
    r"\b(?:cause|fate) of .{3,100} remains? (?:a )?mystery\b",
    r"\b(?:who|what|where|why|how) (?:was|were|is|are|did|does) .{3,120}\?",
    r"\bwhat happened to .{3,120}\b",
    r"\b(?:crew|person|children|individuals?) (?:disappeared|vanished|went missing)\b",
    r"\bremains? unexplained\b",
    r"\bhas not been (?:solved|explained|identified|located)\b",
    r"\bremain(?:s)? unsolved\b",
    r"\bno accepted explanation\b",
)

UNSOLVED_EVIDENCE_PATTERNS = (
    r"\bremains? (?:a )?mystery\b",
    r"\bis still a mystery\b",
    r"\bremains? unexplained\b",
    r"\bhas not been (?:solved|explained|identified|located|found)\b",
    r"\bhas never been (?:solved|explained|identified|located|found)\b",
    r"\bremain(?:s)? unsolved\b",
    r"\b(?:is|remains?|has remained) (?:still )?(?:unknown|unclear|unexplained|unresolved)\b",
    r"\b(?:fate|identity|origin|cause|whereabouts) .{0,100} (?:unknown|unclear|unexplained|unresolved)\b",
    r"\bno (?:accepted )?(?:account|explanation|theory) has been confirmed\b",
    r"\bno definitive (?:account|explanation|answer)\b",
    r"\bthe case remains? unresolved\b",
    r"\bremains? unidentified\b",
    r"\bno consensus (?:exists|has emerged|has been reached)\b",
    r"\bthe evidence remains inconclusive\b",
    r"\bthe question of .{3,100} remains open\b",
    r"\bhas never been identified\b",
    r"\bdisappeared without a trace\b",
    r"\bdisappeared from radar\b",
    r"\baircraft .{0,80}(?:missing|disappeared)\b",
    r"\bopen problem in (?:mathematics|physics|science)\b",
)


# --------------------------------------------------
# GENERAL
# --------------------------------------------------

def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )


def get_supabase_client():
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)

def get_json_with_retry(url, params=None):
    """Retry transient network/API failures without retrying permanent client errors."""
    last_error = None
    for attempt in range(3):
        try:
            response = requests.get(
                url, params=params, headers=HEADERS, timeout=REQUEST_TIMEOUT
            )
            status_code = getattr(response, "status_code", 200)
            if status_code == 429 or status_code in (408, 425, 500, 502, 503, 504):
                if attempt == 2:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = min(60, max(2, int(retry_after))) if retry_after else 2 ** (attempt + 1)
                except (TypeError, ValueError):
                    delay = 2 ** (attempt + 1)
                logging.warning("Átmeneti API HTTP %s; újrapróbálás %s mp múlva.", status_code, delay)
                time.sleep(delay)
                continue
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise RuntimeError("Az API nem JSON objektumot adott vissza.")
            return payload
        except (requests.Timeout, requests.ConnectionError) as error:
            last_error = error
            if attempt == 2:
                break
            delay = 2 ** (attempt + 1)
            logging.warning("Átmeneti hálózati hiba; újrapróbálás %s mp múlva: %s", delay, error)
            time.sleep(delay)
    raise RuntimeError("API-lekérés három próbálkozás után sikertelen: " + str(last_error))


def clean_text(value):
    if not value:
        return ""

    value = html.unescape(str(value))
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)

    return value.strip()


def clean_multiline_text(value):
    """Clean source text while preserving transcript line and paragraph breaks."""
    if not value:
        return ""
    value = html.unescape(str(value))
    value = re.sub(r"<[^>]+>", " ", value)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in value.splitlines()]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def content_exists_by_url(supabase, source_url):
    result = (
        supabase.table("shard_content_items")
        .select("id")
        .eq("source_url", source_url)
        .limit(1)
        .execute()
    )

    return bool(result.data)


def content_exists_by_title(supabase, section_code, title):
    result = (
        supabase.table("shard_content_items")
        .select("id")
        .eq("section_code", section_code)
        .eq("title", title)
        .limit(1)
        .execute()
    )

    return bool(result.data)


def save_record(supabase, record):
    supabase.table("shard_content_items").insert(
        record
    ).execute()


# --------------------------------------------------
# UNSOLVED - WIKIPEDIA
# --------------------------------------------------

def get_daily_unsolved_queries(scope_level=0):
    """Return a deterministic query set; higher scopes broaden discovery."""
    queries = UNSOLVED_QUERY_SCOPES.get(scope_level, UNSOLVED_QUERIES) if scope_level else UNSOLVED_QUERIES
    index = date.today().toordinal() % len(queries)
    return [
        queries[(index + offset) % len(queries)]
        for offset in range(len(queries))
    ]


def get_daily_unsolved_query():
    """Backward-compatible accessor for the primary daily query."""
    return get_daily_unsolved_queries()[0]


def fetch_unsolved_seed_list_pages():
    """Fetch named cases linked from Wikipedia's documented unsolved-history list."""
    seed_title = "List of unsolved historical mysteries and proposed explanations"
    seed = get_json_with_retry(WIKIPEDIA_API, params={
        "action": "query", "titles": seed_title, "prop": "info",
        "inprop": "url", "format": "json", "formatversion": 2,
    })
    seed_pages = seed.get("query", {}).get("pages", [])
    if not seed_pages or seed_pages[0].get("missing"):
        raise RuntimeError("The Wikipedia Unsolved historical mysteries seed list was not found.")
    seed_page_id = seed_pages[0].get("pageid")
    if not seed_page_id:
        raise RuntimeError("The Wikipedia Unsolved seed list has no page ID.")

    links_data = get_json_with_retry(WIKIPEDIA_API, params={
        "action": "query", "pageids": seed_page_id, "prop": "links",
        "plnamespace": 0, "pllimit": 100, "format": "json", "formatversion": 2,
    })
    linked_pages = links_data.get("query", {}).get("pages", [])
    titles = [
        link.get("title") for page in linked_pages
        for link in page.get("links", [])
        if link.get("title") and link.get("title") != seed_title
    ]
    if not titles:
        return []
    page_data = get_json_with_retry(WIKIPEDIA_API, params={
        "action": "query", "titles": "|".join(titles[:100]),
        "prop": "extracts|info", "exintro": 1, "explaintext": 1,
        "inprop": "url", "format": "json", "formatversion": 2,
    })
    return page_data.get("query", {}).get("pages", [])


def fetch_direct_unsolved_case_pages():
    """Fetch a small, curated set of named open cases directly by Wikipedia title."""
    data = get_json_with_retry(WIKIPEDIA_API, params={
        "action": "query",
        "titles": "|".join(UNSOLVED_DIRECT_CASE_TITLES),
        "prop": "extracts|info",
        "exchars": 4000,
        "explaintext": 1,
        "inprop": "url",
        "format": "json",
        "formatversion": 2,
    })
    return [
        page for page in data.get("query", {}).get("pages", [])
        if not page.get("missing")
    ]


def fetch_wikipedia_pages(search_query):
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": search_query,
        "gsrnamespace": 0,
        "gsrlimit": 20,
        "prop": "extracts|info",
        "exintro": 1,
        "explaintext": 1,
        "inprop": "url",
        "format": "json",
        "formatversion": 2,
    }

    data = get_json_with_retry(WIKIPEDIA_API, params=params)

    if "error" in data:
        raise RuntimeError(
            "Wikipedia API error: "
            + data["error"].get("info", "Unknown error")
        )

    return data.get("query", {}).get("pages", [])


def unsolved_candidate_rejection_reason(page):
    """Return a stable rejection code, or None when a named unresolved case is usable."""
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))
    if not title:
        return "missing_title"
    if len(extract) < 250:
        return "extract_too_short"
    if "(disambiguation)" in title.lower():
        return "disambiguation_page"

    normalized_title = re.sub(r"[^a-z0-9 ]+", " ", title.casefold())
    normalized_title = re.sub(r"\s+", " ", normalized_title).strip()
    if normalized_title in UNSOLVED_GENERIC_TITLES:
        return "generic_title"

    # One named case only; never a catch-all list, directory, chronology or overview.
    if re.search(
        r"\b(?:list|lists|index|category|catalog|catalogue|directory|timeline|chronology)\b"
        r"|\bpeople who (?:disappeared|vanished|went missing)\b"
        r"|\bmissing persons\b",
        normalized_title,
        re.IGNORECASE,
    ):
        return "list_or_overview_title"

    evidence_text = extract[:3500].casefold()
    if re.search(
        r"^\s*(?:this is|the following is|here is) (?:a )?(?:list|directory|catalogue|catalog)\b"
        r"|^\s*(?:list of|index of)\b",
        evidence_text,
        re.IGNORECASE,
    ):
        return "list_or_overview_extract"

    abstract_math_topics = (
        "existence and mass gap", "millennium prize problem", "riemann hypothesis",
        "p vs np problem", "navier-stokes existence", "hodge conjecture",
        "birch and swinnerton-dyer",
    )
    if any(term in normalized_title for term in abstract_math_topics):
        return "abstract_math_problem"

    rejected_title_patterns = (
        r"^unexplained phenomena$", r"^unidentified flying object$",
        r"^the unexplained files$", r"^unsolved history$",
        r"^mystery (?:film|fiction)$", r"^theory of everything$",
        r"^millennium prize problems$", r"^modern physics$",
        r"^people who (?:disappeared|vanished)", r"^list of people who",
        r"^list of unsolved", r"^history of ", r"^overview of ",
        r"^culture of ", r"^geography of ", r"^history ",
    )
    if any(re.search(pattern, normalized_title) for pattern in rejected_title_patterns):
        return "rejected_overview_title"

    explicit_evidence = any(
        re.search(pattern, evidence_text, re.IGNORECASE)
        for pattern in UNSOLVED_EVIDENCE_PATTERNS
    )
    if not explicit_evidence:
        return "no_explicit_unresolved_evidence"

    title_matches = any(term in title.casefold() for term in UNSOLVED_TITLE_TERMS)
    title_words = [word.strip(".,:;()[]{}!?") for word in title.split()]
    named_title_words = [
        word for word in title_words
        if word and word[0].isupper()
        and word.casefold() not in {"the", "a", "an", "of", "and", "in", "on"}
    ]
    named_case_title = len(named_title_words) >= 2
    if not (title_matches or named_case_title):
        return "title_not_specific_case"

    # A named case plus explicit unresolved evidence is enough. Do not require
    # a second overlapping phrase that many legitimate Wikipedia summaries lack.
    return None


def is_unsolved_candidate(page):
    return unsolved_candidate_rejection_reason(page) is None


def build_unsolved_record(page, search_query):
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))

    source_url = page.get("source_url") or page.get("fullurl")

    if not source_url:
        source_url = (
            "https://en.wikipedia.org/wiki/"
            + quote(title.replace(" ", "_"))
        )

    summary = extract[:900]

    if len(extract) > 900:
        summary = summary.rsplit(" ", 1)[0] + "..."

    return {
        "section_code": "unsolved",
        "title": title,
        "summary": summary,
        "body": extract,
        "source_name": page.get("source_name") or "Wikipedia",
        "source_url": source_url,
        "source_published_at": page.get("source_published_at"),
        "source_language": page.get("source_language") or "en",
        "status": "candidate",
        "metadata": {
            "collector": "WORLD_SHARDS_M1.4",
            "collector_version": VERSION,
            "source_provider": page.get("source_name") or "Wikipedia",
            "source_license": page.get("source_license") or "CC BY-SA",
            "source_license_url": (
                "https://creativecommons.org/licenses/by-sa/4.0/"
                if not page.get("source_name") else None
            ),
            "attribution_required": True,
            "search_query": page.get("search_query") or search_query,
            "wikipedia_page_id": page.get("pageid"),
            "candidate_review_required": True,
            "editorial_open_question": page.get("open_question"),
            "note": (
                "Curated named case or search-result candidate. "
                "AI editorial review is required before publication."
            ),
        },
    }


def collect_unsolved(supabase, scope_level=0):
    queries = get_daily_unsolved_queries() if scope_level == 0 else get_daily_unsolved_queries(scope_level=scope_level)
    logging.info("UNSOLVED: discovery scope %s (%s queries).", scope_level, len(queries))
    saved = 0
    skipped = 0
    fetched = 0
    successful_queries = 0
    failed_queries = []
    seen_urls = set()
    skip_reasons = {}

    def record_skip(reason):
        nonlocal skipped
        skipped += 1
        skip_reasons[reason] = skip_reasons.get(reason, 0) + 1

    # First tier: named cases linked from the established Wikipedia list.
    # This avoids starting with broad free-text search results.
    if scope_level == 0:
        # Keep the two discovery sources independent: a rate limit on the broad
        # seed list must not prevent the curated direct-title fetch from running.
        curated_pages = CURATED_UNSOLVED_CASES
        try:
            direct_pages = fetch_direct_unsolved_case_pages()
        except Exception as direct_error:
            direct_pages = []
            logging.warning("UNSOLVED: direct named-case fetch failed: %s", direct_error)
        try:
            seed_pages = fetch_unsolved_seed_list_pages()
        except Exception as seed_error:
            seed_pages = []
            logging.warning("UNSOLVED: seed-list discovery failed; targeted search will continue: %s", seed_error)
        # The curated externally sourced case is first; then direct Wikipedia
        # pages; broad seed-list links are only a last resort.
        combined_seed_pages = curated_pages + direct_pages + seed_pages
        logging.info(
            "UNSOLVED: %s curated cases, %s directly requested named cases and %s linked seed-list pages fetched.",
            len(curated_pages), len(direct_pages), len(seed_pages),
        )
        for page in combined_seed_pages:
            if saved >= UNSOLVED_LIMIT:
                break
            fetched += 1
            rejection = unsolved_candidate_rejection_reason(page)
            if rejection:
                record_skip(rejection)
                continue
            record = build_unsolved_record(page, "direct-case-or-seed-list:unsolved-historical-mysteries")
            source_url = record["source_url"]
            if source_url in seen_urls:
                record_skip("duplicate_url_in_run")
                continue
            if content_exists_by_url(supabase, source_url):
                record_skip("already_in_database")
                continue
            seen_urls.add(source_url)
            save_record(supabase, record)
            saved += 1
            logging.info("UNSOLVED: named-case candidate saved '%s'.", record["title"])

    for search_query in queries:
        if saved >= UNSOLVED_LIMIT:
            break

        logging.info(
            "UNSOLVED: searching Wikipedia for '%s'",
            search_query,
        )
        try:
            pages = fetch_wikipedia_pages(search_query)
            successful_queries += 1
        except Exception as error:
            failed_queries.append(search_query)
            logging.exception(
                "UNSOLVED: query failed for '%s': %s",
                search_query,
                error,
            )
            continue

        for page in pages:
            if saved >= UNSOLVED_LIMIT:
                break
            fetched += 1

            rejection = unsolved_candidate_rejection_reason(page)
            if rejection:
                record_skip(rejection)
                continue

            record = build_unsolved_record(page, search_query)
            source_url = record["source_url"]
            if source_url in seen_urls:
                record_skip("duplicate_url_in_run")
                continue
            seen_urls.add(source_url)

            if content_exists_by_url(supabase, source_url):
                record_skip("already_in_database")
                continue

            save_record(supabase, record)
            saved += 1
            logging.info("UNSOLVED: saved '%s'", record["title"])

    if successful_queries == 0 and saved == 0:
        raise RuntimeError(
            "Unsolved discovery failed: all %s Wikipedia queries failed."
            % len(queries)
        )

    logging.info(
        "UNSOLVED finished: %s saved, %s skipped, %s pages scanned, "
        "%s/%s queries successful; skip reasons=%s.",
        saved,
        skipped,
        fetched,
        successful_queries,
        len(queries),
        skip_reasons,
    )

    return {
        "section": "unsolved",
        "saved": saved,
        "skipped": skipped,
        "fetched": fetched,
        "queries_checked": successful_queries,
        "queries_failed": len(failed_queries),
        "skip_reasons": skip_reasons,
    }


def collect_unsolved_with_fallback(supabase):
    """Expand named-case discovery until a useful reserve exists or all scopes are exhausted."""
    aggregate = {
        "section": "unsolved", "saved": 0, "skipped": 0, "fetched": 0,
        "queries_checked": 0, "queries_failed": 0, "scopes_attempted": [],
        "skip_reasons": {},
    }
    errors = []
    for scope_level in range(4):
        try:
            result = collect_unsolved(supabase, scope_level=scope_level)
            aggregate["scopes_attempted"].append(scope_level)
            for key in ("saved", "skipped", "fetched", "queries_checked", "queries_failed"):
                aggregate[key] += int(result.get(key) or 0)
            for reason, count in (result.get("skip_reasons") or {}).items():
                aggregate["skip_reasons"][reason] = aggregate["skip_reasons"].get(reason, 0) + int(count or 0)
            logging.info(
                "UNSOLVED fallback scope %s: %s új jelölt; összesen %s/%s.",
                scope_level, result.get("saved", 0), aggregate["saved"], UNSOLVED_LIMIT,
            )
        except Exception as error:
            errors.append(f"scope {scope_level}: {type(error).__name__}: {error}")
            logging.warning("UNSOLVED discovery scope %s failed; broader scope follows: %s", scope_level, error)
        if aggregate["saved"] >= UNSOLVED_LIMIT:
            break
    if aggregate["saved"] == 0 and errors:
        raise RuntimeError("Unsolved discovery failed in every scope: " + " | ".join(errors[-4:]))
    logging.info(
        "UNSOLVED discovery reserve complete: %s new candidates from scopes %s; skip reasons=%s.",
        aggregate["saved"], aggregate["scopes_attempted"], aggregate["skip_reasons"],
    )
    return aggregate


# --------------------------------------------------
# CLOSING - XKCD
# --------------------------------------------------

def fetch_xkcd_comic(comic_number=None):
    url = (
        f"https://xkcd.com/{comic_number}/info.0.json"
        if comic_number is not None
        else XKCD_API
    )
    data = get_json_with_retry(url)

    if not data.get("num") or not data.get("img"):
        raise RuntimeError("Invalid xkcd API response.")

    if comic_number is not None and int(data["num"]) != int(comic_number):
        raise RuntimeError(
            f"xkcd API returned comic #{data.get('num')} instead of #{comic_number}."
        )

    return data


def build_xkcd_record(comic):
    try:
        comic_number = int(comic.get("num"))
    except (TypeError, ValueError):
        raise RuntimeError("Invalid xkcd comic number.")
    if comic_number < 1:
        raise RuntimeError("Invalid xkcd comic number.")

    title = clean_text(comic.get("title", ""))
    alt_text = clean_text(comic.get("alt", ""))
    transcript = clean_multiline_text(comic.get("transcript", ""))

    image_url = str(comic.get("img", "")).strip()
    image = urlparse(image_url)
    if not title:
        raise RuntimeError(f"xkcd #{comic_number} has no title.")
    if not alt_text:
        raise RuntimeError(f"xkcd #{comic_number} has no alternative text.")
    if image.scheme != "https" or image.hostname != "imgs.xkcd.com":
        raise RuntimeError(f"xkcd #{comic_number} has an invalid image URL.")

    source_url = f"https://xkcd.com/{comic_number}/"

    body_parts = [
        f"Comic title: {title}",
    ]

    if alt_text:
        body_parts.extend([
            "",
            "Alternative text:",
            alt_text,
        ])

    if transcript:
        body_parts.extend([
            "",
            "Transcript:",
            transcript,
        ])

    return {
        "section_code": "closing",
        "title": f"xkcd #{comic_number}: {title}",
        "summary": alt_text[:900] or title,
        "body": "\n".join(body_parts),
        "source_name": "xkcd",
        "source_url": source_url,
        "image_url": image_url,
        "source_language": "en",
        "status": "candidate",
        "metadata": {
            "collector": "WORLD_SHARDS_M1.4",
            "collector_version": VERSION,
            "source_provider": "xkcd",
            "source_license": "CC BY-NC 2.5",
            "source_license_url": (
                "https://creativecommons.org/licenses/by-nc/2.5/"
            ),
            "attribution_required": True,
            "comic_number": comic_number,
            "comic_title": title,
            "publication_year": comic.get("year"),
            "publication_month": comic.get("month"),
            "publication_day": comic.get("day"),
            "image_url": image_url,
            "alt_text": alt_text,
            "transcript": transcript,
        },
    }


def collect_xkcd(supabase):
    logging.info("CLOSING: finding the newest unused xkcd comic.")

    latest = fetch_xkcd_comic()
    latest_number = int(latest["num"])
    skipped = 0

    # xkcd publishes on selected weekdays, not every day. If the latest comic
    # has already appeared in an edition, walk backwards through the official
    # archive and choose the newest comic that has never been selected.
    for offset in range(100):
        comic_number = latest_number - offset
        if comic_number < 1:
            break

        comic = latest if offset == 0 else fetch_xkcd_comic(comic_number)
        record = build_xkcd_record(comic)

        existing = (
            supabase.table("shard_content_items")
            .select("id,image_url,status")
            .eq("source_url", record["source_url"])
            .limit(1)
            .execute()
        )

        if existing.data:
            existing_item = existing.data[0]

            if existing_item.get("status") == "candidate":
                # A candidate left by an interrupted run is still unused.
                update_fields = {}
                if (
                    record.get("image_url")
                    and existing_item.get("image_url") != record["image_url"]
                ):
                    update_fields["image_url"] = record["image_url"]

                if update_fields:
                    (
                        supabase.table("shard_content_items")
                        .update(update_fields)
                        .eq("id", existing_item["id"])
                        .execute()
                    )

                logging.info(
                    "xkcd #%s reused as an unselected candidate.",
                    comic_number,
                )
                return {
                    "source": "xkcd",
                    "saved": 0,
                    "skipped": skipped,
                    "reactivated": 1,
                    "comic_number": comic_number,
                }

            # selected/published records must never be returned to candidate.
            logging.info(
                "xkcd #%s already used (status=%s); trying the previous comic.",
                comic_number,
                existing_item.get("status"),
            )
            skipped += 1
            continue

        save_record(supabase, record)
        logging.info(
            "xkcd saved as the newest unused comic: #%s - %s",
            comic_number,
            record["title"],
        )
        return {
            "source": "xkcd",
            "saved": 1,
            "skipped": skipped,
            "comic_number": comic_number,
        }

    raise RuntimeError(
        "No unused xkcd comic found in the latest 100 archive entries."
    )


# --------------------------------------------------
# CLOSING - JOKEAPI (NO FILTERING)
# --------------------------------------------------

def fetch_jokes():
    params = {
        "amount": JOKE_LIMIT,
        "format": "json",
    }

    # Intentionally no blacklistFlags or safe-mode.
    # All JokeAPI categories and content flags are allowed.

    data = get_json_with_retry(JOKE_API, params=params)

    if data.get("error"):
        raise RuntimeError(
            "JokeAPI error: "
            + str(data.get("message", "Unknown error"))
        )

    if "jokes" in data:
        return data["jokes"]

    if "joke" in data or "setup" in data:
        return [data]

    return []


def build_joke_record(joke):
    category = clean_text(joke.get("category", "Any"))
    joke_id = joke.get("id")
    if joke_id is None:
        return None
    try:
        joke_id = int(joke_id)
    except (TypeError, ValueError):
        return None
    joke_type = joke.get("type", "single")

    if joke_type == "twopart":
        setup = clean_text(joke.get("setup", ""))
        delivery = clean_text(joke.get("delivery", ""))

        if not setup or not delivery:
            return None

        title = setup
        summary = setup
        body = setup + "\n\n" + delivery

    else:
        joke_text = clean_text(joke.get("joke", ""))

        if not joke_text:
            return None

        title = joke_text
        summary = joke_text[:500]
        body = joke_text

    source_url = (
        f"https://v2.jokeapi.dev/joke/Any?idRange={joke_id}-{joke_id}"
    )

    flags = joke.get("flags", {})

    return {
        "section_code": "closing",
        "title": title,
        "summary": summary,
        "body": body,
        "source_name": "JokeAPI",
        "source_url": source_url,
        "source_language": "en",
        "status": "candidate",
        "metadata": {
            "collector": "WORLD_SHARDS_M1.4",
            "collector_version": VERSION,
            "source_provider": "JokeAPI",
            "source_license": "Provider terms apply",
            "attribution_required": False,
            "joke_id": joke_id,
            "category": category,
            "joke_type": joke_type,
            "flags": flags,
            "content_filtering": False,
        },
    }


def collect_jokes(supabase):
    logging.info(
        "CLOSING: fetching unfiltered jokes from JokeAPI."
    )

    jokes = fetch_jokes()

    saved = 0
    skipped = 0

    for joke in jokes:
        if saved >= JOKE_LIMIT:
            break

        record = build_joke_record(joke)

        if not record:
            skipped += 1
            continue

        # JokeAPI IDs are stable; titles are not (and can legitimately repeat).
        if content_exists_by_url(supabase, record["source_url"]):
            skipped += 1
            continue

        save_record(supabase, record)
        saved += 1

        logging.info(
            "JokeAPI saved: %s",
            record["title"][:100],
        )

    logging.info(
        "JokeAPI finished: %s saved, %s skipped",
        saved,
        skipped,
    )

    return {
        "source": "JokeAPI",
        "saved": saved,
        "skipped": skipped,
    }


# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():
    setup_logging()

    logging.info("WORLD SHARDS M1.4 starting.")
    logging.info("Version: %s", VERSION)

    supabase = get_supabase_client()

    results = []
    errors = []

    edition_date = os.getenv("EDITION_DATE") or date.today().isoformat()
    manifest = edition_manifest(edition_date)
    collectors = []
    if manifest["parity"] == "even":
        collectors.append(("unsolved", collect_unsolved_with_fallback))
    if manifest["closing_type"] == "comic":
        collectors.append(("xkcd", collect_xkcd))
    else:
        collectors.append(("JokeAPI", collect_jokes))

    for collector_name, collector in collectors:
        try:
            result = collector(supabase)
            results.append(result)

        except Exception as error:
            logging.exception(
                "%s collector failed: %s",
                collector_name,
                error,
            )
            errors.append(collector_name)

    total_saved = sum(
        result["saved"] for result in results
    )

    logging.info("------------------------------------")
    logging.info("M1.4 COLLECTION SUMMARY")
    logging.info("Total saved: %s", total_saved)

    for result in results:
        logging.info(
            "%s: %s saved, %s skipped",
            result.get("section", result.get("source")),
            result["saved"],
            result["skipped"],
        )

    if errors:
        logging.error(
            "Failed collectors: %s",
            ", ".join(errors),
        )
        raise SystemExit(1)

    logging.info("WORLD SHARDS M1.4 completed successfully.")


if __name__ == "__main__":
    main()
