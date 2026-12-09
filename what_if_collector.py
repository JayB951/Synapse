"""Daily WHAT IF alternate-film-history feature for WORLD SHARDS."""
import json
import logging
import os
import re
import time
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_http_429, gemini_unavailable
from ai_usage_telemetry import record_usage, set_usage_context
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from ai_provider_fallback import configured as cloudflare_configured, generate_json as cloudflare_generate_json

LOGGER = logging.getLogger("world-shards-what-if")
TIMEZONE = ZoneInfo("Europe/Budapest")
HEADERS = {"User-Agent": "WORLD-SHARDS/1.0 (https://github.com/JayB951/Synapse; editorial film feature)"}
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"

# Popular, widely recognizable films released from 1990 through 2026.
# The list is deliberately broad; one unused title is selected for each edition.
FILMS = [
    ("The Matrix", 1999), ("Jurassic Park", 1993), ("Terminator 2: Judgment Day", 1991),
    ("Titanic", 1997), ("The Lord of the Rings: The Fellowship of the Ring", 2001),
    ("The Dark Knight", 2008), ("Inception", 2010), ("Avatar", 2009),
    ("Back to the Future Part II", 1989), ("The Avengers", 2012),
    ("Star Wars: Episode I – The Phantom Menace", 1999), ("Star Wars: Episode III – Revenge of the Sith", 2005),
    ("Interstellar", 2014), ("The Truman Show", 1998), ("Groundhog Day", 1993),
    ("Pulp Fiction", 1994), ("Forrest Gump", 1994), ("The Sixth Sense", 1999),
    ("Gladiator", 2000), ("Harry Potter and the Philosopher's Stone", 2001),
    ("Spider-Man 2", 2004), ("Iron Man", 2008), ("The Hunger Games", 2012),
    ("Mad Max: Fury Road", 2015), ("Get Out", 2017), ("Parasite", 2019),
    ("Dune", 2021), ("Everything Everywhere All at Once", 2022),
    ("Oppenheimer", 2023), ("Barbie", 2023), ("Dune: Part Two", 2024),
    ("Spider-Man: No Way Home", 2021), ("Avengers: Endgame", 2019),
    ("The Lion King", 1994), ("Toy Story", 1995), ("The Mummy", 1999),
    ("Pirates of the Caribbean: The Curse of the Black Pearl", 2003),
    ("The Social Network", 2010), ("Edge of Tomorrow", 2014),
    ("Everything Everywhere All at Once", 2022), ("Top Gun: Maverick", 2022),
    ("Poor Things", 2023), ("The Substance", 2024), ("Superman", 2025),
]
FILMS = list(dict.fromkeys((title, year) for title, year in FILMS if 1990 <= year <= 2026))


def request_json(url, params, timeout=10):
    error = None
    for attempt in range(2):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            error = exc
            if attempt < 1:
                time.sleep(1)
    raise RuntimeError(f"Wikipedia API request failed: {error}")


def get_image(title):
    data = request_json(WIKIPEDIA_API, {
        "action": "query", "format": "json", "prop": "pageimages",
        "piprop": "thumbnail", "pithumbsize": 1400, "redirects": 1, "titles": title,
    })
    pages = data.get("query", {}).get("pages", {})
    if isinstance(pages, list):
        iterable = pages
    else:
        iterable = pages.values()
    for page in iterable:
        image = (page.get("thumbnail") or {}).get("source")
        if image and image.startswith("https://"):
            return image
    return None


def _offline_story(title, year):
    turning_point = "A döntő pillanatban a főhős elhalasztja a megszokott választ."
    story = (
        f"A {title} ({year}) világában ez az apró késlekedés nem oldja fel az eredeti konfliktust, "
        "hanem új irányba tereli. A szereplőknek most nem egyetlen látványos döntés következményeivel, "
        "hanem a bizonytalanság lassú terjedésével kell szembenézniük. Ami korábban egyértelmű szövetségnek "
        "tűnt, feltételes együttműködéssé válik; a bizalom helyét számítás veszi át. A korábbi terv hívei "
        "megpróbálják visszaszerezni a kezdeményezést, ellenfeleik viszont felismerik, hogy az idő nekik "
        "dolgozik. A döntés következtében új szereplők kerülnek alkupozícióba, a régi vezetőknek pedig "
        "nyilvánosan kell vállalniuk a korábban elhallgatott kockázatokat. A történet központi kérdése "
        "már nem pusztán az, hogy ki győz, hanem hogy milyen intézmények és szövetségek maradnak életképesek "
        "az új helyzetben. A konfliktus nem tűnik el: más erőviszonyok között, új költségekkel és új "
        "felelősségi viszonyokkal folytatódik. Ez egy alternatív, nem kanonikus gondolatkísérlet, nem a film "
        "eredeti cselekményének állítása."
    )
    return turning_point, story


