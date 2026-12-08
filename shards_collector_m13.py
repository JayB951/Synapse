
"""
WORLD SHARDS - M1.3 Content Collector
Version: 0.1.0

Sections:
- the_thinker
- battlefield
- fundamentals
- world_explorer

Source:
- English Wikipedia / MediaWiki Action API

The collector stores source material as candidate records.
It does not generate or translate editorial content.
"""

import os
import re
import html
import logging
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import requests
from resilient_storage import create_resilient_client
from edition_schedule import edition_manifest
VERSION = "0.3.0"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
REQUEST_TIMEOUT = 30
MIN_REQUEST_INTERVAL = 10.0
MAX_REQUEST_ATTEMPTS = 3
WIKIMEDIA_BLOCKED = False
ITEMS_PER_SECTION = 5
LAST_WIKIMEDIA_REQUEST = 0.0

HEADERS = {
    "User-Agent": "WORLD-SHARDS/0.1 (https://github.com/JayB951/Synapse; Wikimedia API use for a non-commercial research project)"
}

SECTION_CONFIG = {
    "the_thinker": {
        "name": "The Thinker",
        "queries": [
            'intitle:"thought experiment" philosophy',
            'intitle:paradox philosophy ethics',
            '"trolley problem" OR "ship of Theseus" OR "Chinese room"',
            '"problem of evil" OR "problem of induction" OR "brain in a vat"',
            '"veil of ignorance" OR "social contract" OR "categorical imperative"',
            '"free will" philosophy determinism',
            '"personal identity" philosophy OR "hard problem of consciousness"',
            '"epistemology" skepticism knowledge philosophy',
            '"utilitarianism" OR "virtue ethics" OR "moral realism"',
            '"existentialism" OR "absurdism" OR "philosophy of mind"',
        ],
    },
    "battlefield": {
        "name": "Battlefield",
        "queries": [
            '"Battle of the Bulge" OR "Normandy landings" OR "D-Day"',
            '"Operation Overlord" OR "Operation Market Garden" OR "Operation Bagration"',
            'intitle:"Battle of" named historical battle',
            'intitle:"Siege of" named historical siege',
            'named naval battles with dates and belligerents',
            'named battles of the American Civil War',
            'named battles of World War I',
            'named ancient and medieval battles',
        ],
    },
    "fundamentals": {
        "name": "Fundamentals",
        "queries": [
            '"Newton\'s laws of motion" OR "conservation of energy" OR entropy',
            '"DNA replication" OR "natural selection" OR "cell division"',
            '"Bayes\' theorem" OR "Pythagorean theorem" OR "prime number"',
            '"chemical bond" OR pH OR oxidation OR reduction',
            'gravity OR "electromagnetic spectrum" OR "plate tectonics"',
            'evolution OR photosynthesis OR "immune system"',
            '"classical conditioning" OR "working memory" OR perception',
            '"supply and demand" OR inflation OR "opportunity cost"',
            '"black hole" OR "natural selection" OR "greenhouse effect"',
            '"mitosis" OR "meiosis" OR "protein synthesis"',
            '"kinetic energy" OR "potential energy" OR "momentum"',
            '"probability distribution" OR "statistical significance" OR correlation',
        ],
    },
    "world_explorer": {
        "name": "World Explorer",
        "queries": [
            "natural wonders of the world",
            "unusual geological formations",
            "famous waterfalls canyons and caves",
            "unique islands and remote places",
            "national parks natural landmarks",
            "volcanic landscapes and geological wonders",
            "deserts mountains and natural formations",
            "unusual lakes rivers and landscapes",
        ],
    },
}


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )


def get_supabase_client():
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)

def clean_text(value):
    if not value:
        return ""

    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


class WikimediaPolicyBlock(RuntimeError):
    """Wikimedia has rejected automated access; stop all Wikimedia calls this run."""


