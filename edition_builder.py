
import os
import logging
import math
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from resilient_storage import create_resilient_client
from content_deduplication import load_recently_published, filter_recent_duplicates
from edition_schedule import AGORA_COUNTS, edition_manifest, expected_counts, expected_item_count, logical_section_code
VERSION = "0.1.0"
TIMEZONE = ZoneInfo("Europe/Budapest")

# The date-dependent roster and all section counts come from edition_schedule.py.
AGORA_SECTION_LIMITS = AGORA_COUNTS
AGORA_DB_SECTION_CODE = "research_frontier"
AGORA_EDITOR_NOTES = {
    "agora_hungary": "MAGYAR AGORA",
    "agora_world": "WORLD AGORA",
}
MAX_SAFE_MUSIC_BACKFILL_GAP = 3

def expected_edition_section_counts(edition_date=None):
    return expected_counts(edition_date)


def validate_edition_selection(items, edition_date=None):
    """Count Research Frontier and AGORA as separate logical sections."""
    if edition_date is None:
        for item in items:
            metadata = item.get("metadata") or {}
            if metadata.get("edition_date"):
                edition_date = metadata["edition_date"]
                break
    manifest = edition_manifest(edition_date)
    expected = manifest["counts"]
    agora_expected = manifest["agora_counts"]

    actual = Counter(item.get("section_code") for item in items)
    unexpected = {
        section: count for section, count in actual.items()
        if section not in expected or (
            section != AGORA_DB_SECTION_CODE and count > expected[section]
        )
    }

    research_items = [
        item for item in items
        if item.get("section_code") == AGORA_DB_SECTION_CODE
        and (item.get("metadata") or {}).get("content_type") not in AGORA_COUNTS
    ]
    if len(research_items) > expected.get(AGORA_DB_SECTION_CODE, 0):
        unexpected[AGORA_DB_SECTION_CODE] = len(research_items)

    agora_actual = Counter(
        (item.get("metadata") or {}).get("content_type")
        for item in items
        if item.get("section_code") == AGORA_DB_SECTION_CODE
        and (item.get("metadata") or {}).get("content_type") in AGORA_COUNTS
    )
    for agora_code, count in agora_actual.items():
        if count > agora_expected.get(agora_code, 0):
            unexpected[agora_code] = count

    if unexpected:
        raise RuntimeError("Ismeretlen vagy túl sok napi rovat-elem: %s." % unexpected)

    missing = set()
    for section, count in expected.items():
        if section == AGORA_DB_SECTION_CODE:
            if len(research_items) < count:
                missing.add("research_frontier")
            for agora_code, agora_count in agora_expected.items():
                if agora_actual.get(agora_code, 0) < agora_count:
                    missing.add("agora")
        elif actual.get(section, 0) < count:
            missing.add(logical_section_code(section))

    if len(missing) > 3:
        raise RuntimeError(
            "A napi kiadásban %s hibás/hiányzó rovat van; legfeljebb 3 engedélyezett: %s."
            % (len(missing), sorted(missing))
        )
    logger.info(
        "Dátum-manifest ellenőrzés: %s/%s elem, %s hiányzó logikai rovat.",
        len(items), manifest["planned_item_count"], len(missing)
    )
    return manifest

CONTENT_FIELDS = (
    "id,section_code,title,summary,body,source_name,source_url,image_url,"
    "source_published_at,collected_at,status,relevance_score,metadata"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger("world-shards-edition-builder")


def get_supabase_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)


def is_usable_unsolved_candidate(item):
    """Keep Unsolved focused on one concrete case with an explicit open question."""
    raw_title = str(item.get("title") or "").strip()
    title = " ".join(raw_title.casefold().split())
    metadata = item.get("metadata") or {}
    search_query = str(metadata.get("search_query") or "").casefold()
    if not title:
        return False

    abstract_math_terms = (
        "navier", "millennium prize", "riemann hypothesis", "p vs np",
        "yang-mills", "hodge conjecture", "birch and swinnerton-dyer",
        "existence and smoothness", "existence and mass gap",
        "modern physics", "theory of everything",
    )
    if any(term in title for term in abstract_math_terms):
        return False
    if search_query == "unsolved problems in physics":
        return False

    rejected_titles = {
        "unexplained phenomena", "unidentified flying object",
        "the unexplained files", "unsolved history", "mystery film",
        "mystery fiction", "millennium prize problems",
    }
    # The Zodiac case has already appeared in an earlier WORLD SHARDS issue.
    # Exclude title variants as well as the exact canonical title.
    if any(marker in title for marker in ("zodiac killer", "zodiac murders", "zodiac case")):
        return False
    broad_overview_prefixes = (
        "history of ", "overview of ", "culture of ", "geography of ",
        "politics of ", "economy of ", "timeline of ", "chronology of ",
        "list of ", "index of ", "catalogue of ", "catalog of ",
    )
    if title in rejected_titles or title.startswith(broad_overview_prefixes):
        return False

    source_text = " ".join(
        str(item.get(field) or "") for field in ("summary", "body")
    ).casefold()
    open_question_patterns = (
        r"\bremains? (?:a )?mystery\b",
        r"\bis still a mystery\b",
        r"\bremains? unexplained\b",
        r"\bremains? unsolved\b",
        r"\bthe case remains? unresolved\b",
        r"\b(?:fate|identity|origin|cause|whereabouts) .{0,120} (?:unknown|unclear|unexplained|unresolved)\b",
        r"\bno definitive (?:account|explanation|answer)\b",
        r"\bno accepted explanation\b",
        r"\bno consensus (?:exists|has emerged|has been reached)\b",
        r"\bthe evidence remains inconclusive\b",
        r"\bthe question of .{3,100} remains open\b",
        r"\bhas never been identified\b",
        r"\bdisappeared without a trace\b",
        r"\bdisappeared from radar\b",
        r"\baircraft .{0,80}(?:missing|disappeared)\b",
        r"\bhas never been identified\b",
        r"\bwhat happened to .{3,120}\b",
    )
    if not any(re.search(pattern, source_text, re.IGNORECASE) for pattern in open_question_patterns):
        return False

    title_matches = any(
        term in title for term in (
            "mystery", "disappearance", "missing", "unidentified",
            "unsolved", "vanished", "lost colony",
        )
    )
    title_words = [word.strip(".,:;()[]{}!?") for word in raw_title.split()]
    named_words = [
        word for word in title_words
        if word and word[0].isupper()
        and word.casefold() not in {"the", "a", "an", "of", "and", "in", "on"}
    ]
    return title_matches or len(named_words) >= 2

