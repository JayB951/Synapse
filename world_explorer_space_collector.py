"""Daily GBIF species and NASA confirmed-exoplanet features for World Explorer."""
import json
import logging
import os
import time
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_quota_exhausted, quota_exhausted as gemini_quota_exhausted
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from edition_schedule import edition_manifest
from ai_provider_fallback import configured as cloudflare_configured, generate_json as cloudflare_generate_json
from ai_usage_telemetry import record_usage, set_usage_context

LOGGER = logging.getLogger("world-explorer-space")
GBIF = "https://api.gbif.org/v1"
NASA_TAP = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
WIKI_API = "https://en.wikipedia.org/w/api.php"
TIMEZONE = ZoneInfo("Europe/Budapest")
HEADERS = {"User-Agent": "WORLD-SHARDS/1.0 (https://github.com/JayB951/Synapse; editorial science magazine)"}
ALLOWED_LICENSES = ("CC0", "CC_BY_4_0", "CC_BY_3_0", "CC_BY_2_5", "CC_BY_2_0")


def request_json(url, params=None, timeout=35):
    last_error = None
    for attempt in range(3):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt == 2:
                break
    raise RuntimeError(f"API request failed: {url}: {last_error}")


def get_supabase():
    return create_resilient_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY"))


def existing_titles(client):
    response = client.table("shard_content_items").select("title,metadata").eq(
        "section_code", "world_explorer"
    ).limit(2000).execute()
    life, planets = set(), set()
    for row in response.data or []:
        metadata = row.get("metadata") or {}
        title = (row.get("title") or "").casefold()
        if metadata.get("world_explorer_type") == "life":
            life.add((metadata.get("scientific_name") or title).casefold())
        elif metadata.get("world_explorer_type") == "exoplanet":
            planets.add(title)
    return life, planets


def gbif_species_candidate(used_life, edition_date=None):
    """Prefer licensed GBIF photos, but never fail the whole edition for missing media."""
    candidates = {}
    species_without_media = {}
    # The first GBIF page can contain only records whose media are unlicensed or
    # unavailable. Search several pages before falling back to a fact-only feature.
    for offset in range(0, 1500, 300):
        data = request_json(f"{GBIF}/occurrence/search", {
            "mediaType": "StillImage", "hasCoordinate": "true",
            "limit": 300, "offset": offset,
        })
        for occurrence in data.get("results", []):
            key = occurrence.get("speciesKey")
            scientific = occurrence.get("species")
            if not key or not scientific or scientific.casefold() in used_life:
                continue
            species_without_media.setdefault(key, {
                "taxon_key": key, "scientific_name": scientific,
                "image_url": None, "media": None,
                "occurrence_key": occurrence.get("key"),
                "vernacular_name": occurrence.get("vernacularName"),
            })
            for media in occurrence.get("media") or []:
                license_value = (media.get("license") or "").lower()
                allowed_license = (
                    "publicdomain/zero/1.0" in license_value
                    or "/licenses/by/4.0" in license_value
                    or "/licenses/by/3.0" in license_value
                    or "/licenses/by/2.5" in license_value
                    or "/licenses/by/2.0" in license_value
                    or any(token.lower() in license_value for token in ALLOWED_LICENSES)
                )
                if not allowed_license:
                    continue
                image_url = media.get("identifier")
                if not image_url or not image_url.startswith("https://"):
                    continue
                candidates.setdefault(key, {
                    "taxon_key": key, "scientific_name": scientific,
                    "image_url": image_url, "media": media,
                    "occurrence_key": occurrence.get("key"),
                    "vernacular_name": occurrence.get("vernacularName"),
                })
            if len(candidates) >= 30:
                break
        if len(candidates) >= 30:
            break

    if candidates:
        ranked = sorted(candidates.values(), key=lambda item: (
            bool(item.get("vernacular_name")),
            bool((item.get("media") or {}).get("creator")),
            bool((item.get("media") or {}).get("title") or (item.get("media") or {}).get("description"))
        ), reverse=True)
        return ranked[datetime.strptime(edition_date, "%Y-%m-%d").date().toordinal() % min(12, len(ranked)) if edition_date else datetime.now(TIMEZONE).date().toordinal() % min(12, len(ranked))]

    if species_without_media:
        LOGGER.warning(
            "GBIF nem adott licencelt fajfotót 1500 rekordból; kép nélküli, de forrásolt fajbemutató készül."
        )
        ranked = sorted(species_without_media.values(), key=lambda item: bool(item.get("vernacular_name")), reverse=True)
        return ranked[datetime.now(TIMEZONE).date().toordinal() % min(12, len(ranked))]

    raise RuntimeError("A GBIF nem adott felhasználható, korábban még nem szereplő fajrekordot.")