def wikimedia_get_json(url, params):
    """Respect Wikimedia throttling and stop immediately on an access block."""
    global LAST_WIKIMEDIA_REQUEST, WIKIMEDIA_BLOCKED

    if WIKIMEDIA_BLOCKED:
        raise WikimediaPolicyBlock(
            "Wikimedia access was blocked earlier in this run; no further requests will be made."
        )

    for attempt in range(MAX_REQUEST_ATTEMPTS):
        elapsed = time.monotonic() - LAST_WIKIMEDIA_REQUEST
        if elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)

        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        except (requests.Timeout, requests.ConnectionError) as error:
            LAST_WIKIMEDIA_REQUEST = time.monotonic()
            if attempt == MAX_REQUEST_ATTEMPTS - 1:
                raise
            delay = 10.0 * (2 ** attempt)
            logging.warning(
                "Temporary Wikimedia network error; retrying in %.0f seconds (%s/%s): %s",
                delay, attempt + 1, MAX_REQUEST_ATTEMPTS, error,
            )
            time.sleep(delay)
            continue
        LAST_WIKIMEDIA_REQUEST = time.monotonic()

        # Wikimedia's 429 response may indicate an automated-access block,
        # not a transient rate limit. Do not retry or attempt to work around it.
        if response.status_code in (403, 429):
            WIKIMEDIA_BLOCKED = True
            raise WikimediaPolicyBlock(
                f"Wikimedia denied this request with HTTP {response.status_code}; "
                "the API will remain disabled for the rest of this run."
            )

        if response.status_code in (500, 502, 503, 504):
            if attempt == MAX_REQUEST_ATTEMPTS - 1:
                response.raise_for_status()
            retry_after = response.headers.get("Retry-After")
            try:
                delay = max(10.0, float(retry_after)) if retry_after else 30.0 * (2 ** attempt)
            except (TypeError, ValueError):
                delay = 30.0 * (2 ** attempt)
            logging.warning(
                "Temporary Wikimedia API HTTP %s; retrying in %.0f seconds (%s/%s).",
                response.status_code, delay, attempt + 1, MAX_REQUEST_ATTEMPTS,
            )
            time.sleep(delay)
            continue

        response.raise_for_status()
        return response.json()

    raise RuntimeError("Wikimedia API request failed after all retry attempts.")


def get_daily_query(section_code):
    queries = SECTION_CONFIG[section_code]["queries"]
    day_number = date.today().toordinal()
    return queries[day_number % len(queries)]


def fetch_wikipedia_pages(search_query):
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": search_query,
        "gsrnamespace": 0,
        "gsrlimit": 12,
        "prop": "extracts|info|coordinates|pageimages",
        "piprop": "thumbnail",
        "pithumbsize": 1600,
        "exintro": 1,
        "explaintext": 1,
        "inprop": "url",
        "colimit": 1,
        "format": "json",
        "formatversion": 2,
    }

    data = wikimedia_get_json(WIKIPEDIA_API, params)

    if "error" in data:
        raise RuntimeError(
            f"Wikipedia API error: {data['error'].get('info', 'Unknown error')}"
        )

    pages = data.get("query", {}).get("pages", [])

    return pages


def fetch_wikipedia_full_extract(page_id):
    """Fetch a longer plaintext source extract for Battlefield editorial work."""
    if not page_id:
        return ""
    params = {
        "action": "query",
        "pageids": str(page_id),
        "prop": "extracts",
        "explaintext": 1,
        "exchars": 12000,
        "format": "json",
        "formatversion": 2,
    }
    data = wikimedia_get_json(WIKIPEDIA_API, params)
    pages = data.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        return ""
    return clean_text(pages[0].get("extract", ""))


def enrich_battlefield_candidate_sources(supabase):
    """Replace short intro-only extracts on unused Battlefield candidates with fuller sources."""
    response = (
        supabase.table("shard_content_items")
        .select("id,title,body,source_url,metadata")
        .eq("section_code", "battlefield")
        .eq("status", "candidate")
        .order("relevance_score", desc=True)
        # Enrich only the five highest-ranked candidates needed for the edition.
        # The previous 50-row sweep could make up to 50 rate-limited Wikimedia
        # requests (10 seconds apart) before the collector reached other sections.
        .limit(5)
        .execute()
    )
    rows = response.data or []
    refreshed = 0
    seen_page_ids = set()
    for row in rows:
        metadata = row.get("metadata") or {}
        page_id = metadata.get("wikipedia_page_id") if isinstance(metadata, dict) else None
        if not page_id or str(page_id) in seen_page_ids:
            continue
        seen_page_ids.add(str(page_id))
        current_body = clean_text(row.get("body", ""))
        if len(current_body) >= 1800:
            continue
        try:
            full_extract = fetch_wikipedia_full_extract(page_id)
        except WikimediaPolicyBlock:
            raise
        except Exception as error:
            logging.warning(
                "Battlefield source enrichment failed for '%s'; keeping existing source: %s",
                row.get("title", ""),
                error,
            )
            continue
        if len(full_extract) <= len(current_body):
            continue
        (
            supabase.table("shard_content_items")
            .update({"body": full_extract})
            .eq("section_code", "battlefield")
            .eq("source_url", row.get("source_url"))
            .eq("status", "candidate")
            .execute()
        )
        refreshed += 1
        logging.info(
            "Battlefield source enriched: '%s' (%s -> %s characters).",
            row.get("title", ""),
            len(current_body),
            len(full_extract),
        )
    logging.info("Battlefield source enrichment: %s candidate sources refreshed.", refreshed)
    return refreshed