def get_candidates(supabase, section_code, limit=100, edition_date=None, content_type=None):
    query = (
        supabase.table("shard_content_items")
        .select(CONTENT_FIELDS)
        .eq("section_code", section_code)
    )
    # A CISA record may already be marked selected by an interrupted earlier
    # draft. Reuse it for the same manifest date if it is not already linked
    # to this edition; the generic backfill performs the link-level dedup check.
    if section_code == "cisa_daily_challenge" and edition_date:
        query = query.in_("status", ["candidate", "selected"])
    else:
        query = query.eq("status", "candidate")

    if edition_date:
        metadata_filter = {"edition_date": edition_date}
        if content_type:
            metadata_filter["content_type"] = content_type
        query = query.contains("metadata", metadata_filter)

    # Keep a substantial candidate reserve for every section. The edition
    # selector applies cross-edition deduplication after retrieval, so fetching
    # only the requested item count can leave a section empty when its first
    # candidate was already published.
    if section_code == "music_of_the_day":
        # Music candidates are deliberately date-scoped and the collector
        # publishes a small, curated daily shortlist.
        fetch_limit = limit
    else:
        # Content-type-scoped sections (notably the two AGORA editions and
        # Monster Hunt) still need a reserve: global deduplication runs after
        # retrieval and may reject the highest-ranked candidate.
        fetch_limit = max(limit * 25, 100)
    response = (
        query
        .order("relevance_score", desc=True)
        .order("collected_at", desc=True)
        .limit(fetch_limit)
        .execute()
    )

    items = response.data or []
    if section_code == "unsolved":
        items = [item for item in items if is_usable_unsolved_candidate(item)]
    if section_code == AGORA_DB_SECTION_CODE and content_type is None:
        items = [
            item for item in items
            if (item.get("metadata") or {}).get("content_type") not in AGORA_SECTION_LIMITS
        ]
    return items


def research_topic_keys(item):
    metadata = item.get("metadata") or {}
    synapse_metadata = metadata.get("synapse_metadata") or {}
    values = []
    for field in ("topics", "subjects", "topic_terms"):
        entries = synapse_metadata.get(field) or []
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict):
                value = entry.get("display_name") or entry.get("name") or entry.get("term")
            else:
                value = entry
            if isinstance(value, str) and value.strip():
                key = value.strip().casefold()
                if key not in values:
                    values.append(key)
    return values


def research_quality_score(item):
    """Combine editorial readiness with normalized scholarly-quality signals when available."""
    metadata = item.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    synapse = metadata.get("synapse_metadata") or {}
    if not isinstance(synapse, dict):
        synapse = {}

    for source in (metadata, synapse):
        if source.get("is_retracted") is True or source.get("is_paratext") is True:
            return -1000.0

    score = float(item.get("relevance_score") or 0)
    score += research_editorial_interest_score(item)
    fwci = synapse.get("fwci", metadata.get("fwci"))
    try:
        if fwci is not None:
            score += min(12.0, max(0.0, float(fwci)) * 3.0)
    except (TypeError, ValueError):
        pass

    percentile = synapse.get(
        "citation_normalized_percentile",
        metadata.get("citation_normalized_percentile"),
    )
    if isinstance(percentile, dict):
        percentile_value = percentile.get("value")
        if percentile.get("is_in_top_1_percent") is True:
            score += 10.0
        elif percentile.get("is_in_top_10_percent") is True:
            score += 5.0
    else:
        percentile_value = percentile
    try:
        if percentile_value is not None:
            score += min(12.0, max(0.0, float(percentile_value)) * 0.12)
    except (TypeError, ValueError):
        pass

    cited_by = synapse.get("cited_by_count", metadata.get("cited_by_count"))
    year = metadata.get("publication_year") or synapse.get("publication_year")
    try:
        if cited_by is not None:
            current_year = datetime.now(TIMEZONE).year
            age = max(1, current_year - int(year)) if year else 1
            score += min(8.0, math.log1p(max(0.0, float(cited_by)) / age) * 2.0)
    except (TypeError, ValueError):
        pass

    quartile = str(
        synapse.get("journal_quartile")
        or metadata.get("journal_quartile")
        or synapse.get("sjr_quartile")
        or metadata.get("sjr_quartile")
        or ""
    ).strip().upper()
    score += {"Q1": 8.0, "Q2": 4.0, "Q3": 1.0}.get(quartile, 0.0)
    return score


def research_editorial_interest_score(item):
    """Give a modest boost to papers with clear discoveries and broad reader relevance."""
    title = str(item.get("title") or "").casefold()
    abstract = str(item.get("summary") or "").casefold()
    text = f"{title} {abstract}"

    novelty_signals = (
        "new evidence", "first evidence", "for the first time",
        "previously unknown", "unprecedented", "unexpected",
        "we discover", "we discovered", "we reveal", "we demonstrate",
        "we report", "challenges the", "contrary to", "novel approach",
    )
    result_signals = (
        "our results show", "results demonstrate", "we find that",
        "we found that", "we show that", "our findings",
        "the results indicate", "we observed",
    )
    broad_interest_topics = (
        "climate change", "global warming", "human health", "public health",
        "cancer", "biodiversity", "renewable energy", "artificial intelligence",
        "machine learning", "quantum", "space", "planetary", "ocean",
        "pandemic", "archaeological", "ancient dna", "neuroscience",
        "ecosystem", "food security", "water scarcity",
    )

    novelty = sum(1 for phrase in novelty_signals if phrase in text)
    results = sum(1 for phrase in result_signals if phrase in text)
    relevance = sum(1 for phrase in broad_interest_topics if phrase in text)

    # These are editorial tie-breakers, not substitutes for scholarly quality.
    return min(10, novelty * 2) + min(6, results * 2) + min(10, relevance * 2)


def is_likely_english_research_publication(item):
    """Reject explicit non-English metadata and clearly non-English publication titles."""
    metadata = item.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    source_metadata = metadata.get("source_metadata") or {}
    if not isinstance(source_metadata, dict):
        source_metadata = {}
    openalex = source_metadata.get("openalex") or {}
    if not isinstance(openalex, dict):
        openalex = {}

    language = (
        metadata.get("language")
        or metadata.get("publication_language")
        or metadata.get("openalex_language")
        or openalex.get("language")
    )
    if language:
        normalized = str(language).strip().lower()
        if normalized not in {"en", "eng", "english"}:
            return False

    title_words = re.findall(r"[a-z]+", str(item.get("title") or "").casefold())
    if len(title_words) < 5:
        return True

    non_english_markers = {
        "indonesian": {"dan", "terhadap", "pada", "melalui", "dengan", "untuk", "dari", "yang", "dalam", "kerja", "pengaruh", "kepemimpinan"},
        "portuguese": {"uma", "um", "para", "com", "dos", "das", "não", "sobre", "ensino", "médio", "filosofia"},
        "spanish": {"para", "con", "del", "los", "las", "una", "uno", "sobre", "mediante"},
        "french": {"pour", "avec", "dans", "une", "des", "les", "sur", "étude"},
        "german": {"und", "der", "die", "das", "für", "mit", "einer", "eines", "über"},
    }
    words = set(title_words)
    if any(len(words.intersection(markers)) >= 3 for markers in non_english_markers.values()):
        return False
    return True


