"""Manual-only, source-specific topic collectors for World Shards.

Collection stores candidate topics only. It never calls an AI model, generates
articles, publishes content, or writes to Supabase directly.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse
import requests

ROOT_HEADERS = {"User-Agent": "WorldShardsTopicStudio/1.0 (https://github.com/JayB951/Synapse)"}

MANUAL_COLLECTOR_SECTIONS = frozenset({
    "agora_hungary","agora_world","research_frontier","art_of_the_day","what_if","vs",
    "music_of_the_day","world_explorer_places","world_explorer_life","world_explorer_exoplanets",
    "the_thinker","fundamentals","battlefield","unsolved","language_of_the_day",
    "cisa_daily_challenge","monster_hunt","captain_bridge","team_up","closing_comic","closing_joke",
})
TIMEOUT = (10, 45)
WIKI = "https://en.wikipedia.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
OPENALEX = "https://api.openalex.org/works"
GBIF = "https://api.gbif.org/v1"
NASA_TAP = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"

# Each creative seed is an editorial prompt, not a factual claim or generated article.
CREATIVE_SEEDS = {
    "what_if": [
        ("Mi lett volna, ha Neo nem veszi be a piros kapszulát?", "The Matrix", 1999),
        ("Mi lett volna, ha a Jurassic Park látogatói sosem jutnak ki a szigetről?", "Jurassic Park", 1993),
        ("Mi lett volna, ha a Gyűrű Szövetsége Rivendellben felbomlik?", "The Lord of the Rings: The Fellowship of the Ring", 2001),
        ("Mi lett volna, ha az Inception küldetése kudarcot vall?", "Inception", 2010),
        ("Mi lett volna, ha a Bosszúállók nem állnak össze?", "The Avengers", 2012),
    ],
    "vs": [
        ("Batman és Pókember: felkészülés, erőforrások és erkölcsi korlátok", "Batman", "Spider-Man"),
        ("Gandalf és Dumbledore: tudás, hatalom és vezetői felelősség", "Gandalf", "Albus Dumbledore"),
        ("Sherlock Holmes és Hercule Poirot: megfigyelés vagy dedukció", "Sherlock Holmes", "Hercule Poirot"),
        ("Godzilla és King Kong: eltérő erősségek és környezeti előnyök", "Godzilla", "King Kong"),
    ],
    "monster_hunt": [
        ("A baziliszkusz nyomában", "Mágikus bestiák"),
        ("A mocsári lidérc vadászata", "Népi folklór"),
        ("A hegyi troll nyomában", "Fantasy bestiárium"),
        ("A sárkányfészek felderítése", "Fantasy bestiárium"),
    ],
    "captain_bridge": [
        ("Sérült diplomáciai transzponder egy semleges zónában", "Star Trek: Voyager"),
        ("Ismeretlen jel egy elhagyott kutatóállomásról", "Eredeti sci-fi parancsnoki helyzet"),
        ("Energiaválság és mentőakció egyszerre", "Eredeti sci-fi parancsnoki helyzet"),
        ("Első kapcsolatfelvétel ellentmondó protokollokkal", "Eredeti sci-fi parancsnoki helyzet"),
    ],
    "team_up": [
        ("Öt karakter, tíz zseton: túlélés egy ostrom alatt", "Star Wars"),
        ("Öt karakter, tíz zseton: küldetés Középföldén", "The Lord of the Rings"),
        ("Öt karakter, tíz zseton: veszély Roxfortban", "Harry Potter"),
        ("Öt karakter, tíz zseton: hadművelet Azerothon", "Warcraft"),
    ],
    "closing_comic": [
        ("A mesterséges intelligencia, amely túl komolyan veszi a kávészünetet", "Eredeti World Shards képregényötlet"),
        ("A hős, aki mindig a használati útmutatót keresi", "Eredeti World Shards képregényötlet"),
        ("Időutazás, de csak ügyfélszolgálati nyitvatartásban", "Eredeti World Shards képregényötlet"),
    ],
    "closing_joke": [
        ("Miért nem vitatkozik a könyvtáros a történésszel? Mert a múltat már katalogizálták.", "Eredeti World Shards viccötlet"),
        ("A programozó elment sétálni. Azt mondta: kell egy kis runtime.", "Eredeti World Shards viccötlet"),
        ("A dinoszaurusz belépett a múzeumba. Azt kérdezték: ön melyik korszakból érkezett?", "Eredeti World Shards viccötlet"),
    ],
}
WIKI_QUERIES = {
    "world_explorer_places": ["remarkable archaeological sites", "unusual natural landmarks", "historic cities world heritage"],
    "the_thinker": ["philosophical thought experiments", "ethics philosophical problems", "political philosophy concepts"],
    "fundamentals": ["how does nuclear fusion work", "how do vaccines work", "how does the internet work", "how do earthquakes happen"],
    "battlefield": ["decisive historical battles", "ancient battles military history", "World War II battles"],
    "unsolved": ["unsolved historical mysteries", "unidentified persons historical cases", "unsolved archaeological mysteries"],
    "language_of_the_day": ["endangered languages", "linguistic phenomena", "writing systems languages"],
}
CISA_SEEDS = [
    ("Hozzáférés-felülvizsgálat: a privilegizált jogosultságok bizonyítéka", "Access Management", "https://www.isaca.org/resources/isaca-journal"),
    ("Változáskezelés: sürgősségi módosítások utólagos kontrollja", "Change Management", "https://www.isaca.org/resources/isaca-journal"),
    ("Mentés és helyreállítás: a visszaállítási teszt bizonyító ereje", "IT Operations", "https://www.cisa.gov/resources-tools"),
    ("Beszállítói kockázat: a kritikus szolgáltató folyamatos felügyelete", "Third-Party Risk", "https://www.cisa.gov/resources-tools"),
]


def _get(url, params=None, timeout=TIMEOUT):
    response = requests.get(url, params=params, headers=ROOT_HEADERS, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _clean(value):
    value = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return re.sub(r"\s+", " ", value).strip()


def _topic(title, summary, source_name, source_url, source_id, metadata=None, payload=None, attribution=None):
    identity = str(source_id or source_url or title).strip().casefold()
    key = hashlib.sha256((str(source_name) + "|" + identity).encode("utf-8")).hexdigest()
    return {
        "title": _clean(title)[:240],
        "summary": _clean(summary)[:5000],
        "source_name": source_name,
        "source_url": source_url or None,
        "source_id": str(source_id) if source_id is not None else None,
        "deduplication_key": key,
        "source_payload": payload or {},
        "attribution": attribution or {},
        "topic_metadata": metadata or {},
        "status": "candidate",
    }


def _wikipedia(section, limit):
    queries = WIKI_QUERIES[section]
    results = []
    for query in queries:
        data = _get(WIKI, {"action":"query","format":"json","list":"search","srsearch":query,"srlimit":min(10,limit),"srprop":"snippet"})
        for item in data.get("query", {}).get("search", []):
            title = _clean(item.get("title"))
            if not title:
                continue
            url = "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))
            results.append(_topic(title, _clean(item.get("snippet")), "Wikipedia", url,
                                  item.get("pageid"), {"search_query":query},
                                  {"page_id":item.get("pageid"),"search_snippet":_clean(item.get("snippet"))}))
            if len(results) >= limit:
                break
        if len(results) >= limit:
            break
    page_ids=[str(row["source_id"]) for row in results if row.get("source_id")]
    if page_ids:
        try:
            extracts=_get(WIKI,{"action":"query","format":"json","pageids":"|".join(page_ids),
                                "prop":"extracts","explaintext":1,"exsectionformat":"plain"})
            pages=(extracts.get("query") or {}).get("pages") or {}
            for row in results:
                page=pages.get(str(row["source_id"])) or {}
                extract=_clean(page.get("extract"))[:9000]
                if extract:
                    row["summary"]=extract[:1800]
                    row["source_payload"]["page_extract"]=extract
        except (requests.RequestException, ValueError, KeyError):
            pass
    return results


def _agora(section, limit):
    from pathlib import Path
    from agora_rss_collector import fetch_feed
    registry = json.loads((Path(__file__).resolve().parents[1] / "agora_sources.json").read_text(encoding="utf-8"))
    scope = "hungary" if section == "agora_hungary" else "international"
    sources = [s for s in registry.get("sources", []) if s.get("scope") == scope and s.get("status") == "candidate"]
    results = []
    failures = []
    for source in sources:
        try:
            for item in fetch_feed(source):
                if not item.get("published_at"):
                    continue
                try:
                    published=datetime.fromisoformat(item["published_at"].replace("Z","+00:00"))
                except (TypeError,ValueError):
                    continue
                if published < datetime.now(timezone.utc)-__import__("datetime").timedelta(days=7):
                    continue
                results.append(_topic(item["title"], item.get("summary") or "", item["source_name"],
                                      item["url"], item.get("candidate_id"),
                                      {"published_at":item["published_at"],"language":item.get("language"),
                                       "scope":scope,"publisher_code":item.get("source_code")},
                                      {"feed_item":item}))
        except Exception as exc:
            failures.append({"source":source.get("code"),"error":str(exc)[:300]})
    results.sort(key=lambda x: (x["topic_metadata"].get("published_at") or ""), reverse=True)
    # Preserve source diversity before filling remaining slots by recency.
    selected=[]; seen=set()
    for item in results:
        if item["source_name"] not in seen:
            selected.append(item); seen.add(item["source_name"])
        if len(selected)>=limit: break
    if len(selected)<limit:
        selected_ids={x["deduplication_key"] for x in selected}
        selected.extend(x for x in results if x["deduplication_key"] not in selected_ids) 
    for item in selected[:limit]:
        item["topic_metadata"]["collector_failures"]=failures
    return selected[:limit]


def _research(limit):
    data = _get(OPENALEX, {"search":"climate technology medicine physics artificial intelligence","filter":"from_publication_date:2025-01-01","sort":"publication_date:desc","per-page":min(50,limit)})
    results=[]
    for work in data.get("results",[]):
        title=_clean(work.get("title"))
        doi=work.get("doi")
        url=doi or (work.get("primary_location") or {}).get("landing_page_url")
        if not title or not url: continue
        authors=[(a.get("author") or {}).get("display_name") for a in work.get("authorships",[])[:8]]
        primary=work.get("primary_location") or {}
        source_name=((primary.get("source") or {}).get("display_name") or "OpenAlex")
        inverted=work.get("abstract_inverted_index") or {}
        abstract=""
        if isinstance(inverted,dict):
            positions={}
            for word,indices in inverted.items():
                for position in indices or []:
                    positions[int(position)]=word
            abstract=" ".join(positions[index] for index in sorted(positions))
        summary=abstract[:1800] or ("Megjelenés éve: "+str(work["publication_year"]) if work.get("publication_year") else "")
        results.append(_topic(title,summary,source_name,url,work.get("id"),
            {"doi":doi,"publication_year":work.get("publication_year"),
            "publication_type":work.get("type"),"journal":source_name,"authors":[x for x in authors if x]},
            {"openalex_id":work.get("id"),"abstract":abstract[:9000]}))
    return results


def _art(limit):
    data=_get(COMMONS,{"action":"query","format":"json","generator":"search","gsrsearch":"filetype:bitmap featured pictures painting sculpture","gsrnamespace":6,"gsrlimit":min(20,limit),"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1200})
    pages=(data.get("query") or {}).get("pages") or {}
    results=[]
    for page in pages.values():
        info=(page.get("imageinfo") or [{}])[0]
        meta=info.get("extmetadata") or {}
        def val(key): return _clean((meta.get(key) or {}).get("value"))
        title=_clean(page.get("title","").replace("File:",""))
        file_url=info.get("descriptionurl")
        image_url=info.get("thumburl") or info.get("url")
        if not title or not file_url: continue
        author=val("Artist"); license_name=val("LicenseShortName"); license_url=val("LicenseUrl")
        attribution={"image":{"source_url":image_url,"author":author,"license":license_name,
                              "license_url":license_url,"attribution_required":True,
                              "image_reusable":bool(image_url and image_url.startswith("https://") and author and license_name and license_url.startswith("https://"))}}
        results.append(_topic(title, val("ImageDescription") or val("ObjectName") or "Kiemelt kép a Wikimedia Commons gyűjteményéből.",
            "Wikimedia Commons",file_url,page.get("pageid"),{"image_url":image_url,"artist":val("Artist"),
            "license":val("LicenseShortName"),"license_url":val("LicenseUrl")},{"commons_page_id":page.get("pageid")},attribution))
    return results


def _music(limit):
    eras=["popular songs 1980s","popular songs 1990s","popular songs 2000s","popular songs 2010s","popular songs 2020s","classic rock soul pop hits"]
    query=eras[datetime.now(timezone.utc).date().toordinal()%len(eras)]
    data=_get("https://itunes.apple.com/search",{"term":query,"entity":"song","country":"HU","limit":min(50,limit*5)})
    results=[]
    for track in data.get("results",[]):
        title=_clean(track.get("trackName")); artist=_clean(track.get("artistName")); url=track.get("trackViewUrl")
        if not title or not artist or not url: continue
        results.append(_topic(title+" — "+artist,
            "Műfaj: "+str(track.get("primaryGenreName") or "nincs megadva")+". Album: "+str(track.get("collectionName") or "nincs megadva"),
            "Apple iTunes Search",url,track.get("trackId"),
            {"track_name":title,"artist_name":artist,"genre":track.get("primaryGenreName"),
             "release_date":track.get("releaseDate"),"album":track.get("collectionName")},
            {"itunes_track":track}))
        if len(results)>=limit: break
    return results


def _life(limit):
    data=_get(GBIF+"/species/search",{"q":"animal","rank":"SPECIES","status":"ACCEPTED","limit":min(100,limit*10)})
    results=[]
    for row in data.get("results",[]):
        name=row.get("scientificName") or row.get("canonicalName")
        if not name or not row.get("key"): continue
        results.append(_topic(name,row.get("vernacularName") or "Elfogadott GBIF taxonrekord.",
            "GBIF", "https://www.gbif.org/species/"+str(row["key"]),row["key"],
            {"scientific_name":name,"common_name":row.get("vernacularName"),"rank":row.get("rank"),"taxon_key":row["key"]},
            {"gbif_taxon":row}))
        if len(results)>=limit: break
    return results


def _exoplanets(limit):
    query="select top "+str(min(50,limit*4))+" pl_name,hostname,discoverymethod,disc_year,pl_rade,pl_bmasse,pl_orbper,pl_eqt from pscomppars where pl_name is not null and pl_rade is not null order by disc_year desc"
    rows=requests.get(NASA_TAP,params={"query":query,"format":"json"},headers=ROOT_HEADERS,timeout=60)
    rows.raise_for_status()
    results=[]
    for row in rows.json():
        name=row.get("pl_name")
        if not name: continue
        url="https://exoplanetarchive.ipac.caltech.edu/overview/"+quote(name, safe="")
        results.append(_topic(name,"Gazdacsillag: "+str(row.get("hostname") or "ismeretlen")+
            "; felfedezés: "+str(row.get("disc_year") or "ismeretlen"),
            "NASA Exoplanet Archive",url,name,{"host_star":row.get("hostname"),"discovery_method":row.get("discoverymethod"),
            "discovery_year":row.get("disc_year"),"radius_earth":row.get("pl_rade"),"mass_earth":row.get("pl_bmasse"),
            "orbital_period_days":row.get("pl_orbper"),"equilibrium_temperature_k":row.get("pl_eqt")},{"nasa_exoplanet":row}))
        if len(results)>=limit: break
    return results


def _creative(section,limit):
    today=datetime.now(timezone.utc).date().isoformat()
    results=[]
    if section=="cisa_daily_challenge":
        return [_topic(title, "CISA/ISACA témakör: "+domain, "ISACA / CISA editorial reference", url,
                       "cisa:"+domain,{"domain":domain,"topic_type":"scenario_seed"},{"seed":title}) for title,domain,url in CISA_SEEDS[:limit]]
    if section=="what_if":
        from what_if_collector import FILMS
        films=[film for film in FILMS if 1990<=int(film[1])<=2026]
        start=datetime.now(timezone.utc).date().toordinal()%len(films)
        for index in range(min(limit,len(films))):
            film,year=films[(start+index)%len(films)]
            title=f"{film} ({year}) – Mi lett volna, ha?"
            url="https://en.wikipedia.org/wiki/"+quote(film.replace(" ","_"))
            results.append(_topic(title,film+" ("+str(year)+") — alternatív történelmi kiindulópont.",
                "Wikipedia film reference",url,"film:"+film,{"film_title":film,"film_year":year},
                {"editorial_seed":title,"film_title":film,"film_year":year}))
        return results
    if section=="vs":
        from vs_collector import DUELS
        start=datetime.now(timezone.utc).date().toordinal()%len(DUELS)
        for index in range(min(limit,len(DUELS))):
            duel=DUELS[(start+index)%len(DUELS)]
            title=f"{duel['a']} vs. {duel['b']}"
            results.append(_topic(title,"Kiegyensúlyozott összevetés: "+duel["a"]+" és "+duel["b"]+". Nincs előre kijelölt győztes.",
                "World Shards VS duel catalogue",None,duel["key"],
                {"competitors":[duel["a"],duel["b"]],"continuity_a":duel.get("av"),"continuity_b":duel.get("bv")},
                {"duel":duel}))
        return results
    if section=="team_up":
        from copy import deepcopy
        from team_up_collector import UNIVERSES,CHALLENGE_VARIANTS,TOKEN_BUDGET,TEAM_SIZE,TIER_DESCRIPTIONS,validate_payload
        start=datetime.now(timezone.utc).date().toordinal()%len(UNIVERSES)
        for index in range(min(limit,len(UNIVERSES))):
            universe=deepcopy(UNIVERSES[(start+index)%len(UNIVERSES)])
            threat=deepcopy(universe["threats"][index%len(universe["threats"])])
            variant=deepcopy(CHALLENGE_VARIANTS[index%len(CHALLENGE_VARIANTS)])
            characters=[{**character,"universe_id":universe["id"]} for character in universe["characters"]]
            threat["universe_id"]=universe["id"]
            payload={"universe":{"id":universe["id"],"franchise":universe["franchise"],
                "label":universe["label"],"continuity":universe["continuity"]},
                "threat":threat,"variant":variant,"challenge_id":f"manual:{universe['id']}:{threat['id']}:{variant['id']}",
                "characters":characters,"token_budget":TOKEN_BUDGET,"team_size":TEAM_SIZE,
                "tier_descriptions":dict(TIER_DESCRIPTIONS),"no_solution":True}
            validate_payload(payload)
            title=f"TEAM UP: {universe['label']} – {threat['name']}"
            summary=f"Állíts össze öt karakterből álló csapatot {universe['label']} világából, legfeljebb 10 zsetonért."
            results.append(_topic(title,summary,"World Shards – Team UP universe catalogue",None,
                payload["challenge_id"],{"universe":universe["label"],"continuity":universe["continuity"],
                "team_size":TEAM_SIZE,"token_budget":TOKEN_BUDGET,"character_count":len(characters)},
                {"team_up":payload}))
        return results
    if section=="captain_bridge":
        from captain_bridge_collector import SCENARIOS
        start=datetime.now(timezone.utc).date().toordinal()%len(SCENARIOS)
        for index in range(min(limit,len(SCENARIOS))):
            scenario=SCENARIOS[(start+index)%len(SCENARIOS)]
            title=f"{scenario['universe']}: {scenario['vessel']} – parancsnoki dilemma"
            results.append(_topic(title,scenario["seed"],"World Shards – Captain Bridge scenario catalogue",None,
                scenario["key"],{"universe":scenario["universe"],"vessel":scenario["vessel"],"role":scenario["role"]},
                {"scenario":scenario}))
        return results
    if section=="monster_hunt":
        from monster_hunt_collector import build_daily_game
        monsters=("A baziliszkusz","A mocsári lidérc","A hegyi troll","A sárkányfióka","Az árnyfaló")
        for index,name in enumerate(monsters[:limit]):
            game=build_daily_game(today+"-"+str(index))["monster_hunt"]
            results.append(_topic(name+" – napi szörnyvadászat",
                "Harcos, Mágus és Tolvaj osztály: három külön dobás, támadások és nyerő kombinációk.",
                "World Shards – Napi szörnyvadászat játékszabály",None,
                "monster:"+today+":"+str(index),{"monster_name":name,"classes":["Harcos","Mágus","Tolvaj"]},
                {"game":game,"monster_name":name}))
        return results
    seeds=CREATIVE_SEEDS.get(section,[])
    for index,seed in enumerate(seeds[:limit]):
        title,universe=seed
        results.append(_topic(title,universe,"World Shards szerkesztőségi témamag",None,
            section+":"+str(index),{"universe":universe},{"editorial_seed":title}))
    return results


def collect_section_topics(section_code, limit=5):
    """Return normalized topic rows for one section; never writes to the database."""
    if not isinstance(limit,int) or limit<1 or limit>10:
        raise ValueError("A témagyűjtés darabszáma 1 és 10 közötti egész szám lehet.")
    if section_code in ("agora_hungary","agora_world"): rows=_agora(section_code,limit)
    elif section_code=="research_frontier": rows=_research(limit)
    elif section_code=="art_of_the_day": rows=_art(limit)
    elif section_code=="music_of_the_day": rows=_music(limit)
    elif section_code=="world_explorer_life": rows=_life(limit)
    elif section_code=="world_explorer_exoplanets": rows=_exoplanets(limit)
    elif section_code in WIKI_QUERIES: rows=_wikipedia(section_code,limit)
    elif section_code in CREATIVE_SEEDS or section_code=="cisa_daily_challenge": rows=_creative(section_code,limit)
    else:
        raise ValueError("Ehhez a rovathoz még nincs önálló gyűjtő; használj kézi témarögzítést.")
    for row in rows[:limit]:
        row["section_code"] = section_code
        row["deduplication_key"] = hashlib.sha256((section_code + "|" + row["deduplication_key"]).encode("utf-8")).hexdigest()
    return rows[:limit]