def is_valid_article(page):
    title = page.get("title", "").strip()
    extract = clean_text(page.get("extract", ""))

    if not title or not extract:
        return False

    if "(disambiguation)" in title.lower():
        return False

    if len(extract) < 250:
        return False

    if extract.lower().startswith("this article is about"):
        return False

    return True




def is_valid_thinker_article(page):
    """Accept a concrete philosophical question, argument, concept or thought experiment."""
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))
    if not title or len(extract) < 250:
        return False

    # Biographical and catalogue-style pages are not suitable as the daily
    # subject, even when the person's name is associated with philosophy.
    if re.search(
        r"\b(philosopher|philosophers|biography|bibliography|"
        r"list of works|life of)\b",
        title,
        re.I,
    ):
        return False

    subject = re.search(
        r"\b(paradox|thought experiment|problem|dilemma|theory|principle|"
        r"argument|ethics|ethical|epistemology|consciousness|free will|justice|"
        r"liberty|knowledge|truth|morality|mind|existentialism|nihilism|stoicism|"
        r"absurdism|determinism|utilitarianism|social contract|categorical imperative|"
        r"veil of ignorance|trolley|ship of theseus|chinese room|brain in a vat|"
        r"experience machine|simulation argument|problem of evil|problem of induction|"
        r"hard problem|personal identity|dualism|materialism|idealism|skepticism|"
        r"scepticism|virtue ethics|natural law|state of nature|original position)\b",
        title,
        re.I,
    )
    philosophical_context = re.search(
        r"\b(philosoph(?:y|ical|er|ers)|ethic(?:s|al)|moral(?:ity)?|"
        r"epistemolog(?:y|ical)|metaphysic(?:s|al)|normative|thought experiment|"
        r"philosophical argument|free will|personal identity|the nature of knowledge)\b",
        extract[:1800],
        re.I,
    )
    return bool(subject and philosophical_context)


def is_valid_battle_article(page):
    """Accept a substantial article about one identifiable historical military event."""
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))
    if not title or len(extract) < 220:
        return False

    normalized_title = re.sub(r"\s+", " ", title.casefold()).strip()
    if normalized_title.startswith((
        "list of ", "military history of ", "history of warfare",
        "campaigns of ", "battles of ", "wars involving ",
    )):
        return False
    if re.search(
        r"\b(book|film|novel|video game|board game|album|song|documentary)\b",
        title, re.I,
    ):
        return False

    # A generic mention of "campaign" or "operation" is not enough:
    # the title itself must identify a named battle, siege, landing,
    # invasion, or named operation.
    named_event = re.search(
        r"^(?:battle of |siege of |operation [A-Z0-9]|"
        r".{2,80} (?:landings?|invasion)|d-day$|normandy landings?$)",
        title, re.I,
    )
    if not named_event:
        return False

    evidence = extract[:2500]
    military_context = re.search(
        r"\b(battle|siege|military campaign|military operation|amphibious landing|"
        r"invasion|offensive|fought|forces landed|allied landings|"
        r"counteroffensive|attacked|defended|captured|retreated|"
        r"troops|arm(?:y|ies)|naval forces)\b",
        evidence, re.I,
    )
    event_context = re.search(
        r"\b(during|between|against|in [A-Z][a-z]+|on [0-9]{1,2} "
        r"[A-Z][a-z]+|[0-9]{4})\b",
        evidence,
    )
    return bool(military_context and event_context)