def choose_research_candidates(candidates, limit=3):
    """Choose the strongest English-language papers, balancing quality and topic diversity."""
    remaining = [
        item for item in candidates
        if is_likely_english_research_publication(item)
    ]
    chosen = []
    topic_counts = Counter()
    while remaining and len(chosen) < limit:
        def selection_key(item):
            topics = research_topic_keys(item)
            quality = research_quality_score(item)
            primary_count = topic_counts[topics[0]] if topics else 0
            return (quality - primary_count * 12, quality, float(item.get("relevance_score") or 0))
        best = max(remaining, key=selection_key)
        remaining.remove(best)
        chosen.append(best)
        for topic in research_topic_keys(best):
            topic_counts[topic] += 1
    return chosen


def get_recent_art_history(supabase, limit=30):
    """Read recent selected artists and styles to keep the daily art varied."""
    try:
        response = (
            supabase.table("shard_content_items")
            .select("metadata,collected_at")
            .eq("section_code", "art_of_the_day")
            .eq("status", "selected")
            .order("collected_at", desc=True)
            .limit(limit)
            .execute()
        )
        styles = []
        artists = []
        for item in response.data or []:
            metadata = item.get("metadata") or {}
            if not isinstance(metadata, dict):
                continue
            if metadata.get("style_title") or metadata.get("classification_title"):
                styles.append(metadata.get("style_title") or metadata.get("classification_title"))
            if metadata.get("artist"):
                artists.append(metadata["artist"])
        return styles, artists
    except Exception as error:
        logger.warning("Art of the Day history unavailable; using candidate ranking: %s", error)
        return [], []


def choose_art_candidate(candidates, recent_styles=(), recent_artists=()):
    """Balance museum metadata quality with variety in recent artists and styles."""
    style_counts = Counter(
        str(value).strip().casefold() for value in recent_styles if value
    )
    artist_counts = Counter(
        str(value).strip().casefold() for value in recent_artists if value
    )
    ranked = []
    for index, item in enumerate(candidates):
        metadata = item.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        style = str(metadata.get("style_title") or metadata.get("classification_title") or "").strip().casefold()
        artist = str(metadata.get("artist") or "").strip().casefold()
        quality = float(item.get("relevance_score") or metadata.get("quality_score") or 0)
        adjusted = quality - (12 * style_counts[style]) - (18 * artist_counts[artist])
        ranked.append((adjusted, quality, -index, item))
    return max(ranked, key=lambda row: row[:3])[3] if ranked else None


def choose_joke_candidate(candidates, recent_categories=()):
    """Choose the candidate from the least recently represented category."""
    recent_counts = Counter(
        str(category).strip().casefold()
        for category in recent_categories
        if category
    )
    joke_candidates = []
    for item in candidates:
        metadata = item.get("metadata") or {}
        if not isinstance(metadata, dict) or metadata.get("joke_id") is None:
            continue
        category = str(metadata.get("category") or "Any").strip().casefold()
        joke_candidates.append((recent_counts[category], item))

    if not joke_candidates:
        return None
    # Candidate order already reflects relevance and collection recency;
    # stable sorting preserves that order when category history is tied.
    return min(joke_candidates, key=lambda pair: pair[0])[1]


def get_recent_joke_categories(supabase, limit=30):
    """Read recent selected JokeAPI categories; history is advisory only."""
    try:
        response = (
            supabase.table("shard_content_items")
            .select("metadata,collected_at")
            .eq("section_code", "closing")
            .eq("status", "selected")
            .order("collected_at", desc=True)
            .limit(limit)
            .execute()
        )
        categories = []
        for item in response.data or []:
            metadata = item.get("metadata") or {}
            if isinstance(metadata, dict) and metadata.get("joke_id") is not None:
                categories.append(metadata.get("category") or "Any")
        return categories
    except Exception as error:
        logger.warning("Joke category history unavailable; using candidate order: %s", error)
        return []


def select_closing_items(supabase, edition_date=None, closing_type=None, recent_history=None):
    """Select exactly one date-specific comic or joke, never both."""
    manifest = edition_manifest(edition_date)
    edition_date = manifest["edition_date"]
    closing_type = closing_type or manifest["closing_type"]
    candidates = get_candidates(supabase, "closing", limit=500 if closing_type == "comic" else 100)
    if recent_history is not None:
        candidates, duplicates = filter_recent_duplicates(candidates, recent_history)
        for item in duplicates:
            logger.info("365 napos globális duplikáció kizárva (closing): %s", item.get("title"))
    if closing_type == "comic":
        eligible = [
            item for item in candidates
            if (item.get("metadata") or {}).get("comic_number") is not None
            or str(item.get("source_name") or "").casefold() == "xkcd"
        ]
        if not eligible:
            logger.warning("A páros napi kiadáshoz nem érhető el új xkcd képregény.")
            return []
        return [max(eligible, key=lambda item: int((item.get("metadata") or {}).get("comic_number") or 0))]
    eligible = [
        item for item in candidates
        if (item.get("metadata") or {}).get("joke_id") is not None
        or str(item.get("source_name") or "").casefold() == "jokeapi"
    ]
    chosen = choose_joke_candidate(eligible, get_recent_joke_categories(supabase))
    return [chosen] if chosen else []


def select_edition_items(supabase, edition_date):
    manifest = edition_manifest(edition_date)
    limits = manifest["counts"]
    selected_items = []
    recent_history = load_recently_published(supabase)
    logger.info(
        "Dátumhoz kötött kiadási manifest: %s (%s nap, %s elem).",
        manifest["edition_date"], manifest["parity"], manifest["planned_item_count"],
    )

    for content_type, limit in AGORA_SECTION_LIMITS.items():
        candidates = get_candidates(
            supabase, AGORA_DB_SECTION_CODE, limit=limit,
            edition_date=edition_date, content_type=content_type,
        )
        candidates, duplicates = filter_recent_duplicates(candidates, recent_history)
        for item in duplicates:
            logger.info("365 napos globális duplikáció kizárva (%s): %s", content_type, item.get("title"))
        chosen = candidates[:limit]
        selected_items.extend(chosen)
        recent_history.extend(chosen)

    for section_code, limit in limits.items():
        if section_code in {"closing", "editorial_oracle"}:
            continue
        scoped_date = edition_date if section_code in {
            "music_of_the_day", "monster_hunt", "vs", "captain_bridge", "team_up",
            "language_of_the_day", "cisa_daily_challenge", "editorial_oracle",
        } else None
        if section_code == "world_explorer" and manifest["world_explorer_type"] != "destination":
            scoped_date = edition_date
        candidates = get_candidates(
            supabase, section_code,
            limit=25 if section_code == "research_frontier" else limit,
            edition_date=scoped_date,
            content_type=section_code if section_code in {"monster_hunt", "team_up"} else None,
        )
        candidates, duplicates = filter_recent_duplicates(candidates, recent_history)
        for item in duplicates:
            logger.info("365 napos globális duplikáció kizárva (%s): %s", section_code, item.get("title"))

        if section_code == "world_explorer":
            selected_type = manifest["world_explorer_type"]
            if selected_type == "destination":
                chosen = [
                    item for item in candidates
                    if (item.get("metadata") or {}).get("world_explorer_type") not in {"life", "exoplanet"}
                ][:1]
            else:
                chosen = [
                    item for item in candidates
                    if (item.get("metadata") or {}).get("world_explorer_type") == selected_type
                    and (item.get("metadata") or {}).get("edition_date") == edition_date
                ][:1]
        elif section_code == "art_of_the_day":
            recent_styles, recent_artists = get_recent_art_history(supabase)
            art_choice = choose_art_candidate(candidates, recent_styles, recent_artists)
            chosen = [art_choice] if art_choice else []
        elif section_code == "research_frontier":
            chosen = choose_research_candidates(candidates, limit=limit)
        else:
            chosen = candidates[:limit]
        selected_items.extend(chosen)
        recent_history.extend(chosen)
        logger.info("%s: %s / %s tartalom kiválasztva.", section_code, len(chosen), limit)

    closing = select_closing_items(
        supabase, edition_date, manifest["closing_type"], recent_history=recent_history
    )
    selected_items.extend(closing)
    oracle_candidates = get_candidates(
        supabase, "editorial_oracle", limit=1, edition_date=edition_date
    )
    oracle_candidates, oracle_duplicates = filter_recent_duplicates(oracle_candidates, recent_history)
    for item in oracle_duplicates:
        logger.info("365 napos globális duplikáció kizárva (editorial_oracle): %s", item.get("title"))
    selected_items.extend(oracle_candidates[:1])
    validate_edition_selection(selected_items, edition_date)
    return selected_items


