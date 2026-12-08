"""
WORLD SHARDS – Music of the Day Collector
Version: M1.5.2 / 0.2.0

Önálló, műfajilag rotáló zenei ajánlót választ
az ingyenes, API-kulcs nélküli iTunes Search API segítségével.

Nem tölt le és nem tárol hangfájlt.
"""

import logging
import os
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
VERSION = "M1.5.2 / 0.2.0"
TIMEZONE = ZoneInfo("Europe/Budapest")
ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
REQUEST_TIMEOUT = 25
ITUNES_COUNTRY = "HU"
SEARCH_LIMIT = 25
MAX_SEARCH_TOPICS = 3

SECTION_LIMITS = {
    "research_frontier": 5,
    "art_of_the_day": 1,
    "the_thinker": 1,
    "battlefield": 1,
    "fundamentals": 1,
    "world_explorer": 1,
    "unsolved": 1,
}

STOP_WORDS = set("""
a an and are as at be been by can could did do does for from had has have
he her hers him his how i if in into is it its may might more most of on
or our she should so than that the their them then there these they this
those through to was we were what when where which who will with would you
your about after all also among any because before between both but during
each few first following further here however including its many much not
one other over same such some still than them these those under until very
while within without
""".split())

HEADERS = {
    "User-Agent": (
        "WORLD-SHARDS-MusicCollector/0.1 "
        "(daily editorial music selection)"
    )
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("world-shards-music-collector")


def get_supabase_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)

def tokenize(value):
    words = re.findall(r"[a-z][a-z0-9'-]{2,}", str(value or "").lower())
    return [word for word in words if word not in STOP_WORDS]


def get_daily_topics(supabase):
    """Ugyanazokat a napi témakör-jelölteket olvassa, mint a Builder."""
    topics = []

    for section_code, limit in SECTION_LIMITS.items():
        response = (
            supabase.table("shard_content_items")
            .select(
                "id,section_code,title,summary,body,source_name,"
                "source_url,relevance_score,collected_at,metadata"
            )
            .eq("section_code", section_code)
            .eq("status", "candidate")
            .order("relevance_score", desc=True)
            .order("collected_at", desc=True)
            .limit(limit)
            .execute()
        )
        topics.extend(response.data or [])

    # A napi zene ne a záró rovat viccéhez vagy képregényéhez kapcsolódjon.
    return topics


def build_topic_query(topic):
    title = str(topic.get("title") or "")
    summary = str(topic.get("summary") or "")
    title_tokens = tokenize(title)
    summary_counts = Counter(tokenize(summary))

    selected = []
    for token in title_tokens:
        if token not in selected:
            selected.append(token)
        if len(selected) >= 3:
            break

    if len(selected) < 3:
        for token, _ in summary_counts.most_common():
            if token not in selected:
                selected.append(token)
            if len(selected) >= 3:
                break

    return " ".join(selected)


def choose_search_topics(topics=None, max_topics=3, edition_date=None):
    """Prioritize popular vocal songs across eras, with recurring evergreen classical."""
    date_value = edition_date or datetime.now(TIMEZONE).date().isoformat()
    try:
        ordinal = datetime.strptime(date_value, "%Y-%m-%d").date().toordinal()
    except ValueError:
        ordinal = datetime.now(TIMEZONE).date().toordinal()
    eras = [
        ("popular songs 1970s", "1970-es évek", 1970),
        ("popular songs 1980s", "1980-as évek", 1980),
        ("popular songs 1990s", "1990-es évek", 1990),
        ("popular songs 2000s", "2000-es évek", 2000),
        ("popular songs 2010s", "2010-es évek", 2010),
        ("popular songs 2020s", "2020-as évek", 2020),
        ("popular hit songs 2026", "2026", 2026),
    ]
    index = ordinal % len(eras)
    selected = [
        (eras[index][0], {"title": "Populáris dalválogatás", "section_code": "music_of_the_day", "genre_focus": eras[index][1], "target_decade": eras[index][2]}),
        (eras[(index + 1) % len(eras)][0], {"title": "Populáris dalválogatás", "section_code": "music_of_the_day", "genre_focus": eras[(index + 1) % len(eras)][1], "target_decade": eras[(index + 1) % len(eras)][2]}),
        ("popular pop rock soul r&b songs", {"title": "Népszerű vokális dalok", "section_code": "music_of_the_day", "genre_focus": "Pop / rock / soul / R&B"}),
    ]
    if ordinal % 7 == 0:
        selected[-1] = ("evergreen classical masterpieces", {"title": "Örökzöld komolyzene", "section_code": "music_of_the_day", "genre_focus": "Örökzöld komolyzene", "classical_only": True})
    return selected[:max_topics]