def gbif_species_details(candidate):
    key = candidate["taxon_key"]
    taxon = request_json(f"{GBIF}/species/{key}")
    vernaculars = request_json(f"{GBIF}/species/{key}/vernacularNames")
    descriptions = request_json(f"{GBIF}/species/{key}/descriptions")
    # GBIF normally returns objects, but some species endpoints include
    # plain-string vernacular entries. Ignore malformed entries rather than
    # aborting the entire daily World Explorer collection.
    if isinstance(vernaculars, dict):
        vernaculars = vernaculars.get("results") or vernaculars.get("vernacularNames") or []
    if not isinstance(vernaculars, list):
        vernaculars = []
    vernacular_entries = [entry for entry in vernaculars if isinstance(entry, dict)]

    common = next((
        entry.get("vernacularName") or entry.get("name")
        for entry in vernacular_entries
        if (entry.get("language") or "").lower() in ("hun", "hu")
        and (entry.get("vernacularName") or entry.get("name"))
    ), None)
    if not common:
        common = next((
            entry.get("vernacularName") or entry.get("name")
            for entry in vernacular_entries
            if (entry.get("language") or "").lower() in ("eng", "en")
            and (entry.get("vernacularName") or entry.get("name"))
        ), candidate.get("vernacular_name") or "")

    if isinstance(descriptions, dict):
        descriptions = descriptions.get("results") or descriptions.get("descriptions") or []
    if not isinstance(descriptions, list):
        descriptions = []
    description_text = [
        entry.get("description", "")
        for entry in descriptions
        if isinstance(entry, dict) and entry.get("description")
    ][:4]
    wiki_title = common or taxon.get("canonicalName") or candidate["scientific_name"]
    wiki = {}
    try:
        wiki = request_json("https://en.wikipedia.org/api/rest_v1/page/summary/" +
                            quote(wiki_title.replace(" ", "_")))
    except Exception as exc:
        LOGGER.info("Optional Wikipedia species context unavailable: %s", exc)
    return {
        "taxon": taxon, "common_name": common, "descriptions": description_text,
        "wikipedia_extract": wiki.get("extract", ""),
    }


def nasa_planet_candidate(used_planets, edition_date=None):
    query = (
        "select top 400 pl_name,hostname,discoverymethod,disc_year,pl_rade,"
        "pl_bmasse,pl_orbper,pl_eqt,pl_insol,pl_orbsmax,pl_orbeccen,"
        "st_teff,sy_dist from pscomppars "
        "where pl_name is not null and pl_rade is not null and pl_orbper is not null"
    )
    rows = request_json(NASA_TAP, {"query": query, "format": "json"}, timeout=60)
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("NASA Exoplanet Archive nem adott megerősített bolygókat.")
    candidates = [row for row in rows if (row.get("pl_name") or "").casefold() not in used_planets]
    if not candidates:
        raise RuntimeError("Nincs még nem használt exobolygó a NASA-adatok között.")

    def number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def interest(row):
        score = 0
        radius, mass = number(row.get("pl_rade")), number(row.get("pl_bmasse"))
        temp, eccentricity = number(row.get("pl_eqt")), number(row.get("pl_orbeccen"))
        if radius is not None and (radius < 1.8 or radius > 8): score += 3
        if mass is not None and mass > 100: score += 2
        if temp is not None and (temp < 250 or temp > 1000): score += 3
        if eccentricity is not None and eccentricity > 0.3: score += 4
        if row.get("pl_insol") is not None: score += 1
        if row.get("discoverymethod"): score += 1
        return score

    candidates.sort(key=interest, reverse=True)
    return candidates[datetime.strptime(edition_date, "%Y-%m-%d").date().toordinal() % min(20, len(candidates)) if edition_date else datetime.now(TIMEZONE).date().toordinal() % min(20, len(candidates))]