def get_existing_edition(supabase, edition_date):
    response = (
        supabase.table("shard_editions")
        .select("id,status,metadata,edition_date")
        .eq("edition_date", edition_date)
        .limit(1)
        .execute()
    )

    if response.data:
        return response.data[0]

    return None


def add_music_to_existing_edition(supabase, edition, edition_date):
    """
    Egyszeri, idempotens visszatöltés: a meglévő draft kiadványhoz
    hozzáadja a mai Music of the Day rekordot a záróelemek elé.
    """
    edition_id = edition["id"]

    response = (
        supabase.table("shard_edition_items")
        .select("id,section_code,position,content_item_id,editor_note")
        .eq("edition_id", edition_id)
        .order("position")
        .execute()
    )
    existing_items = response.data or []

    music_links = [
        item for item in existing_items
        if item.get("section_code") == "music_of_the_day"
    ]

    if music_links:
        logger.info("A mai kiadványban már szerepel a Music of the Day.")
        return

    if edition.get("status") != "draft":
        raise RuntimeError(
            "A mai kiadvány nem draft státuszú; automatikus módosítás leállítva."
        )

    manifest = edition_manifest(edition_date)
    expected_total = manifest["planned_item_count"]
    minimum_safe_count = max(0, expected_total - MAX_SAFE_MUSIC_BACKFILL_GAP)
    if not minimum_safe_count <= len(existing_items) < expected_total:
        raise RuntimeError(
            f"A meglévő kiadvány {len(existing_items)} elemet tartalmaz; "
            f"a manifest szerinti biztonságos zenei visszatöltéshez "
            f"{minimum_safe_count}–{expected_total - 1} elem szükséges."
        )

    closing_items = [
        item for item in existing_items
        if item.get("section_code") == "closing"
    ]
    if len(closing_items) != manifest["counts"].get("closing", 0):
        raise RuntimeError(
            "A két záróelem nem azonosítható egyértelműen; "
            "a kiadványt nem módosítottam."
        )

    music_candidates = get_candidates(
        supabase,
        "music_of_the_day",
        limit=10,
        edition_date=edition_date,
    )
    if not music_candidates:
        raise RuntimeError(
            "Nem található mai Music of the Day jelölt; a kiadvány változatlan maradt."
        )

    music_item = music_candidates[0]
    insert_position = min(item["position"] for item in closing_items)

    # A pozíciókat hátulról előre toljuk, így nem ütköznek a még
    # el nem mozdított rekordokkal akkor sem, ha egyedi pozíciókorlát van.
    shifted = []
    try:
        for item in sorted(
            [row for row in existing_items if row["position"] >= insert_position],
            key=lambda row: row["position"],
            reverse=True,
        ):
            new_position = item["position"] + 1
            (
                supabase.table("shard_edition_items")
                .update({"position": new_position})
                .eq("id", item["id"])
                .execute()
            )
            shifted.append((item["id"], item["position"]))

        (
            supabase.table("shard_edition_items")
            .insert({
                "edition_id": edition_id,
                "content_item_id": music_item["id"],
                "section_code": "music_of_the_day",
                "position": insert_position,
                "editor_note": "A napi kiadvány utólagos, automatikus kiegészítése.",
                "processing_status": "pending",
            })
            .execute()
        )
    except Exception:
        # Hiba esetén visszaállítjuk az eltolásokat, ha az új rekord
        # még nem került be.
        check = (
            supabase.table("shard_edition_items")
            .select("id")
            .eq("edition_id", edition_id)
            .eq("content_item_id", music_item["id"])
            .limit(1)
            .execute()
        )
        if not check.data:
            for item_id, old_position in sorted(
                shifted, key=lambda pair: pair[1]
            ):
                (
                    supabase.table("shard_edition_items")
                    .update({"position": old_position})
                    .eq("id", item_id)
                    .execute()
                )
        raise

    (
        supabase.table("shard_content_items")
        .update({"status": "selected"})
        .eq("id", music_item["id"])
        .execute()
    )

    metadata = edition.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    metadata.update({
        "planned_item_count": expected_total,
        "edition_manifest": manifest,
        "music_backfill": True,
    })
    (
        supabase.table("shard_editions")
        .update({"metadata": metadata})
        .eq("id", edition_id)
        .execute()
    )

    logger.info(
        "Music of the Day hozzáadva a mai kiadványhoz: %s (pozíció: %s).",
        music_item.get("title"),
        insert_position,
    )