def fetch_itunes_tracks(query, http_get=requests.get):
    params = {
        "term": query,
        "entity": "song",
        "media": "music",
        "country": ITUNES_COUNTRY,
        "limit": SEARCH_LIMIT,
    }
    last_error = None
    for attempt in range(3):
        try:
            response = http_get(
                ITUNES_SEARCH_URL,
                params=params,
                headers=HEADERS,
                timeout=REQUEST_TIMEOUT,
            )
            status_code = getattr(response, "status_code", 200)
            if status_code == 429 or status_code in (408, 425, 500, 502, 503, 504):
                if attempt == 2:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = min(30, max(2, int(retry_after))) if retry_after else 2 ** attempt
                except (TypeError, ValueError):
                    delay = 2 ** attempt
                logger.warning("iTunes átmeneti HTTP %s; újrapróbálás %s mp múlva.", status_code, delay)
                time.sleep(delay)
                continue
            response.raise_for_status()
            payload = response.json()
            break
        except (requests.Timeout, requests.ConnectionError) as error:
            last_error = error
            if attempt == 2:
                raise
            delay = 2 ** attempt
            logger.warning("iTunes hálózati hiba; újrapróbálás %s mp múlva: %s", delay, error)
            time.sleep(delay)
    else:
        raise RuntimeError("iTunes API három próbálkozás után sem válaszolt: " + str(last_error))

    if not isinstance(payload, dict):
        raise RuntimeError("Érvénytelen iTunes API-válasz.")
    results = payload.get("results", [])
    if not isinstance(results, list):
        raise RuntimeError("Az iTunes API results mezője nem lista.")
    return results


def deduplicate_tracks(tracks):
    """Track ID, ennek hiányában hallgatási URL alapján deduplikál."""
    unique = []
    seen = set()

    for track in tracks:
        track_id = track.get("trackId")
        track_url = track.get("trackViewUrl")
        key = ("id", str(track_id)) if track_id is not None else (
            "url", str(track_url or "")
        )
        if not key[1] or key in seen:
            continue
        seen.add(key)
        unique.append(track)

    return unique


def score_track(track, topic=None):
    """Score catalogue completeness, mainstream appeal and vocal-song suitability."""
    if not isinstance(track, dict): return 0
    if track.get("wrapperType") not in (None, "track") or track.get("kind") not in (None, "song"): return 0
    if not track.get("trackName") or not track.get("artistName") or not track.get("trackViewUrl"): return 0
    name = str(track.get("trackName") or "").casefold()
    genre = str(track.get("primaryGenreName") or "").casefold()
    blocked = ("instrumental", "karaoke", "backing track", "minus one", "no vocals", "orchestral version", "piano version", "8d audio", "sped up", "slowed")
    if any(term in name for term in blocked): return 0
    if any(term in genre for term in ("electronic", "trance", "techno", "edm", "dance", "house", "dubstep", "drum and bass", "drum & bass", "hardstyle", "electro")): return 0
    if re.fullmatch(r"flag\d+", str(track.get("trackName") or "").strip(), re.IGNORECASE): return 0
    if re.fullmatch(r"flag\d+", str(track.get("artistName") or "").strip(), re.IGNORECASE): return 0
    classical = any(term in genre for term in ("classical", "opera"))
    if (topic or {}).get("classical_only") and not classical: return 0
    if not classical and any(term in genre for term in ("instrumental", "soundtrack", "spoken word")): return 0
    score = 5
    if track.get("primaryGenreName"): score += 2
    if track.get("collectionName"): score += 2
    if track.get("artworkUrl100"): score += 1
    if track.get("releaseDate"): score += 1
    duration = int(track.get("trackTimeMillis") or 0)
    if duration >= 120000: score += 3
    elif duration >= 90000: score += 2
    elif duration >= 60000: score += 1
    elif duration > 0: return 0
    # Missing duration is not proof of an invalid song; the iTunes song entity
    # and vocal-friendly genre/title checks remain mandatory.
    if track.get("collectionType") == "Album": score += 2
    if int(track.get("trackCount") or 0) >= 8: score += 2
    if any(term in genre for term in ("pop", "rock", "soul", "r&b", "country", "folk", "hip-hop", "rap", "alternative", "blues", "reggae", "latin")): score += 4
    if classical: score += 3
    target = (topic or {}).get("target_decade")
    try: year = int(str(track.get("releaseDate") or "")[:4])
    except ValueError: year = None
    if target and year is not None and ((year == target) if target == 2026 else (target <= year < target + 10)): score += 8
    return score