def is_valid_fundamentals_article(page):
    """Accept one teachable concept with a definitional source extract."""
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))
    if not title or len(extract) < 250:
        return False

    normalized_title = re.sub(r"\s+", " ", title.casefold()).strip()
    if normalized_title.startswith(("list of ", "outline of ", "history of ", "introduction to ")):
        return False
    if normalized_title in {
        "physics", "biology", "chemistry", "mathematics", "economics",
        "psychology", "astronomy", "science", "natural science",
        "social science", "engineering",
    }:
        return False

    # A specific named concept is accepted even when its title does not
    # literally contain generic words such as "theory" or "principle".
    concept = re.search(
        r"\b(law|theory|principle|effect|equation|theorem|force|energy|entropy|"
        r"prime number|pH|oxidation|reduction|natural selection|cell division|"
        r"pythagorean|gravity|evolution|photosynthesis|replication|probability|"
        r"number|bond|inflation|supply|demand|memory|conditioning|tectonics|"
        r"spectrum|mitosis|meiosis|momentum|correlation|black hole|greenhouse effect|"
        r"protein synthesis|working memory|opportunity cost|classical conditioning)\b",
        title, re.I,
    )
    definition = re.search(
        r"\b(is|are|refers to|describes|defined as|the process by which|"
        r"the principle that|states that|is the tendency|is a measure of|"
        r"is the study of|is a quantity that)\b",
        extract[:1600], re.I,
    )
    return bool(concept and definition)


def existing_candidate_reserve(supabase, section_code):
    """Count reusable candidates before issuing new Wikimedia requests; fail open in tests/offline mode."""
    try:
        response = (
            supabase.table("shard_content_items")
            .select("id,image_url,metadata")
            .eq("section_code", section_code)
            .eq("status", "candidate")
            .limit(ITEMS_PER_SECTION)
            .execute()
        )
        rows = response.data or []
        if section_code in {"world_explorer", "battlefield"}:
            rows = [row for row in rows if row.get("image_url")]
        if section_code == "world_explorer":
            rows = [
                row for row in rows
                if (row.get("metadata") or {}).get("world_explorer_type") not in {"life", "exoplanet"}
            ]
        return len(rows)
    except Exception as error:
        logging.warning(
            "%s: a mentett jelöltek ellenőrzése nem érhető el; a gyűjtést engedélyezem: %s",
            section_code, error,
        )
        return 0


def collect_fundamentals(supabase):
    """Search the rotating concept pool until a reserve of fresh candidates exists."""
    existing = existing_candidate_reserve(supabase, "fundamentals")
    if existing >= ITEMS_PER_SECTION:
        logging.info("Fundamentals: %s mentett jelölt újrafelhasználható; Wikipedia-keresés kihagyva.", existing)
        return {"section": "fundamentals", "saved": 0, "available": existing, "skipped": 0, "queries_checked": 0, "successful_queries": 0}
    config = SECTION_CONFIG["fundamentals"]
    queries = config["queries"]
    day_number = date.today().toordinal()
    ordered_queries = queries[day_number % len(queries):] + queries[:day_number % len(queries)]
    collected = 0
    available = 0
    skipped = 0
    checked_queries = 0
    successful_queries = 0
    seen_urls = set()
    errors = []

    for search_query in ordered_queries:
        if available >= ITEMS_PER_SECTION:
            break
        if WIKIMEDIA_BLOCKED:
            logging.warning("Fundamentals fallback stopped: Wikimedia access is blocked.")
            break
        checked_queries += 1
        try:
            pages = fetch_wikipedia_pages(search_query)
            successful_queries += 1
        except WikimediaPolicyBlock:
            raise
        except Exception as error:
            errors.append(f"{search_query}: {error}")
            logging.warning("Fundamentals query failed; trying fallback: %s", error)
            continue

        for page in pages:
            if not is_valid_article(page) or not is_valid_fundamentals_article(page):
                skipped += 1
                continue

            record = build_record("fundamentals", page, search_query)
            source_url = record["source_url"]
            if source_url in seen_urls:
                skipped += 1
                continue
            seen_urls.add(source_url)

            existing = get_existing_content(supabase, source_url)
            if existing:
                if existing.get("status") == "candidate":
                    available += 1
                else:
                    skipped += 1
                continue

            supabase.table("shard_content_items").insert(record).execute()
            collected += 1
            available += 1
            logging.info(
                "Fundamentals: saved '%s' via query '%s' (reserve %s/%s)",
                record["title"], search_query, available, ITEMS_PER_SECTION,
            )
            if available >= ITEMS_PER_SECTION:
                break

    if successful_queries == 0:
        raise RuntimeError(
            "All %s Fundamentals Wikipedia queries failed: %s"
            % (checked_queries, "; ".join(errors))
        )

    logging.info(
        "Fundamentals finished: %s new, %s available candidates, %s skipped, %s queries checked.",
        collected, available, skipped, checked_queries,
    )
    return {
        "section": "fundamentals",
        "saved": collected,
        "available": available,
        "skipped": skipped,
        "queries_checked": checked_queries,
        "successful_queries": successful_queries,
    }