def add_agora_to_existing_edition(supabase, edition, edition_date):
    """Idempotently append the two AGORA sections to today's existing edition."""
    edition_id = edition["id"]
    existing_response = (
        supabase.table("shard_edition_items")
        .select("id,section_code,position,content_item_id,editor_note")
        .eq("edition_id", edition_id)
        .order("position")
        .execute()
    )
    existing_items = existing_response.data or []

    manifest = edition_manifest(edition_date)
    expected_total = manifest["planned_item_count"]
    present_types = {item.get("editor_note") for item in existing_items}
    missing = []
    for content_type in AGORA_SECTION_LIMITS:
        editor_note = AGORA_EDITOR_NOTES[content_type]
        if editor_note in present_types:
            continue
        candidates = get_candidates(
            supabase,
            AGORA_DB_SECTION_CODE,
            limit=1,
            edition_date=edition_date,
            content_type=content_type,
        )
        if not candidates:
            logger.warning("Hiányzik a(z) %s napi AGORA-tartalma; részleges kiadás készül.", content_type)
            continue
        missing.append((content_type, candidates[0]))

    if not missing:
        logger.info("Mindkét AGORA-rovat már szerepel a meglévő kiadványban.")
        return

    if edition.get("status") not in {"draft", "published"}:
        raise RuntimeError("AGORA csak draft vagy published kiadványhoz illeszthető.")

    # Keep the two AGORA blocks together at the very beginning. If one
    # already exists, insert the missing block directly before/after it in the
    # canonical Hungarian -> international order.
    desired_notes = [AGORA_EDITOR_NOTES[key] for key in AGORA_SECTION_LIMITS]
    existing_agora = sorted(
        [
            item for item in existing_items
            if item.get("editor_note") in desired_notes
        ],
        key=lambda item: item["position"],
    )
    missing_note = AGORA_EDITOR_NOTES[missing[0][0]]
    desired_index = desired_notes.index(missing_note)
    later_existing = [
        item for item in existing_agora
        if desired_notes.index(item["editor_note"]) > desired_index
    ]
    if later_existing:
        insert_position = min(item["position"] for item in later_existing)
    elif existing_agora:
        insert_position = max(item["position"] for item in existing_agora) + 1
    else:
        insert_position = min(
            (item["position"] for item in existing_items),
            default=1,
        )
    shifted = []
    try:
        for item in sorted(
            [row for row in existing_items if row["position"] >= insert_position],
            key=lambda row: row["position"],
            reverse=True,
        ):
            new_position = item["position"] + len(missing)
            supabase.table("shard_edition_items").update(
                {"position": new_position}
            ).eq("id", item["id"]).execute()
            shifted.append((item["id"], item["position"]))

        links = []
        for offset, (content_type, content) in enumerate(missing):
            links.append({
                "edition_id": edition_id,
                "content_item_id": content["id"],
                "section_code": AGORA_DB_SECTION_CODE,
                "position": insert_position + offset,
                "editor_note": AGORA_EDITOR_NOTES[content_type],
                "processing_status": "pending",
            })
        response = supabase.table("shard_edition_items").insert(links).execute()
        if len(response.data or []) != len(links):
            raise RuntimeError("Nem minden AGORA-rovat került a kiadványhoz.")
    except Exception:
        inserted_ids = [
            row.get("id") for row in (response.data or [])
        ] if "response" in locals() else []
        if inserted_ids:
            supabase.table("shard_edition_items").delete().in_("id", inserted_ids).execute()
        for item_id, old_position in sorted(shifted, key=lambda pair: pair[1]):
            supabase.table("shard_edition_items").update(
                {"position": old_position}
            ).eq("id", item_id).execute()
        raise

    content_ids = [content["id"] for _, content in missing]
    supabase.table("shard_content_items").update(
        {"status": "selected"}
    ).in_("id", content_ids).execute()

    metadata = edition.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    metadata.update({
        "planned_item_count": expected_total,
        "edition_manifest": manifest,
        "agora_backfilled": True,
    })
    supabase.table("shard_editions").update(
        {"metadata": metadata}
    ).eq("id", edition_id).execute()
    logger.info(
        "AGORA hozzáadva a meglévő kiadványhoz: %s rovat.",
        len(missing),
    )


def add_research_to_existing_edition(supabase, edition):
    """Keep an existing draft aligned with the three-paper Research Frontier limit."""
    if edition.get("status") != "draft":
        raise RuntimeError("Research Frontier csak draft kiadványhoz egészíthető ki.")

    response = (
        supabase.table("shard_edition_items")
        .select("id,section_code,position,content_item_id,editor_note")
        .eq("edition_id", edition["id"])
        .order("position")
        .execute()
    )
    existing_items = response.data or []
    existing_research = [
        item for item in existing_items
        if item.get("section_code") == "research_frontier"
        and item.get("editor_note") not in AGORA_EDITOR_NOTES.values()
    ]
    manifest = (edition.get("metadata") or {}).get("edition_manifest")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("counts"), dict):
        raise RuntimeError("A draftból hiányzik a kanonikus manifest-pillanatkép; Research Frontier nem módosítható.")
    research_limit = int(manifest["counts"].get("research_frontier", 0))
    if len(existing_research) > research_limit:
        existing_ids = [
            item.get("content_item_id")
            for item in existing_research
            if item.get("content_item_id")
        ]
        content_response = (
            supabase.table("shard_content_items")
            .select(CONTENT_FIELDS)
            .in_("id", existing_ids)
            .execute()
        )
        content_by_id = {
            item["id"]: item for item in (content_response.data or [])
        }
        ranked_existing = [
            content_by_id[item["content_item_id"]]
            for item in existing_research
            if item.get("content_item_id") in content_by_id
        ]
        if len(ranked_existing) < research_limit:
            raise RuntimeError(
                "A meglévő draft Research Frontier rekordjai nem tölthetők be; "
                "a kiadványt biztonsági okból nem módosítottam."
            )
        keep_ids = {
            item["id"]
            for item in choose_research_candidates(ranked_existing, limit=research_limit)
        }
        remove_links = [
            item for item in existing_research
            if item.get("content_item_id") not in keep_ids
        ]
        remove_link_ids = [item["id"] for item in remove_links if item.get("id")]
        removed_content_ids = [
            item["content_item_id"]
            for item in remove_links
            if item.get("content_item_id")
        ]
        if remove_link_ids:
            supabase.table("shard_edition_items").delete().in_("id", remove_link_ids).execute()
        if removed_content_ids:
            supabase.table("shard_content_items").update(
                {"status": "candidate"}
            ).in_("id", removed_content_ids).execute()
        existing_items = [
            item for item in existing_items
            if item.get("id") not in set(remove_link_ids)
        ]
        existing_research = [
            item for item in existing_research
            if item.get("content_item_id") in keep_ids
        ]
        metadata = edition.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        metadata["planned_item_count"] = int(manifest.get("planned_item_count") or len(existing_items))
        metadata["edition_manifest"] = manifest
        supabase.table("shard_editions").update(
            {"metadata": metadata}
        ).eq("id", edition["id"]).execute()
        logger.info(
            "A meglévő draftból %s gyengébb Research Frontier rekord kikerült; "
            "a 3 legjobb maradt.",
            len(remove_links),
        )

    if len(existing_research) == research_limit:
        logger.info("A draft Research Frontier rovata már három publikációt tartalmaz.")
        return

    missing_count = research_limit - len(existing_research)
    existing_ids = {
        item.get("content_item_id") for item in existing_items
        if item.get("content_item_id")
    }
    candidates = [
        item for item in get_candidates(supabase, "research_frontier", limit=25)
        if item.get("id") not in existing_ids
        and (item.get("metadata") or {}).get("content_type") not in AGORA_SECTION_LIMITS
    ]
    chosen = choose_research_candidates(candidates, limit=missing_count)
    if len(chosen) != missing_count:
        raise RuntimeError(
            f"A draft kiegészítéséhez {missing_count} további SYNAPSE-publikáció szükséges, "
            f"de csak {len(chosen)} választható ki. A kiadvány változatlan maradt."
        )

    if existing_research:
        insert_position = max(item["position"] for item in existing_research) + 1
    else:
        agora_positions = [
            item["position"] for item in existing_items
            if item.get("editor_note") in AGORA_EDITOR_NOTES.values()
        ]
        insert_position = max(agora_positions, default=0) + 1

    shifted = []
    try:
        for item in sorted(
            [row for row in existing_items if row["position"] >= insert_position],
            key=lambda row: row["position"],
            reverse=True,
        ):
            supabase.table("shard_edition_items").update(
                {"position": item["position"] + len(chosen)}
            ).eq("id", item["id"]).execute()
            shifted.append((item["id"], item["position"]))

        links = [{
            "edition_id": edition["id"],
            "content_item_id": item["id"],
            "section_code": "research_frontier",
            "position": insert_position + offset,
            "editor_note": "SYNAPSE – Research Frontier kiegészítés",
            "processing_status": "pending",
        } for offset, item in enumerate(chosen)]
        inserted = supabase.table("shard_edition_items").insert(links).execute()
        if len(inserted.data or []) != len(links):
            raise RuntimeError("Nem minden új Research Frontier-publikáció került a draftba.")
    except Exception:
        inserted_ids = [
            row.get("id") for row in (inserted.data or [])
        ] if "inserted" in locals() else []
        if inserted_ids:
            supabase.table("shard_edition_items").delete().in_("id", inserted_ids).execute()
        for item_id, old_position in sorted(shifted, key=lambda pair: pair[1]):
            supabase.table("shard_edition_items").update(
                {"position": old_position}
            ).eq("id", item_id).execute()
        raise

    supabase.table("shard_content_items").update(
        {"status": "selected"}
    ).in_("id", [item["id"] for item in chosen]).execute()

    metadata = edition.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    metadata.update({
        "planned_item_count": int(manifest.get("planned_item_count") or len(existing_items) + len(chosen)),
        "edition_manifest": manifest,
        "research_frontier_backfill": True,
    })
    supabase.table("shard_editions").update(
        {"metadata": metadata}
    ).eq("id", edition["id"]).execute()
    logger.info("A Research Frontier draft kiegészült %s publikációval.", len(chosen))