def choose_best_track(tracks, topics, excluded_track_ids=None):
    """Choose a fresh, popular vocal song; classical is an intentional exception."""
    excluded_track_ids = {str(value) for value in (excluded_track_ids or set())}
    topic_by_era = {topic.get("genre_focus"): topic for topic in (topics or [])}
    candidates = []
    for track in deduplicate_tracks(tracks):
        if str(track.get("trackId") or "") in excluded_track_ids: continue
        if not track.get("trackViewUrl"): continue
        topic = topic_by_era.get(track.get("_world_shards_genre_focus"), {})
        score = score_track(track, topic)
        if score < 8: continue
        candidates.append({"track": track, "topic": topic, "score": score})
    if not candidates: return None
    candidates.sort(key=lambda item: (item["score"], int(item["track"].get("trackCount") or 0), int(item["track"].get("trackTimeMillis") or 0), str(item["track"].get("trackName") or "").casefold()), reverse=True)
    return candidates[0]

def fetch_artist_context(artist_name, http_get=requests.get):
    """Fetch a short factual artist background; omit it rather than inventing details."""
    try:
        response = http_get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query", "format": "json", "prop": "extracts",
                "exintro": 1, "explaintext": 1, "redirects": 1,
                "titles": artist_name,
            },
            headers=HEADERS,
            timeout=12,
        )
        response.raise_for_status()
        pages = response.json().get("query", {}).get("pages", {})
        page = next(iter(pages.values()), {}) if isinstance(pages, dict) else {}
        extract = re.sub(r"\\s+", " ", str(page.get("extract") or "")).strip()
        if not extract or page.get("missing") is not None:
            return ""
        sentences = re.split(r"(?<=[.!?])\\s+", extract)
        return " ".join(sentences[:3]).strip()[:650]
    except Exception as exc:
        logger.warning("Az előadó rövid életrajzi háttere nem érhető el (%s): %s", artist_name, exc)
        return ""


def build_music_record(selection, edition_date, artist_context=""):
    track = selection["track"]
    topic = selection["topic"]

    track_name = str(track["trackName"]).strip()
    artist_name = str(track["artistName"]).strip()
    album_name = str(track.get("collectionName") or "").strip()
    release_date = track.get("releaseDate")
    source_url = str(track.get("trackViewUrl") or "").strip()

    if not track_name or not artist_name or not source_url:
        raise ValueError("A zenei rekordhoz hiányzik a cím, előadó vagy link.")

    title = f"{artist_name} – {track_name}"
    year = str(release_date or "")[:4] if release_date else ""
    genre = str(track.get("primaryGenreName") or "nem ismert műfaj").strip()
    summary_parts = []
    if year:
        summary_parts.append(f"Megjelenés: {year}")
    summary_parts.append(f"Műfaj: {genre}")
    if album_name:
        summary_parts.append(f"Album: {album_name}")

    body = (
        f"{track_name} – {artist_name}\n\n"
        + (f"A felvétel {year}-ben jelent meg. " if year else "")
        + f"Műfaja {genre.casefold()}. "
        + (f"A dal a {album_name} című albumon szerepel. " if album_name else "")
        + (f"Az előadóról: {artist_context}\n\n" if artist_context else "")
        + f"Meghallgatás: {source_url}"
    )

    return {
        "section_code": "music_of_the_day",
        "title": title,
        "summary": " | ".join(summary_parts),
        "body": body,
        "source_name": "iTunes Search API",
        "source_url": source_url,
        "source_language": "en",
        "status": "candidate",
        "metadata": {
            "collector": "WORLD_SHARDS_M1.5.2",
            "collector_version": VERSION,
            "source_provider": "Apple iTunes Search API",
            "edition_date": edition_date,
            "track_id": track.get("trackId"),
            "track_name": track_name,
            "artist_name": artist_name,
            "album_name": album_name or None,
            "release_date": release_date,
            "preview_url": track.get("previewUrl"),
            "artwork_url": track.get("artworkUrl100"),
            "genre": track.get("primaryGenreName"),
            "artist_context": artist_context or None,
            "artist_context_source": ("https://en.wikipedia.org/wiki/" + quote(artist_name.replace(" ", "_"))) if artist_context else None,
            "artist_context": artist_context or None,
            "artist_context_source": ("https://en.wikipedia.org/wiki/" + quote(artist_name.replace(" ", "_"))) if artist_context else None,
            "country": ITUNES_COUNTRY,
            "editorial_basis": "independent_music_selection",
            "genre_focus": topic.get("genre_focus"),
            "target_decade": topic.get("target_decade"),
            "classical_exception": bool(topic.get("classical_only")),
            "music_quality_score": selection["score"],
            "full_track_downloaded": False,
        },
    }