def _validate_story_result(result, strict_length=True):
    if not isinstance(result, dict):
        raise RuntimeError("WHAT IF válasza nem JSON objektum.")
    point = str(result.get("turning_point") or "").strip()
    story = str(result.get("story") or "").strip()
    if not point or len(story) < 80:
        raise RuntimeError("WHAT IF tartalmi minimum nem teljesült: hiányzó fordulat vagy érdemi történet.")
    words = re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű'-]+\b", story, flags=re.UNICODE)
    total_words = len(re.findall(r"\S+", point + " " + story))
    if strict_length and (len(words) < 300 or total_words > 420):
        raise RuntimeError(f"WHAT IF első generálás formai eltérése: történet={len(words)} szó, teljes szószám={total_words}.")
    return point, story


def _flexible_repair_prompt(prompt, error):
    return prompt + f"""

MÁSODIK, RUGALMAS HELYREÁLLÍTÓ GENERÁLÁS:
Az első változat ellenőrzési hibája: {error}
A 300–360 szavas cél, a bekezdések száma és a pontos szerkezet MOST MÁR NEM KÖTELEZŐ.
Lehet rövidebb vagy hosszabb, ha a történet ettől koherensebb és jobb.
A minőségi alapkövetelmények változatlanok: pontosan egy hihető fordulópontot változtass meg;
maradj hű a film világához, szereplőihez és korszakához; minden fontos következménynek
legyen világos oka; ne legyen abszurd, ne keverj más univerzumot, és ne találj ki
a film világával ellentétes tényt. A történet legyen önmagában teljes és élvezetes.
Kizárólag JSON objektumot adj vissza a turning_point és story mezőkkel.
"""