def add_fiction_sections_to_existing_edition(supabase, edition, edition_date):
    """Idempotently add VS. and the manifest-selected three-day section to an existing draft."""
    edition_id = edition["id"]
    manifest = edition_manifest(edition_date)
    expected_total = manifest["planned_item_count"]
    rows = (supabase.table("shard_edition_items").select("id,section_code,position,content_item_id")
        .eq("edition_id", edition_id).order("position").execute().data or [])
    present = {row.get("section_code") for row in rows}
    missing = []
    for code in ("vs", manifest["three_day_section"]):
        if code in present:
            continue
        candidates = get_candidates(supabase, code, limit=1, edition_date=edition_date)
        if not candidates:
            logger.warning("A mai %s tartalom hiányzik; részleges kiadás készül.", code)
            continue
        missing.append((code, candidates[0]))
    if not missing:
        logger.info("A két új rovat már szerepel a draftban.")
        return
    if edition.get("status") != "draft":
        raise RuntimeError("A két új rovat csak draft kiadáshoz illeszthető.")
    closing = [row["position"] for row in rows if row.get("section_code") == "closing"]
    oracle = [row["position"] for row in rows if row.get("section_code") == "editorial_oracle"]
    insert_at = min(closing) if closing else min(oracle) if oracle else max((row["position"] for row in rows), default=0) + 1
    shifted, inserted_ids = [], []
    try:
        for row in sorted([x for x in rows if x["position"] >= insert_at], key=lambda x:x["position"], reverse=True):
            supabase.table("shard_edition_items").update({"position":row["position"]+len(missing)}).eq("id",row["id"]).execute()
            shifted.append((row["id"],row["position"]))
        links = [{"edition_id":edition_id,"content_item_id":item["id"],"section_code":code,
                  "position":insert_at+i,"editor_note":"Automatikusan kiválasztva.","processing_status":"pending"}
                 for i,(code,item) in enumerate(missing)]
        inserted = supabase.table("shard_edition_items").insert(links).execute()
        inserted_ids = [x.get("id") for x in (inserted.data or []) if x.get("id")]
        if len(inserted.data or []) != len(links):
            raise RuntimeError("Nem mindkét új rovat került a kiadványhoz.")
    except Exception:
        if inserted_ids:
            supabase.table("shard_edition_items").delete().in_("id",inserted_ids).execute()
        for row_id,old_pos in sorted(shifted,key=lambda x:x[1]):
            supabase.table("shard_edition_items").update({"position":old_pos}).eq("id",row_id).execute()
        raise
    ids = [item["id"] for _,item in missing]
    supabase.table("shard_content_items").update({"status":"selected"}).in_("id",ids).execute()
    metadata = edition.get("metadata") or {}
    if not isinstance(metadata,dict): metadata = {}
    metadata.update({"planned_item_count":expected_total,"edition_manifest":manifest,"fiction_sections_backfilled":True})
    supabase.table("shard_editions").update({"metadata":metadata}).eq("id",edition_id).execute()
    logger.info("VS. és a dátum-manifest szerinti háromnapos rovat hozzáadva a meglévő draft kiadáshoz.")