def is_valid_world_explorer_article(page):
    """Accept individually identifiable places with usable map coordinates."""
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))
    if not title or len(extract) < 250:
        return False

    normalized_title = re.sub(r"\s+", " ", title.casefold()).strip()
    # Reject collections, broad subjects and generic designation pages.
    if normalized_title.startswith(("list of ", "category:", "outline of ")):
        return False
    if normalized_title in {
        "geography", "physical geography", "natural environment",
        "natural wonder", "natural wonders", "national parks",
        "mountains", "rivers", "lakes", "islands", "deserts",
        "national historic landmark", "national natural landmark",
        "national historic landmarks", "national natural landmarks",
        "world heritage", "world heritage site", "world heritage sites",
    }:
        return False
    if re.search(r"\b(list of|overview of|geography of|tourism in)\b", normalized_title):
        return False

    coordinates = page.get("coordinates") or []
    if not isinstance(coordinates, list) or not coordinates or not isinstance(coordinates[0], dict):
        return False
    try:
        latitude = float(coordinates[0].get("lat"))
        longitude = float(coordinates[0].get("lon"))
    except (TypeError, ValueError):
        return False
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return False

    # Coordinates plus a substantive, individually named Wikipedia article
    # are sufficient to establish mappability. Do not require English
    # landform keywords: that incorrectly rejects proper names, plural forms,
    # parks, monuments, island groups and places in other languages.
    return True

def get_coordinates(page):
    coordinates = page.get("coordinates", [])

    if not coordinates:
        return None

    first = coordinates[0]

    return {
        "latitude": first.get("lat"),
        "longitude": first.get("lon"),
    }