def planet_image(name):
    try:
        data = request_json(WIKI_API, {
            "action": "query", "format": "json", "prop": "pageimages",
            "piprop": "thumbnail", "pithumbsize": 1400, "redirects": 1, "titles": name,
        })
        pages = data.get("query", {}).get("pages", [])
        if isinstance(pages, dict): pages = list(pages.values())
        for page in pages:
            image = (page.get("thumbnail") or {}).get("source")
            if image and image.startswith("https://"): return image
    except Exception as exc:
        LOGGER.info("Optional exoplanet illustration unavailable: %s", exc)
    return None


def _offline_editorial(kind, facts):
    """Deterministic, fact-bound copy used when Gemini is unavailable or quota-limited."""
    def value(key, suffix=""):
        item = facts.get(key)
        if item is None or item == "":
            return "az adat jelenleg nem ismert"
        return f"{item}{suffix}"

    if kind == "life":
        name = str(facts.get("scientific_name") or "A kiválasztott faj")
        common = str(facts.get("common_name") or name)
        return {
            "intro": (
                f"A mai Világjáró élőlényfókuszában a {common} ({name}) áll. "
                "A bemutató a GBIF nyilvántartott megfigyeléseire és taxonómiai adataira támaszkodik."
            ),
            "special": (
                f"A faj GBIF-azonosítója {value('taxon_key')}, a kiválasztott megfigyelés azonosítója "
                f"{value('occurrence_key')}. Ezek ellenőrizhető adatkapcsolatok, nem önmagukban "
                "bizonyítékai a faj teljes elterjedésének vagy gyakoriságának."
            ),
            "known": (
                f"A mai rekord a GBIF adatbázisából származik; a tudományos név: {name}. "
                "A megfigyelési adatot mindig a mintavétel helyével, idejével és módszerével együtt kell értelmezni."
            ),
            "uncertainty": (
                "Egyetlen adatbázis-rekord nem mutatja meg a faj teljes állományát, "
                "és a hiányzó megfigyelés nem bizonyítja a faj hiányát."
            ),
        }

    name = str(facts.get("planet") or "A kiválasztott exobolygó")
    return {
        "intro": (
            f"A mai Világjáró az exobolygó-adatbázisban szereplő {name} világát vizsgálja. "
            "Az alábbi leírás kizárólag a NASA Exoplanet Archive megadott paramétereiből indul ki."
        ),
        "facts": (
            f"Felfedezési módszer: {value('discovery_method')}; felfedezés éve: {value('discovery_year')}. "
            f"Sugár: {value('radius_earth_radii', ' földsugár')}; tömeg: {value('mass_earth_masses', ' földtömeg')}; "
            f"keringési idő: {value('orbital_period_days', ' nap')}."
        ),
        "environment": (
            f"A közölt egyensúlyi hőmérséklet {value('equilibrium_temperature_kelvin', ' K')}, "
            f"a csillagtól mért távolság {value('distance_parsecs', ' parszek')}. "
            "Ezek önmagukban nem határozzák meg a felszíni körülményeket."
        ),
        "inference": (
            f"A pályaadatok és a csillag jellemzői alapján lehet következtetni a besugárzásra, "
            f"de a légkör összetétele és a felszíni viszonyok nélkül a tényleges környezet nem állapítható meg. "
            f"A keringési excentricitás: {value('orbital_eccentricity')}."
        ),
        "alien": (
            "Ha ezen a bolygón élet alakulhatott volna ki, annak formáját a helyi energiaforrások, "
            "kémiai készletek és környezeti stabilitás szabná meg. Ez gondolatkísérlet, nem megfigyelési eredmény."
        ),
        "uncertainty": (
            "Az adatbázisban hiányzó paraméterek, valamint az ismeretlen légkör és felszíni viszonyok "
            "jelentősen korlátozzák a bolygó értelmezését."
        ),
    }