def add_missing_required_sections_to_existing_edition(supabase, edition, edition_date):
    """Backfill every missing section in an existing draft without replacing completed items."""
    if edition.get("status") != "draft":
        raise RuntimeError("A teljes rovat-visszatöltés csak draft kiadáson végezhető.")

    rows = (
        supabase.table("shard_edition_items")
        .select("id,content_item_id,section_code,position,editor_note")
        .eq("edition_id", edition["id"])
        .order("position")
        .execute()
        .data or []
    )
    existing_ids = {
        row.get("content_item_id") for row in rows if row.get("content_item_id")
    }
    existing_content = []
    if existing_ids:
        response = (
            supabase.table("shard_content_items")
            .select("id,metadata")
            .in_("id", list(existing_ids))
            .execute()
        )
        existing_content = response.data or []
    metadata_by_id = {
        str(item.get("id")): item.get("metadata") or {}
        for item in existing_content
    }
    normalized_existing = [
        {
            "section_code": row.get("section_code"),
            "editor_note": row.get("editor_note"),
            "metadata": metadata_by_id.get(str(row.get("content_item_id")), {}),
        }
        for row in rows
    ]

    manifest = edition_manifest(edition_date)
    expected_total = manifest["planned_item_count"]
    section_limits = manifest["counts"]
    agora_limits = manifest["agora_counts"]

    if len(rows) == expected_total:
        validate_edition_selection(normalized_existing, edition_date)
        return

    candidates = select_edition_items(supabase, edition_date)
    counts = Counter(row.get("section_code") for row in rows)
    notes = Counter(row.get("editor_note") for row in rows)
    regular_research_count = (
        counts.get("research_frontier", 0)
        - notes.get(AGORA_EDITOR_NOTES["agora_hungary"], 0)
        - notes.get(AGORA_EDITOR_NOTES["agora_world"], 0)
    )
    world_types = set()
    closing_has_comic = False
    closing_has_joke = False
    for row in rows:
        metadata = metadata_by_id.get(str(row.get("content_item_id")), {})
        if row.get("section_code") == "world_explorer":
            world_type = metadata.get("world_explorer_type")
            world_types.add(world_type if world_type in {"life", "exoplanet"} else "destination")
        elif row.get("section_code") == "closing":
            closing_has_comic = closing_has_comic or metadata.get("comic_number") is not None
            closing_has_joke = closing_has_joke or metadata.get("joke_id") is not None

    additions = []
    for item in candidates:
        item_id = item.get("id")
        if not item_id or item_id in existing_ids:
            continue
        section = item.get("section_code")
        metadata = item.get("metadata") or {}
        content_type = metadata.get("content_type")

        if section == AGORA_DB_SECTION_CODE and content_type in AGORA_SECTION_LIMITS:
            note = AGORA_EDITOR_NOTES[content_type]
            if notes.get(note, 0) >= int(agora_limits.get(content_type, 0)):
                continue
            notes[note] += 1
        elif section == "research_frontier":
            if regular_research_count >= int(section_limits.get("research_frontier", 0)):
                continue
            regular_research_count += 1
        elif section == "world_explorer":
            world_type = metadata.get("world_explorer_type")
            world_type = world_type if world_type in {"life", "exoplanet"} else "destination"
            if world_type in world_types:
                continue
            world_types.add(world_type)
        elif section == "closing":
            if metadata.get("comic_number") is not None and closing_has_comic:
                continue
            if metadata.get("joke_id") is not None and closing_has_joke:
                continue
            if counts.get(section, 0) >= int(section_limits.get("closing", 0)):
                continue
            closing_has_comic = closing_has_comic or metadata.get("comic_number") is not None
            closing_has_joke = closing_has_joke or metadata.get("joke_id") is not None
        else:
            limit = int(section_limits.get(section, 0))
            if not limit or counts.get(section, 0) >= limit:
                continue

        additions.append(item)
        counts[section] += 1
        existing_ids.add(item_id)
        if len(rows) + len(additions) == expected_total:
            break

    normalized_additions = [
        {
            "section_code": item.get("section_code"),
            "editor_note": AGORA_EDITOR_NOTES.get(
                (item.get("metadata") or {}).get("content_type"),
                "Automatikusan kiválasztva.",
            ),
            "metadata": item.get("metadata") or {},
        }
        for item in additions
    ]
    validate_edition_selection(normalized_existing + normalized_additions, edition_date)

    if not additions:
        return

    closing_positions = [
        row.get("position") for row in rows
        if row.get("section_code") == "closing" and row.get("position") is not None
    ]
    pre_closing_additions = [
        item for item in additions if item.get("section_code") != "editorial_oracle"
    ]
    oracle_additions = [
        item for item in additions if item.get("section_code") == "editorial_oracle"
    ]
    oracle_positions = [
        row.get("position") for row in rows
        if row.get("section_code") == "editorial_oracle" and row.get("position") is not None
    ]
    insert_position = (
        min(closing_positions)
        if closing_positions
        else min(oracle_positions)
        if oracle_positions
        else max((row.get("position", 0) for row in rows), default=0) + 1
    )
    shifted = []
    inserted_ids = []
    try:
        # All ordinary missing sections belong before Closing. Shift from the
        # end backwards to preserve unique edition positions.
        for row in sorted(
            [row for row in rows if row.get("position", 0) >= insert_position],
            key=lambda row: row["position"],
            reverse=True,
        ):
            supabase.table("shard_edition_items").update(
                {"position": row["position"] + len(pre_closing_additions)}
            ).eq("id", row["id"]).execute()
            shifted.append((row["id"], row["position"]))

        links = []
        for offset, item in enumerate(pre_closing_additions):
            metadata = item.get("metadata") or {}
            links.append({
                "edition_id": edition["id"],
                "content_item_id": item["id"],
                "section_code": item["section_code"],
                "position": insert_position + offset,
                "editor_note": AGORA_EDITOR_NOTES.get(
                    metadata.get("content_type"),
                    "Automatikusan kiválasztva.",
                ),
                "processing_status": "pending",
            })
        if links:
            inserted = supabase.table("shard_edition_items").insert(links).execute()
            inserted_ids.extend(row.get("id") for row in (inserted.data or []) if row.get("id"))
            if len(inserted.data or []) != len(links):
                raise RuntimeError("Nem minden hiányzó rovat került vissza a napi draftba.")

        # The Editorial Oracle is always the final item, after Closing and all
        # existing/backfilled sections.
        if oracle_additions:
            max_position = max(
                [int(row.get("position") or 0) + (len(pre_closing_additions) if int(row.get("position") or 0) >= insert_position else 0)
                 for row in rows] + [insert_position + len(pre_closing_additions) - 1],
                default=0,
            )
            oracle_links = []
            for offset, item in enumerate(oracle_additions):
                metadata = item.get("metadata") or {}
                oracle_links.append({
                    "edition_id": edition["id"],
                    "content_item_id": item["id"],
                    "section_code": "editorial_oracle",
                    "position": max_position + offset + 1,
                    "editor_note": AGORA_EDITOR_NOTES.get(
                        metadata.get("content_type"),
                        "Automatikusan kiválasztva.",
                    ),
                    "processing_status": "pending",
                })
            oracle_inserted = supabase.table("shard_edition_items").insert(oracle_links).execute()
            inserted_ids.extend(row.get("id") for row in (oracle_inserted.data or []) if row.get("id"))
            if len(oracle_inserted.data or []) != len(oracle_links):
                raise RuntimeError("A Szerkesztői jósda nem került a kiadás legvégére.")
    except Exception:
        if inserted_ids:
            supabase.table("shard_edition_items").delete().in_("id", inserted_ids).execute()
        for row_id, old_position in sorted(shifted, key=lambda pair: pair[1]):
            supabase.table("shard_edition_items").update(
                {"position": old_position}
            ).eq("id", row_id).execute()
        raise

    content_ids = [item["id"] for item in additions]
    supabase.table("shard_content_items").update(
        {"status": "selected"}
    ).in_("id", content_ids).execute()

    metadata = edition.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    metadata.update({
        "planned_item_count": expected_total,
        "edition_manifest": manifest,
        "missing_sections_backfilled": True,
    })
    supabase.table("shard_editions").update(
        {"metadata": metadata}
    ).eq("id", edition["id"]).execute()
    logger.info(
        "A hiányzó rovatok visszatöltése sikeres: %s új elem; draft=%s/%s.",
        len(additions), len(rows) + len(additions), expected_total,
    )