def music_record_exists_for_date(supabase, edition_date):
    query = (
        supabase.table("shard_content_items")
        .select("id,title,status,source_url,metadata")
        .eq("section_code", "music_of_the_day")
    )
    if os.getenv("WORLD_SHARDS_FORCE_REGENERATE", "").strip().lower() == "true":
        # A published track belongs to the superseded edition; during its
        # replacement, look only for an already-created candidate.
        query = query.eq("status", "candidate")
    else:
        query = query.neq("status", "rejected")
    response = (
        query
        .contains("metadata", {"edition_date": edition_date})
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def is_valid_music_record(item):
    """Reject malformed or obviously non-musical legacy records."""
    metadata = item.get("metadata") or {}
    track_name = str(metadata.get("track_name") or "").strip()
    artist_name = str(metadata.get("artist_name") or "").strip()
    source_url = str(item.get("source_url") or "").strip()

    if not track_name or not artist_name or not source_url:
        return False
    if not source_url.startswith(("https://music.apple.com/", "https://itunes.apple.com/")):
        return False
    # iTunes can return flag-code/place-name catalogue entries as apparent tracks.
    if re.fullmatch(r"flag\d+", track_name, re.IGNORECASE):
        return False
    if re.fullmatch(r"flag\d+", artist_name, re.IGNORECASE):
        return False
    return True


def save_music_record(supabase, record, edition_date):
    existing = music_record_exists_for_date(supabase, edition_date)
    if existing and existing.get("status") != "rejected":
        logger.info(
            "A mai zenei rekord már létezik (%s, %s); nincs duplikált beszúrás.",
            existing.get("id"),
            existing.get("status"),
        )
        return "already_exists"

    response = (
        supabase.table("shard_content_items")
        .insert(record)
        .execute()
    )
    if not response.data:
        raise RuntimeError("A zenei rekord mentése nem sikerült.")
    return "inserted"


def collect_music(supabase, http_get=requests.get, edition_date=None):
    edition_date = edition_date or datetime.now(TIMEZONE).date().isoformat()

    existing = music_record_exists_for_date(supabase, edition_date)
    if existing:
        if is_valid_music_record(existing):
            logger.info(
                "A mai Music of the Day már megvan: %s",
                existing.get("title"),
            )
            return {"status": "already_exists", "title": existing.get("title")}

        if existing.get("status") != "candidate":
            raise RuntimeError(
                "A mai zenei rekord hibás, de nem candidate állapotú; "
                "biztonsági okból nem módosítom automatikusan."
            )

        logger.warning(
            "Hibás napi zenei rekord elutasítása és újragyűjtése: %s",
            existing.get("title"),
        )
        (
            supabase.table("shard_content_items")
            .update({"status": "rejected"})
            .eq("id", existing["id"])
            .execute()
        )

    # A zenei rovat önálló; a napi témák hiánya nem akadályozhatja.
    topics = []
    search_topics = choose_search_topics(edition_date=edition_date)
    if not search_topics:
        raise RuntimeError("Nem állítható elő használható zenei keresőkifejezés.")

    all_tracks = []
    topic_by_query = {}

    for query, topic in search_topics:
        logger.info(
            "iTunes keresés: '%s' (rovat: %s)",
            query,
            topic.get("section_code"),
        )
        try:
            tracks = fetch_itunes_tracks(query, http_get=http_get)
        except Exception:
            logger.exception("iTunes keresési hiba: %s", query)
            continue

        for track in tracks:
            if isinstance(track, dict):
                # Preserve the exact editorial query that produced this result.
                track["_world_shards_query"] = query
                track["_world_shards_genre_focus"] = topic.get("genre_focus")
                all_tracks.append(track)
                topic_by_query[query] = topic

    # A globális 365 napos kizárás a zenére is érvényes.
    history_since = (datetime.now(TIMEZONE) - timedelta(days=365)).isoformat()
    history_response = (
        supabase.table("shard_content_items")
        .select("metadata")
        .eq("section_code", "music_of_the_day")
        .gte("collected_at", history_since)
        .limit(1000)
        .execute()
    )
    recently_used_ids = {
        str((row.get("metadata") or {}).get("track_id"))
        for row in (history_response.data or [])
        if (row.get("metadata") or {}).get("track_id") is not None
    }

    selection = choose_best_track(
        all_tracks,
        [topic for _, topic in search_topics],
        excluded_track_ids=recently_used_ids,
    )
    if not selection:
        logger.warning("A 365 napos kizárás után nincs megfelelő új dal; ismétlés helyett a gyűjtés hibával leáll.")

    if not selection:
        # Never publish the first arbitrary result of a topic search:
        # obscure place-name/audio entries can be returned by iTunes.
        # Fall back to established music artists and require full song metadata.
        fallback_artists = (
            "Queen",
            "The Beatles",
            "Wolfgang Amadeus Mozart",
        )
        for fallback_query in fallback_artists:
            logger.warning(
                "Music of the Day: előadó-alapú tartalékkeresés: '%s'.",
                fallback_query,
            )
            try:
                fallback_tracks = fetch_itunes_tracks(
                    fallback_query, http_get=http_get
                )
            except Exception:
                logger.exception(
                    "iTunes tartalékkeresési hiba: %s", fallback_query
                )
                continue

            valid_tracks = [
                track for track in deduplicate_tracks(fallback_tracks)
                if isinstance(track, dict)
                and track.get("wrapperType") == "track"
                and track.get("kind") == "song"
                and track.get("trackName")
                and track.get("artistName")
                and track.get("trackViewUrl")
                and int(track.get("trackTimeMillis") or 0) >= 60000
                and track.get("primaryGenreName")
            ]
            if valid_tracks:
                selection = {
                    "track": valid_tracks[0],
                    "topic": {
                        "title": "Napi zenei ajánló",
                        "section_code": "music_of_the_day",
                    },
                    "score": 0,
                    "is_fallback": True,
                }
                logger.warning(
                    "Music of the Day: ellenőrzött zenei katalógusból választva: "
                    "'%s' – '%s' (%s).",
                    selection["track"].get("artistName"),
                    selection["track"].get("trackName"),
                    selection["track"].get("primaryGenreName"),
                )
                break

    if not selection:
        raise RuntimeError(
            "Az iTunes egyik napi vagy tartalék keresése sem adott vissza "
            "érvényes, meghallgatási oldallal rendelkező zeneszámot."
        )

    # Internal query routing is not part of the published metadata.
    selection["track"].pop("_world_shards_query", None)
    selection["track"].pop("_world_shards_genre_focus", None)
    artist_context = fetch_artist_context(selection["track"].get("artistName") or "")
    record = build_music_record(selection, edition_date, artist_context=artist_context)
    result = save_music_record(supabase, record, edition_date)

    logger.info(
        "Music of the Day: %s – %s (%s)",
        record["metadata"]["artist_name"],
        record["metadata"]["track_name"],
        result,
    )
    return {"status": result, "title": record["title"]}


def main():
    logger.info("WORLD SHARDS Music Collector %s indul.", VERSION)
    supabase = get_supabase_client()
    result = collect_music(supabase)
    logger.info("Music of the Day eredmény: %s", result["status"])


if __name__ == "__main__":
    main()