def generate_story(title, year):
    set_usage_context(section_code="what_if", edition_date=os.getenv("EDITION_DATE"), operation="what_if_story_generation")
    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    prompt = f"""
Te vagy a WORLD SHARDS WHAT IF rovatának vakmerő, szellemes alternatívtörténet-írója.
Film: {title} ({year}).
Először azonosítsd a film valódi, ikonikus fordulópontját vagy kulcsdöntését,
amelynek megváltoztatása a legnagyobb, a film történetéből természetesen következő
dominóhatást indítaná el. Te válaszd ki a filmből a legjobb, konkrét pillanatot,
majd változtass meg egyetlen hihető döntést vagy eseményt.
Írj természetes, gördülékeny, igényes MAGYAR nyelven eredeti, filmszerű alternatív történetet 300–360 szóban
(420 szó abszolút felső határ). Úgy fogalmazz, mintha magyar anyanyelvű forgatókönyvíró írná:
magyaros szórenddel, pontos vonzatokkal, természetes igeidőkkel és idiomatikus kifejezésekkel.
Kerüld az angolból átvett mondatszerkezeteket, a szó szerinti fordulatokat, a modoros vagy homályos
megfogalmazást, a fölösleges idegen szavakat és az egymásra halmozott jelzőket. Minden bekezdés
egy világos gondolatot vigyen tovább. A történet legyen nagyjából kétszer olyan részletes,
mint egy rövid filmes szinopszis. A következményeket bátran és izgalmasan vezesd le,
de minden fordulatnak legyen világos oka és kapcsolata az eredeti történettel.
Maradj hű a film szereplőihez, korszakához, világának szabályaihoz és műfajához.
A történet lehet meglepő, feszült, drámai vagy ironikus, de ne legyen öncélúan
abszurd, parodisztikus vagy komolytalan. Ne változtasd át más műfajjá a filmet,
ne hozz be oda nem illő szereplőket, modern technológiát vagy idegen univerzumot.
Mutasd meg a következő láncot: azonnali következmény, a szereplők eltérő reakciója,
a hatalmi/szövetségi vagy társadalmi erőviszonyok átrendeződése, majd az új egyensúly.
A végén legyen világos, mi változott meg tartósan, ki nyert és ki veszített, és milyen
új konfliktus született. Ne ugorj át oksági lépéseket. Például az Oppenheimer esetében
ne általános atomháborús eszmefuttatást írj: egy konkrét döntés megváltoztatásából
vezesd le, ki veszi át a Los Alamos vezetését, hogyan módosul a program és milyen
politikai-tudományos egyensúly jön létre.
Ne a film cselekményét foglald össze, hanem az egyetlen megváltoztatott fordulat
hihető, mégis eredeti következményeit meséld el. Ne idézz a filmből, ne másolj
forgatókönyvet vagy párbeszédet; minden mondat legyen új, saját szöveg.
A kimenet kizárólag JSON objektum legyen: {{"turning_point":"a fordulat rövid, ütős megnevezése","story":"az alternatív történet 300–360 szóban, legfeljebb 420 szóban"}}.
"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.95},
    }
    error = None
    previous_error = "az első generálás formai ellenőrzése nem sikerült"
    for attempt in (range(2) if api_key and not gemini_unavailable() else []):
        attempt_prompt = prompt if attempt == 0 else _flexible_repair_prompt(prompt, previous_error)
        attempt_payload = {
            "contents": [{"parts": [{"text": attempt_prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.95},
        }
        try:
            started = time.monotonic()
            recorded = False
            response = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": api_key}, json=attempt_payload, headers=HEADERS, timeout=90,
            )
            if response.status_code == 429:
                detail = (response.text or "")[:1200]
                record_usage(
                    "gemini", model, status="provider_error", error=detail,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={"http_status": 429, "quota_or_rate_limit": True, "attempt": attempt + 1},
                )
                recorded = True
                mark_http_429(f"Gemini HTTP 429 ({model}): {detail}")
                LOGGER.warning("WHAT IF Gemini 429; Cloudflare tartalék következik, Gemini retry nincs.")
                break
            if response.status_code in (500, 502, 503, 504) and attempt < 1:
                detail = (response.text or "")[:1200]
                record_usage(
                    "gemini", model, status="provider_error", error=detail,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={"http_status": response.status_code, "attempt": attempt + 1},
                )
                recorded = True
                time.sleep(2)
                continue
            response.raise_for_status()
            data = response.json()
            raw = "".join(part.get("text", "") for part in data["candidates"][0]["content"]["parts"] if part.get("text"))
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise RuntimeError("A Gemini válasza nem JSON objektum.")
            point, story = _validate_story_result(result, strict_length=(attempt == 0))
            record_usage(
                "gemini", model, usage=data.get("usageMetadata") or {},
                prompt=attempt_prompt, output=raw,
                duration_ms=int((time.monotonic() - started) * 1000),
                request_id=getattr(response, "headers", {}).get("x-request-id"),
                metadata={"http_status": response.status_code, "attempt": attempt + 1},
            )
            recorded = True
            return point, story
        except (requests.RequestException, ValueError, KeyError, RuntimeError) as exc:
            error = exc
            previous_error = str(exc)
            if not recorded and isinstance(locals().get("data"), dict) and locals().get("raw"):
                record_usage(
                    "gemini", model, status="rejected_by_quality_gate", error=exc,
                    usage=data.get("usageMetadata") or {},
                    prompt=attempt_prompt, output=raw,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={"attempt": attempt + 1},
                )
                recorded = True
            if not recorded:
                record_usage(
                    "gemini", model, status="provider_error", error=exc,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    metadata={"token_usage": "unknown", "attempt": attempt + 1},
                )
            if gemini_unavailable():
                break
            if attempt < 1:
                time.sleep(2 ** attempt)
    if error and "WHAT IF szöveg érvénytelen" in str(error):
        raise error
    if cloudflare_configured():
        try:
            result = cloudflare_generate_json(prompt, system_prompt="A WORLD SHARDS WHAT IF magyar szerzője vagy. Elsőre tartsd a 300–360 szavas célt; második próbánál a tartalmi minőség fontosabb a hossznál. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.95, timeout=90)
            try:
                point, story = _validate_story_result(result, strict_length=True)
            except RuntimeError as first_error:
                result = cloudflare_generate_json(_flexible_repair_prompt(prompt, first_error), system_prompt="Javítsd a WHAT IF történetet; tartalmi minőség elsődleges, hossz rugalmas. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.85, timeout=90)
                point, story = _validate_story_result(result, strict_length=False)
            LOGGER.warning("WHAT IF Cloudflare fallback sikeres.")
            return point, story
        except Exception as cloudflare_error:
            LOGGER.warning("WHAT IF Cloudflare fallback sikertelen; Groq következik: %s", cloudflare_error)
    if groq_configured() and not groq_quota_exhausted():
        try:
            result = groq_generate_json(
                prompt, system_prompt="A WORLD SHARDS WHAT IF magyar szerzője vagy. Csak JSON objektumot adj vissza.",
                max_tokens=1200, temperature=0.95, timeout=90,
            )
            try:
                point, story = _validate_story_result(result, strict_length=True)
            except RuntimeError as first_error:
                result = groq_generate_json(
                    _flexible_repair_prompt(prompt, first_error),
                    system_prompt="Javítsd a WHAT IF történetet; tartalmi minőség elsődleges, hossz rugalmas. Csak JSON objektumot adj vissza.",
                    max_tokens=1200, temperature=0.85, timeout=90,
                )
                point, story = _validate_story_result(result, strict_length=False)
            LOGGER.warning("WHAT IF Groq fallback sikeres.")
            return point, story
        except Exception as groq_error:
            LOGGER.warning("WHAT IF Groq fallback sikertelen: %s", groq_error)
    return _offline_story(title, year)


def get_used_films(client):
    response = client.table("shard_content_items").select("metadata").eq(
        "section_code", "what_if"
    ).limit(2000).execute()
    used = set()
    for row in response.data or []:
        metadata = row.get("metadata") or {}
        title = metadata.get("what_if_film_title")
        if title:
            used.add(str(title).casefold())
    return used


def build_record(edition_date, film, image_url):
    title, year = film
    turning_point, story = generate_story(title, year)
    body = f"MI VÁLTOZIK MEG?\n{turning_point}\n\nMI LETT VOLNA, HA…?\n{story}"
    return {
        "section_code": "what_if",
        "title": f"{title} ({year}) – Mi lett volna, ha?",
        "summary": turning_point,
        "body": body,
        "source_name": "WORLD SHARDS WHAT IF",
        "source_url": f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
        "source_language": "hu",
        "image_url": image_url,
        "status": "candidate",
        "relevance_score": 100,
        "metadata": {
            "what_if_film_title": title,
            "what_if_film_year": year,
            "what_if_turning_point": turning_point,
            "edition_date": edition_date,
            "image_source": "Wikipedia page thumbnail",
            "word_limit": 420,
        },
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TIMEZONE).date().isoformat()
    client = create_resilient_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY"))
    existing_today = client.table("shard_content_items").select("id").eq(
        "section_code", "what_if"
    ).contains("metadata", {"edition_date": edition_date}).limit(1).execute()
    if existing_today.data:
        LOGGER.info("Today's WHAT IF feature already exists.")
        return
    used = get_used_films(client)
    candidates = [film for film in FILMS if film[0].casefold() not in used]
    if not candidates:
        raise RuntimeError("A WHAT IF film pool elfogyott; új filmeket kell hozzáadni.")
    # Daily rotation, deterministic across retries, never repeat a previously published film.
    start = datetime.strptime(edition_date, "%Y-%m-%d").date().toordinal() % len(candidates)
    film = None
    image_url = None
    for offset in range(min(2, len(candidates))):
        candidate = candidates[(start + offset) % len(candidates)]
        try:
            candidate_image = get_image(candidate[0])
        except Exception as exc:
            LOGGER.warning("Film image lookup failed for %s: %s", candidate[0], exc)
            continue
        if candidate_image:
            film, image_url = candidate, candidate_image
            break
    if not film:
        # A kép opcionális: a külső képforrás hibája nem akadályozhatja a napi szöveges rovatot.
        film = candidates[start]
        image_url = None
        LOGGER.warning(
            "WHAT IF: egyik jelölthöz sem érhető el Wikipedia-kép; a rovat kép nélkül készül el."
        )
    record = build_record(edition_date, film, image_url)
    client.table("shard_content_items").insert(record).execute()
    LOGGER.info("WHAT IF feature saved: %s (%s).", film[0], film[1])


if __name__ == "__main__":
    main()