def discard_empty_draft(supabase, edition):
    """Remove an orphan draft only when the remote edition has no linked items."""
    if not edition or edition.get("status") != "draft":
        return edition
    remote = getattr(supabase, "remote", None)
    if remote is None:
        raise RuntimeError(
            "A draft üressége távoli adatbázis nélkül nem igazolható; törlés leállítva."
        )
    items = (
        remote.table("shard_edition_items")
        .select("id")
        .eq("edition_id", edition["id"])
        .limit(1)
        .execute()
    )
    if items.data:
        return edition

    remote.table("shard_editions").delete().eq("id", edition["id"]).execute()
    verify = (
        remote.table("shard_editions")
        .select("id")
        .eq("id", edition["id"])
        .limit(1)
        .execute()
    )
    if verify.data:
        raise RuntimeError("Az üres draft eltávolítása nem igazolható.")
    logger.warning(
        "Üres, árva draft eltávolítva; a napi kiadás tiszta állapotból épül újra: %s",
        edition["id"],
    )
    return None


def create_edition(supabase, edition_date, planned_item_count=None):
    manifest = edition_manifest(edition_date)
    if planned_item_count is None:
        planned_item_count = manifest["planned_item_count"]
    date_object = datetime.strptime(edition_date, "%Y-%m-%d").date()
    formatted_date = date_object.strftime("%Y. %m. %d.")

    edition_data = {
        "edition_date": edition_date,
        "title": f"WORLD SHARDS – {formatted_date}",
        "introduction": (
            "A világ legérdekesebb tudományos, kulturális, "
            "történelmi és gondolati felfedezései egyetlen napi kiadványban."
        ),
        "status": "draft",
        "metadata": {
            "builder_version": VERSION,
            "edition_manifest_version": 1,
            "edition_manifest": manifest,
            "edition_parity": edition_manifest(edition_date)["parity"],
            "world_explorer_type": edition_manifest(edition_date)["world_explorer_type"],
            "language_of_day": edition_manifest(edition_date)["language"],
            "closing_type": edition_manifest(edition_date)["closing_type"],
            "selection_method": "automatic",
            "planned_item_count": planned_item_count,
        },
    }

    response = (
        supabase.table("shard_editions")
        .insert(edition_data)
        .execute()
    )

    if not response.data:
        raise RuntimeError("A napi kiadvány létrehozása nem sikerült.")

    edition = response.data[0]
    logger.info("Napi kiadvány létrehozva: %s", edition["id"])

    return edition


def create_edition_items(supabase, edition_id, selected_items):
    edition_items = []

    for position, item in enumerate(selected_items, start=1):
        edition_items.append({
            "edition_id": edition_id,
            "content_item_id": item["id"],
            "section_code": item["section_code"],
            "position": position,
            "editor_note": (
                AGORA_EDITOR_NOTES.get((item.get("metadata") or {}).get("content_type"))
                or "Automatikusan kiválasztva."
            ),
        })

    if not edition_items:
        raise RuntimeError("Nincs kiválasztott tartalom a kiadványhoz.")

    response = (
        supabase.table("shard_edition_items")
        .insert(edition_items)
        .execute()
    )

    logger.info(
        "%s tartalom hozzárendelve a napi kiadványhoz.",
        len(response.data or []),
    )


def mark_items_as_selected(supabase, selected_items):
    item_ids = [item["id"] for item in selected_items]

    if not item_ids:
        return

    (
        supabase.table("shard_content_items")
        .update({"status": "selected"})
        .in_("id", item_ids)
        .execute()
    )

    logger.info("%s tartalom státusza selected lett.", len(item_ids))


def main():
    logger.info("WORLD SHARDS Edition Builder v%s indul.", VERSION)

    supabase = get_supabase_client()

    edition_date = os.getenv("EDITION_DATE") or datetime.now(TIMEZONE).date().isoformat()

    # A workflow a GITHUB_OUTPUT-on keresztül jelzi, ha a mai
    # kiadás már publikált; ilyenkor a feldolgozás és az e-mail is kimarad.
    github_output = os.getenv("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as output:
            output.write("already_published=false\n")

    existing = get_existing_edition(supabase, edition_date)
    if existing and existing.get("status") == "draft":
        existing = discard_empty_draft(supabase, existing)

    if existing:
        status = existing.get("status")
        logger.info("A mai kiadvány már létezik (%s, státusz: %s).", existing["id"], status)
        if status == "published":
            logger.info("A publikált archív kiadást változatlanul megőrzöm; nem egészítem ki és nem építem újra.")
            if github_output:
                with open(github_output, "a", encoding="utf-8") as output:
                    output.write("already_published=true\n")
            return
        if status != "draft":
            raise RuntimeError("A mai kiadás nem kezelhető státuszú: %r." % status)
        metadata = existing.get("metadata") or {}
        if metadata.get("edition_manifest_version") == 1:
            manifest = edition_manifest(edition_date)
            if metadata.get("edition_manifest") is None:
                if (
                    metadata.get("edition_parity") != manifest["parity"]
                    or int(metadata.get("planned_item_count") or 0) != manifest["planned_item_count"]
                ):
                    raise RuntimeError(
                        "A meglévő draft manifest-metaadata nem egyezik a mai kanonikus manifesttel; "
                        "automatikus átírás helyett kézi audit szükséges."
                    )
                metadata["edition_manifest"] = manifest
                supabase.table("shard_editions").update(
                    {"metadata": metadata}
                ).eq("id", existing["id"]).execute()
                logger.info("A meglévő dátum-manifestes draft megkapta a kanonikus manifest-pillanatképet.")
            # Do not return early from a partial draft. The collector may have
            # created missing daily content after an earlier interrupted build.
            # Backfill only manifest-required gaps; existing/completed items remain.
            add_missing_required_sections_to_existing_edition(
                supabase, existing, edition_date
            )
            logger.info("A dátum-manifestes napi draft megőrizve és a hiányzó rovatokkal egyeztetve.")
            return
        raise RuntimeError(
            "A mai draft régi, dátumfüggetlen kiadási szerkezettel készült. "
            "Automatikus átalakítás helyett megőrzöm, hogy ne töröljek vagy keverjek archív tartalmat. "
            "A kézi helyreállítás előtt célzott összevetés szükséges."
        )
    selected_items = select_edition_items(supabase, edition_date)

    if not selected_items:
        raise RuntimeError("Egyetlen rovat tartalma sem áll rendelkezésre; a kiadás nem hozható létre.")
    validate_edition_selection(selected_items, edition_date)

    edition = create_edition(
        supabase,
        edition_date,
        planned_item_count=expected_item_count(edition_date),
    )

    create_edition_items(
        supabase,
        edition["id"],
        selected_items,
    )

    mark_items_as_selected(supabase, selected_items)

    logger.info("----------------------------------------")
    logger.info("NAPI KIADVÁNY SIKERESEN ELKÉSZÜLT")
    logger.info("Dátum: %s", edition_date)
    logger.info("Kiválasztott tartalmak: %s", len(selected_items))
    logger.info("Kiadvány azonosító: %s", edition["id"])
    logger.info("----------------------------------------")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("A napi kiadvány összeállítása sikertelen.")
        raise