def generate_editorial(kind, facts):
    set_usage_context(section_code="world_explorer", edition_date=os.getenv("EDITION_DATE"), operation=f"world_explorer_{kind}_generation")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or gemini_quota_exhausted():
        LOGGER.warning("Gemini nem használható; a World Explorer Cloudflare/Groq/Offline tartalékra készül.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()
    models = ([model] + ([fallback_model] if fallback_model and fallback_model != model else [])) if api_key and not gemini_quota_exhausted() else []
    if kind == "life":
        instructions = (
            "Írj magyar, magazinszínvonalú fajbemutatót, ne találj ki biológiai tényt. "
            "A GBIF/Wikipedia forrásanyagból dolgozz. A különlegesség legyen konkrét. "
            "JSON mezők: intro (3-4 mondat), special (4-5 mondat), known (3-4 mondat), "
            "uncertainty (2-3 mondat). A teljes szöveg legalább 900 karakter legyen."
        )
    else:
        instructions = (
            "Írj magyar, izgalmas, tudományosan fegyelmezett exobolygó-bemutatót. "
            "A NASA-paramétereket pontosan kezeld, hiányzó adatot ne találj ki. "
            "A pl_eqt egyensúlyi hőmérséklet, nem bizonyított felszíni hőmérséklet. "
            "A lakhatósági zóna önmagában nem bizonyít lakhatóságot; folyékony vízhez "
            "légkörre, nyomásra és megfelelő felszíni viszonyokra is szükség lehet. "
            "Különítsd el a mért tényeket, fizikai következtetéseket és spekulációt. "
            "Az idegen élőlényekről szóló rész feltételes, kreatív, de a környezethez kötött legyen; "
            "ne állítsd, hogy életet találtunk. JSON mezők: intro (3-4 mondat), facts (4-5), "
            "environment (3-4), inference (3), alien (4-5), uncertainty (2-3 mondat). A teljes szöveg legalább 1200 karakter legyen."
        )
    generation_prompt = instructions + "\\nForrásadatok: " + json.dumps(facts, ensure_ascii=False)
    payload = {
        "contents": [{"parts": [{"text": generation_prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.5},
    }
    last_error = None
    quota_exhausted = False
    for model_index, active_model in enumerate(models):
        started = time.monotonic()
        recorded = False
        try:
            response = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:generateContent",
                params={"key": api_key}, json=payload, headers=HEADERS, timeout=90,
            )
            if response.status_code == 429:
                detail = (response.text or "")[:1200]
                record_usage(
                    "gemini", active_model, status="provider_error", error=detail,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={"http_status": 429, "quota_or_rate_limit": True},
                )
                recorded = True
                mark_quota_exhausted(f"Gemini HTTP 429 ({active_model}): {detail}")
                last_error = RuntimeError(f"Gemini HTTP 429: {detail}")
                LOGGER.warning("A Gemini HTTP 429 után a második modell kimarad; Cloudflare következik.")
                break
            if response.status_code in (500, 502, 503, 504):
                detail = (response.text or "")[:1200]
                record_usage(
                    "gemini", active_model, status="provider_error", error=detail,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={"http_status": response.status_code},
                )
                recorded = True
                last_error = RuntimeError(f"Gemini HTTP {response.status_code}: {detail}")
                if model_index == 0 and len(models) > 1:
                    LOGGER.warning("World Explorer Gemini modell %s nem elérhető (HTTP %s); egyszeri fallback.", active_model, response.status_code)
                    continue
                break
            response.raise_for_status()
            data = response.json()
            raw = "".join(
                part.get("text", "")
                for part in data["candidates"][0]["content"]["parts"]
                if part.get("text")
            )
            record_usage(
                "gemini", active_model, usage=data.get("usageMetadata") or {},
                prompt=generation_prompt, output=raw,
                duration_ms=int((time.monotonic() - started) * 1000),
                request_id=getattr(response, "headers", {}).get("x-request-id"),
            )
            recorded = True
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise RuntimeError("A Gemini szerkesztői válasza nem JSON objektum.")
            required = (
                ("intro", "special", "known", "uncertainty")
                if kind == "life"
                else ("intro", "facts", "environment", "inference", "alien", "uncertainty")
            )
            missing = [field for field in required if not str(result.get(field) or "").strip()]
            if missing:
                raise RuntimeError("Hiányos Gemini-szerkesztői válasz: " + ", ".join(missing))
            return result
        except (requests.RequestException, ValueError, KeyError, RuntimeError) as exc:
            last_error = exc
            if not recorded:
                record_usage(
                    "gemini", active_model, status="provider_error", error=exc,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    metadata={"token_usage": "unknown"},
                )
            LOGGER.warning("World Explorer AI-generálás sikertelen (%s): %s", active_model, exc)
            if gemini_quota_exhausted():
                break
            if model_index == 0 and len(models) > 1:
                continue
            break
    if cloudflare_configured():
        try:
            cloudflare_result = cloudflare_generate_json(
                generation_prompt,
                system_prompt="Írj pontos, tényalapú magyar magazinszöveget. Csak a kért JSON objektumot add vissza.",
                max_tokens=3000, temperature=0.5, timeout=90,
            )
            required = (("intro", "special", "known", "uncertainty") if kind == "life" else ("intro", "facts", "environment", "inference", "alien", "uncertainty"))
            missing = [field for field in required if not str(cloudflare_result.get(field) or "").strip()]
            if not missing:
                LOGGER.warning("World Explorer Cloudflare fallback sikeres.")
                return cloudflare_result
            LOGGER.warning("World Explorer Cloudflare válasza hiányos: %s", ", ".join(missing))
        except Exception as error:
            LOGGER.warning("World Explorer Cloudflare fallback sikertelen; Groq következik: %s", error)
    if groq_configured() and not groq_quota_exhausted():
        try:
            groq_result = groq_generate_json(
                instructions + "\nForrásadatok: " + json.dumps(facts, ensure_ascii=False),
                system_prompt="Írj pontos, tényalapú magyar magazinszöveget. Csak a kért JSON objektumot add vissza.",
                max_tokens=3000, temperature=0.5, timeout=90,
            )
            required = (("intro", "special", "known", "uncertainty") if kind == "life" else ("intro", "facts", "environment", "inference", "alien", "uncertainty"))
            missing = [field for field in required if not str(groq_result.get(field) or "").strip()]
            if not missing:
                LOGGER.warning("World Explorer Groq fallback sikeres.")
                return groq_result
            LOGGER.warning("World Explorer Groq válasza hiányos: %s", ", ".join(missing))
        except Exception as error:
            LOGGER.warning("World Explorer Groq fallback sikertelen: %s", error)
    LOGGER.warning("Tényalapú offline szerkesztői szöveg használata: %s", last_error)
    return _offline_editorial(kind, facts)


def make_life_record(edition_date, used_life):
    candidate = gbif_species_candidate(used_life, edition_date)
    details = gbif_species_details(candidate)
    facts = {
        "scientific_name": candidate["scientific_name"],
        "common_name": details["common_name"],
        "rank": details["taxon"].get("rank"),
        "kingdom": details["taxon"].get("kingdom"),
        "phylum": details["taxon"].get("phylum"),
        "family": details["taxon"].get("family"),
        "gbif_descriptions": details["descriptions"],
        "wikipedia_context": details["wikipedia_extract"],
    }
    editorial = generate_editorial("life", facts)
    title = details["common_name"] or candidate["scientific_name"]
    body = (
        f"{editorial.get('intro', '')}\n\n"
        f"MI TESZI KÜLÖNLEGESSÉ?\n{editorial.get('special', '')}\n\n"
        f"MIT TUDUNK BIZTOSAN?\n{editorial.get('known', '')}\n\n"
        f"AMIT MÉG NEM TUDUNK\n{editorial.get('uncertainty', '')}"
    )
    if len(body) < 900:
        raise RuntimeError("A GBIF World Explorer leírása túl rövid; a rovat QA-kapu elutasította.")
    media = candidate.get("media") or {}
    metadata = {
        "world_explorer_type": "life", "edition_date": edition_date,
        "scientific_name": candidate["scientific_name"], "taxon_key": candidate["taxon_key"],
        "gbif_occurrence_key": candidate["occurrence_key"],
        "image_creator": media.get("creator"), "image_license": media.get("license"),
        "image_publisher": media.get("publisher"),
        "image_attribution": media.get("creator") or media.get("publisher") or "GBIF-adatközlő",
        "editorial": editorial,
    }
    return {
        "section_code": "world_explorer", "title": title,
        "summary": editorial.get("intro", "")[:450], "body": body,
        "source_name": "GBIF", "source_url": f"https://www.gbif.org/species/{candidate['taxon_key']}",
        "source_language": "en", "image_url": candidate["image_url"],
        "status": "candidate", "relevance_score": 100, "metadata": metadata,
    }


def make_planet_record(edition_date, used_planets):
    planet = nasa_planet_candidate(used_planets, edition_date)
    name = planet["pl_name"]
    facts = {
        "planet": name, "host_star": planet.get("hostname"),
        "discovery_method": planet.get("discoverymethod"), "discovery_year": planet.get("disc_year"),
        "radius_earth_radii": planet.get("pl_rade"), "mass_earth_masses": planet.get("pl_bmasse"),
        "orbital_period_days": planet.get("pl_orbper"),
        "equilibrium_temperature_kelvin": planet.get("pl_eqt"),
        "stellar_insolation_earth_flux": planet.get("pl_insol"),
        "orbital_distance_au": planet.get("pl_orbsmax"),
        "orbital_eccentricity": planet.get("pl_orbeccen"),
        "host_star_temperature_kelvin": planet.get("st_teff"),
        "distance_parsecs": planet.get("sy_dist"),
    }
    editorial = generate_editorial("exoplanet", facts)
    body = (
        f"{editorial.get('intro', '')}\n\n"
        f"AMIT A NASA ADATAIBÓL TUDUNK\n{editorial.get('facts', '')}\n\n"
        f"MILYEN KÖRNYEZET LEHET OTT?\n{editorial.get('environment', '')}\n\n"
        f"TUDOMÁNYOS KÖVETKEZTETÉS\n{editorial.get('inference', '')}\n\n"
        f"HA ONNAN ÉRKEZNÉNEK IDEGENEK…\n{editorial.get('alien', '')}\n\n"
        f"MI BIZONYTALAN MÉG?\n{editorial.get('uncertainty', '')}"
    )
    if len(body) < 1200:
        raise RuntimeError("A NASA World Explorer leírása túl rövid; a rovat QA-kapu elutasította.")
    return {
        "section_code": "world_explorer", "title": name,
        "summary": editorial.get("intro", "")[:450], "body": body,
        "source_name": "NASA Exoplanet Archive",
        "source_url": f"https://exoplanetarchive.ipac.caltech.edu/overview/{quote(name, safe='')}",
        "source_language": "en", "image_url": None,
        "status": "candidate", "relevance_score": 100,
        "metadata": {
            "world_explorer_type": "exoplanet", "edition_date": edition_date,
            "nasa_parameters": facts, "editorial": editorial,
            "image_source": "WORLD SHARDS sematikus illusztráció; nem tényleges bolygófelvétel",
        },
    }


def existing_daily_feature(client, kind, edition_date):
    """Return a previously saved daily feature without regenerating its research or AI text."""
    response = (
        client.table("shard_content_items")
        .select("id,title")
        .eq("section_code", "world_explorer")
        .contains("metadata", {
            "world_explorer_type": kind,
            "edition_date": edition_date,
        })
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def save_daily_feature(client, record):
    kind = record["metadata"]["world_explorer_type"]
    date = record["metadata"]["edition_date"]
    existing = client.table("shard_content_items").select("id").eq(
        "section_code", "world_explorer"
    ).contains("metadata", {"world_explorer_type": kind, "edition_date": date}).limit(1).execute()
    if existing.data:
        LOGGER.info("Today's %s feature already exists.", kind)
        return
    client.table("shard_content_items").insert(record).execute()
    LOGGER.info("Saved World Explorer %s: %s", kind, record["title"])


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TIMEZONE).date().isoformat()
    manifest = edition_manifest(edition_date)
    selected = manifest["world_explorer_type"]
    client = get_supabase()
    used_life, used_planets = existing_titles(client)
    if selected == "life":
        existing = existing_daily_feature(client, "life", edition_date)
        if existing:
            LOGGER.info("World Explorer GBIF rekord újrafelhasználva: %s", existing.get("title"))
        else:
            save_daily_feature(client, make_life_record(edition_date, used_life))
    elif selected == "exoplanet":
        existing = existing_daily_feature(client, "exoplanet", edition_date)
        if existing:
            LOGGER.info("World Explorer NASA rekord újrafelhasználva: %s", existing.get("title"))
        else:
            save_daily_feature(client, make_planet_record(edition_date, used_planets))
    else:
        LOGGER.info("World Explorer mai forrása földi úti cél; a GBIF és NASA gyűjtés ma kimarad.")
    LOGGER.info("World Explorer date-anchored rotation complete: %s (%s).", edition_date, selected)

if __name__ == "__main__":
    main()