def backfill_world_explorer_images(supabase):
    """Fill image_url for existing World Explorer records using Wikipedia pageimages."""
    result = (
        supabase.table("shard_content_items")
        .select("id,title,image_url,gallery_images,collected_at")
        .eq("section_code", "world_explorer")
        .eq("status", "candidate")
        .gte("collected_at", (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat())
        .order("collected_at", desc=True)
        .limit(12)
        .execute()
    )
    rows = result.data or []
    if not rows:
        logging.info("World Explorer image backfill: no missing images.")
        return

    updated = 0
    for offset in range(0, len(rows), 50):
        batch = rows[offset:offset + 50]
        titles = [row["title"] for row in batch if row.get("title")]
        if not titles:
            continue

        params = {
            "action": "query",
            "prop": "pageimages",
            "piprop": "thumbnail",
            "pithumbsize": 1600,
            "titles": "|".join(titles),
            "format": "json",
            "formatversion": 2,
        }
        data = wikimedia_get_json(WIKIPEDIA_API, params)
        if "error" in data:
            raise RuntimeError(
                f"Wikipedia image API error: {data['error'].get('info', 'Unknown error')}"
            )

        image_by_title = {
            page.get("title", "").casefold(): (page.get("thumbnail") or {}).get("source")
            for page in data.get("query", {}).get("pages", [])
        }

        for row in batch:
            image_url = image_by_title.get((row.get("title") or "").casefold())
            gallery_images = row.get("gallery_images") or []
            update_data = {}
            if not row.get("image_url") and image_url:
                update_data["image_url"] = image_url
            if len(gallery_images) < 3:
                try:
                    gallery_images = fetch_commons_gallery_images(row["title"])
                    if gallery_images:
                        update_data["gallery_images"] = gallery_images
                except WikimediaPolicyBlock:
                    raise
                except Exception as error:
                    logging.warning(
                        "World Explorer gallery lookup failed for '%s': %s",
                        row["title"], error,
                    )
            if update_data:
                supabase.table("shard_content_items").update(
                    update_data
                ).eq("id", row["id"]).execute()
                updated += 1
                logging.info("World Explorer images backfilled: %s", row["title"])

    logging.info(
        "World Explorer image backfill: %s/%s records updated.",
        updated,
        len(rows),
    )


def backfill_battlefield_images(supabase):
    """Populate lead images for existing Battlefield source records."""
    result = (
        supabase.table("shard_content_items")
        .select("id,title,image_url,collected_at")
        .eq("section_code", "battlefield")
        .eq("status", "candidate")
        .gte("collected_at", (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat())
        .order("collected_at", desc=True)
        .limit(100)
        .execute()
    )
    rows = result.data or []
    if not rows:
        logging.info("Battlefield image backfill: no records found.")
        return

    updated = 0
    for offset in range(0, len(rows), 50):
        batch = rows[offset:offset + 50]
        titles = [row["title"] for row in batch if row.get("title")]
        if not titles:
            continue

        params = {
            "action": "query",
            "prop": "pageimages",
            "piprop": "thumbnail",
            "pithumbsize": 1600,
            "titles": "|".join(titles),
            "format": "json",
            "formatversion": 2,
        }
        data = wikimedia_get_json(WIKIPEDIA_API, params)
        if "error" in data:
            raise RuntimeError(
                f"Wikipedia image API error: {data['error'].get('info', 'Unknown error')}"
            )

        image_by_title = {
            page.get("title", "").casefold(): (page.get("thumbnail") or {}).get("source")
            for page in data.get("query", {}).get("pages", [])
        }

        for row in batch:
            image_url = image_by_title.get((row.get("title") or "").casefold())
            if image_url and not row.get("image_url"):
                supabase.table("shard_content_items").update(
                    {"image_url": image_url}
                ).eq("id", row["id"]).execute()
                updated += 1
                logging.info("Battlefield image backfilled: %s", row["title"])

    logging.info("Battlefield image backfill: %s/%s records updated.", updated, len(rows))


def fetch_commons_gallery_images(place_title):
    """Find up to three additional Wikimedia Commons photographs for a place."""
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": f'"{place_title}"',
        "gsrnamespace": 6,
        "gsrlimit": 12,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1400,
        "format": "json",
        "formatversion": 2,
    }
    data = wikimedia_get_json("https://commons.wikimedia.org/w/api.php", params)
    if "error" in data:
        raise RuntimeError(
            f"Wikimedia Commons API error: {data['error'].get('info', 'Unknown error')}"
        )

    gallery = []
    seen_urls = set()
    for page in data.get("query", {}).get("pages", []):
        image_info = (page.get("imageinfo") or [{}])[0]
        image_url = image_info.get("thumburl") or image_info.get("url")
        if not image_url or image_url in seen_urls:
            continue
        metadata = image_info.get("extmetadata") or {}
        license_name = (metadata.get("LicenseShortName") or {}).get("value", "")
        description_url = image_info.get("descriptionurl", "")
        caption = clean_text(
            page.get("title", "").replace("File:", "").replace("_", " ")
        ) or place_title
        gallery.append({
            "url": image_url,
            "caption": caption,
            "source_url": description_url,
            "license": clean_text(license_name),
        })
        seen_urls.add(image_url)
        if len(gallery) == 3:
            break
    return gallery


def get_existing_content(supabase, source_url):
    result = (
        supabase.table("shard_content_items")
        .select("id,image_url,status")
        .eq("source_url", source_url)
        .limit(1)
        .execute()
    )

    return result.data[0] if result.data else None


def build_record(section_code, page, search_query):
    title = clean_text(page.get("title", ""))
    extract = clean_text(page.get("extract", ""))
    source_url = page.get("fullurl")

    if not source_url:
        source_url = (
            "https://en.wikipedia.org/wiki/"
            + quote(title.replace(" ", "_"))
        )

    summary = extract[:900]

    if len(extract) > 900:
        summary = summary.rsplit(" ", 1)[0] + "..."

    metadata = {
        "collector": "WORLD_SHARDS_M1.3",
        "collector_version": VERSION,
        "source_provider": "Wikipedia",
        "source_language": "en",
        "source_license": "CC BY-SA 4.0",
        "source_license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "attribution_required": True,
        "search_query": search_query,
        "wikipedia_page_id": page.get("pageid"),
        "wikipedia_title": title,
        "coordinates": get_coordinates(page),
        "image_url": (page.get("thumbnail") or {}).get("source"),
        "image_source": "Wikipedia page thumbnail",
    }

    gallery_images = []
    if section_code == "world_explorer":
        try:
            gallery_images = fetch_commons_gallery_images(title)
        except WikimediaPolicyBlock:
            raise
        except Exception as exc:
            # The Commons gallery is optional: ordinary gallery errors must
            # never prevent saving the main Wikipedia article and lead image.
            logging.warning(
                "World Explorer gallery unavailable for '%s'; continuing "
                "without additional images: %s",
                title,
                exc,
            )

    return {
        "section_code": section_code,
        "title": title,
        "summary": summary,
        "body": extract,
        "image_url": (page.get("thumbnail") or {}).get("source") if section_code in ("world_explorer", "battlefield") else None,
        "gallery_images": gallery_images if section_code == "world_explorer" else [],
        "source_name": "Wikipedia",
        "source_url": source_url,
        "source_language": "en",
        "status": "candidate",
        "metadata": metadata,
    }


def collect_section(supabase, section_code):
    if section_code == "fundamentals":
        return collect_fundamentals(supabase)

    existing = existing_candidate_reserve(supabase, section_code)
    if section_code == "battlefield":
        # The collector's normal search uses intro-only extracts. Enrich
        # reusable candidates before the edition builder selects one.
        enrich_battlefield_candidate_sources(supabase)
    if existing >= ITEMS_PER_SECTION:
        logging.info(
            "%s: %s mentett jelölt újrafelhasználható; Wikipedia-keresés kihagyva.",
            section_code, existing,
        )
        return {"section": section_code, "saved": 0, "skipped": 0, "available": existing}

    config = SECTION_CONFIG[section_code]
    daily_query = get_daily_query(section_code)
    # Start with the rotating daily query, then broaden automatically through
    # every configured query until a healthy reserve of candidates exists.
    queries = [daily_query] + [
        query for query in config["queries"] if query != daily_query
    ]

    collected = 0
    available = 0
    skipped = 0
    seen_pages = set()
    attempted_queries = 0

    for search_query in queries:
        if available >= ITEMS_PER_SECTION:
            break
        if WIKIMEDIA_BLOCKED:
            logging.warning(
                "%s fallback search stopped: Wikimedia access is blocked.",
                config["name"],
            )
            break

        attempted_queries += 1
        logging.info(
            "%s: search pass %s/%s: '%s' (reserve %s/%s)",
            config["name"],
            attempted_queries,
            len(queries),
            search_query,
            available,
            ITEMS_PER_SECTION,
        )

        try:
            pages = fetch_wikipedia_pages(search_query)
        except WikimediaPolicyBlock:
            raise
        except Exception as error:
            logging.warning(
                "%s search pass failed; trying the next configured query: %s",
                config["name"],
                error,
            )
            continue

        for page in pages:
            page_id = page.get("pageid") or page.get("fullurl") or page.get("title")
            if page_id in seen_pages:
                continue
            seen_pages.add(page_id)

            if not is_valid_article(page):
                skipped += 1
                continue

            if section_code == "world_explorer" and not is_valid_world_explorer_article(page):
                skipped += 1
                logging.info(
                    "World Explorer: '%s' skipped; not a specific, mappable geographic place.",
                    page.get("title", ""),
                )
                continue

            if section_code == "the_thinker" and not is_valid_thinker_article(page):
                skipped += 1
                logging.info(
                    "The Thinker: '%s' skipped; not a specific philosophical subject.",
                    page.get("title", ""),
                )
                continue

            if section_code == "battlefield" and not is_valid_battle_article(page):
                skipped += 1
                logging.info(
                    "Battlefield: '%s' skipped; not a specific military event.",
                    page.get("title", ""),
                )
                continue

            record = build_record(section_code, page, search_query)

            # These sections require a real image; never weaken this quality rule.
            if section_code in ("world_explorer", "battlefield") and not record.get("image_url"):
                skipped += 1
                logging.info(
                    "%s: '%s' skipped because no usable image is available.",
                    config["name"],
                    record["title"],
                )
                continue

            existing = get_existing_content(supabase, record["source_url"])
            if existing:
                if (
                    section_code in ("world_explorer", "battlefield")
                    and not existing.get("image_url")
                    and record.get("image_url")
                ):
                    supabase.table("shard_content_items").update({
                        "image_url": record["image_url"]
                    }).eq("id", existing["id"]).execute()
                if existing.get("status") == "candidate":
                    available += 1
                else:
                    skipped += 1
                continue

            supabase.table("shard_content_items").insert(record).execute()
            collected += 1
            available += 1
            logging.info(
                "%s: saved '%s' (reserve %s/%s)",
                config["name"],
                record["title"],
                available,
                ITEMS_PER_SECTION,
            )

            if available >= ITEMS_PER_SECTION:
                break

    logging.info(
        "%s finished: %s new, %s available candidates, %s skipped; %s search passes.",
        config["name"],
        collected,
        available,
        skipped,
        attempted_queries,
    )

    return {
        "section": section_code,
        "saved": collected,
        "available": available,
        "skipped": skipped,
        "search_passes": attempted_queries,
    }


def main():
    setup_logging()

    logging.info("WORLD SHARDS M1.3 collector starting.")
    logging.info("Version: %s", VERSION)

    supabase = get_supabase_client()
    edition_date = os.getenv("EDITION_DATE") or date.today().isoformat()
    manifest = edition_manifest(edition_date)
    active_sections = set(manifest["counts"])

    # Backfills are optional maintenance. A Wikimedia denial must not abort
    # independent workflow stages, and must suppress every later Wikimedia call.
    backfills = []
    if manifest["world_explorer_type"] == "destination":
        backfills.append(("World Explorer", backfill_world_explorer_images))
    if "battlefield" in active_sections:
        backfills.append(("Battlefield", backfill_battlefield_images))
    for backfill_name, backfill in backfills:
        if WIKIMEDIA_BLOCKED:
            logging.warning("%s image backfill skipped: Wikimedia access is blocked.", backfill_name)
            continue
        try:
            backfill(supabase)
        except WikimediaPolicyBlock as error:
            logging.warning("%s image backfill skipped: %s", backfill_name, error)
        except Exception as error:
            logging.exception("%s image backfill failed; continuing: %s", backfill_name, error)

    results = []
    errors = []

    for section_code in SECTION_CONFIG:
        if section_code not in active_sections:
            logging.info("%s skipped by %s edition manifest.", section_code, manifest["parity"])
            continue
        if section_code == "world_explorer" and manifest["world_explorer_type"] != "destination":
            logging.info("World Explorer destination collector skipped; selected source is %s.", manifest["world_explorer_type"])
            continue
        if WIKIMEDIA_BLOCKED:
            logging.warning(
                "%s collection skipped: Wikimedia access was denied earlier in this run.",
                section_code,
            )
            continue
        try:
            result = collect_section(supabase, section_code)
            results.append(result)

        except WikimediaPolicyBlock as error:
            logging.warning(
                "%s collection stopped because Wikimedia denied automated access: %s",
                section_code,
                error,
            )
            # All M1.3 sections use Wikimedia. Do not repeat the denied call.
            continue

        except Exception as error:
            logging.exception(
                "%s collector failed: %s",
                section_code,
                error,
            )
            errors.append(section_code)

    total_saved = sum(item["saved"] for item in results)

    logging.info("------------------------------------")
    logging.info("M1.3 COLLECTION SUMMARY")
    logging.info("Total saved: %s", total_saved)

    for result in results:
        logging.info(
            "%s: %s saved, %s skipped",
            result["section"],
            result["saved"],
            result["skipped"],
        )

    if errors:
        logging.error("Failed sections: %s", ", ".join(errors))
        raise SystemExit(1)

    if WIKIMEDIA_BLOCKED:
        logging.warning(
            "WORLD SHARDS M1.3 completed with Wikimedia sections skipped after an access denial. "
            "The workflow may continue, but this run did not collect M1.3 content."
        )
        return

    logging.info("WORLD SHARDS M1.3 completed successfully.")


if __name__ == "__main__":
    main()
