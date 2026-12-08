"""Gemini editorial gate for selecting genuinely newsworthy international events."""

import json
import logging

from agora_gemini_engine import GeminiError

LOGGER = logging.getLogger(__name__)


def _primary_source_article(event):
    """Return one deterministic, attributable original article for this event."""
    return next((
        article for article in (event.get("articles") or [])
        if isinstance(article, dict)
        and (article.get("source_name") or article.get("source_code"))
        and str(article.get("url") or "").startswith(("https://", "http://"))
    ), None)


NEWS_SELECTION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "selected_event_id": {"type": "STRING"},
        "internal_rationale": {"type": "STRING"},
        "excluded_candidates": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "event_id": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["event_id", "reason"],
            },
        },
    },
    "required": ["selected_event_id", "internal_rationale", "excluded_candidates"],
}


INTERNATIONAL_NEWS_SYSTEM = """
Te vagy a WORLD SHARDS nemzetközi kiadványának szigorú hírszerkesztője.
A feladatod NEM a legfrissebb vagy legtöbb portál által közölt tétel kiválasztása,
hanem annak eldöntése, hogy a jelöltek közül melyik érdemel helyet egy igényes,
nemzetközi tájékozottságot és műveltséget bővítő világmagazinban.

ALAPELV:
Csak olyan eseményt válassz, amely érdemben segít megérteni a világban zajló
politikai, gazdasági, tudományos, technológiai, biztonságpolitikai vagy társadalmi
folyamatokat. A hírportálon való megjelenés, a frissesség, a kattintásvadász cím
vagy a sok ismételt közlés önmagában nem jelent hírértéket.

KÖTELEZŐ KIZÁRÁSOK:
- Sport minden formája: eredmények, mérkőzések, bajnokságok, átigazolások,
  sportolói hírek, sportüzlet és sportbotrányok.
- Hírességek halála, gyászjelentések, nekrológok és megemlékezések.
- Hírességek magánélete, celebhírek és bulvár.
- Zenekarok, előadók, albumok, koncertek, turnék és a szórakoztatóipar
  hétköznapi hírei (például Duran Duran-hírek, zenekari jubileumok,
  új albumok, fellépések vagy turnék).
- Helyi, kerületi, települési, önkormányzati és városrészi ügyek
  (például Budapest XII. kerületének mindennapi hírei).
- Kizárólag magyarországi vonatkozású események: magyar belpolitika,
  hazai pártpolitika, kizárólag magyar gazdasági, kulturális, tudományos,
  önkormányzati vagy helyi fejlemények.
- Jelentéktelen nyilatkozatok, rutinpolitikai üzengetések, vállalati PR,
  termékpromóciók és következmény nélküli apró történések.

MAGYAR VONATKOZÁS KIVÉTELE:
Magyarország vagy magyar szereplő csak akkor jelenhet meg a nemzetközi
kiadványban, ha az eseménynek önálló, bizonyítható és jelentős nemzetközi
dimenziója van (például EU- vagy NATO-szintű döntés, több országot érintő
geopolitikai fejlemény, vagy nemzetközi jelentőségű tudományos eredmény).
A puszta külföldi említés vagy egy magyar szereplő jelenléte nem elég.

ELSŐDLEGESEN KERESENDŐ TÉMÁK:
- geopolitika, nagyhatalmi politika, diplomácia és nemzetközi kapcsolatok;
- háborúk, fegyveres konfliktusok, katonai fejlemények és biztonságpolitika;
- világgazdaság, globális pénzügyek, kereskedelem, piacok és rendszerszintű
  vállalati vagy iparági változások;
- tudományos felfedezések, jelentős kutatási eredmények és áttörések;
- technológia, mesterséges intelligencia, informatika és kiberbiztonság;
- űrkutatás, csillagászat és alapkutatás;
- energia, klímaváltozás, környezetvédelem és természeti rendszerek;
- jelentős társadalmi, demográfiai és civilizációs változások;
- nemzetközi jelentőségű politikai, jogi és intézményi fejlemények.

ÉRTÉKELÉSI KÉRDÉSEK:
1. Mi változott ténylegesen, és miért fontos?
2. Milyen országokra, emberekre, intézményekre vagy globális folyamatokra hat?
3. Van-e érdemi következménye a helyi közösségen túl?
4. Új, ellenőrizhető információt ad-e a világról?
5. Egy tájékozott olvasó számára megér-e 2-3 perc figyelmet?

VÁLASZTÁSI SZABÁLYOK:
- A jelöltek közül legfeljebb egy eseményt válassz.
- A recent_agora_events az előző kiadásokban már feldolgozott eseményeket tartalmazza. Ezeket eseményazonosság alapján hasonlítsd össze, ne pusztán a cím alapján. Ugyanannak a balesetnek, támadásnak, politikai döntésnek vagy más konkrét történésnek a másnapi következménye, újabb áldozata vagy helyzetjelentése nem új téma; ne válaszd ki újra. Csak valóban önálló, új esemény választható. Egy korábbi esemény későbbi fejleménye is csak akkor térhet vissza, ha rendkívüli, önálló fordulat történt, amely önmagában is kiemelkedő közérdekű jelentőségű, és ezt az indoklásban megnevezed.
- A hírértéket a hatás nagysága, érintettek köre, intézményi vagy rendszerszintű következmény, visszafordíthatatlanság és nemzetközi/magyar közérdek alapján mérd; az olvasottság önmagában nem hírérték. Csak olyan eseményt válassz, amelyhez egy kiadó egy ellenőrizhető eredeti cikk-URL-je rendelkezésre áll. Egyetlen forrás ellenőrzése elegendő; második forrás keresése vagy ellenőrzése nem követelmény.
- Ha egyik sem üti meg a fenti mércét, selected_event_id legyen üres karakterlánc.
- Ne válassz csak azért eseményt, hogy a kiadvány mindenképpen megteljen.
- Kizárólag a megadott event_id értékek közül választhatsz.
- Ne következtess hiányzó tényekre, ne találj ki nem szereplő részleteket.
- Az excluded_candidates mezőben röviden indokold a kizárt jelölteket.
- Az internal_rationale és a kizárási indoklás belső szerkesztőségi adat, nem publikációs szöveg.
- Kizárólag a megadott JSON-sémának megfelelő választ adj.
""".strip()


def _normalize_selection_fields(result, allowed_ids, scope):
    if not isinstance(result, dict):
        raise GeminiError(f"A {scope} hírszerkesztő nem JSON-objektumot adott.")
    selected_id = str(result.get("selected_event_id") or "").strip()
    if selected_id and selected_id not in allowed_ids:
        raise GeminiError(f"A {scope} hírszerkesztő a jelöltlistán kívüli eseményazonosítót választott.")
    rationale = str(result.get("internal_rationale") or "").strip()
    if not rationale:
        rationale = "A kiválasztás a jelöltek ellenőrizhetősége, közérdekű jelentősége és forrásminősége alapján történt."
    raw_excluded = result.get("excluded_candidates")
    if not isinstance(raw_excluded, list):
        LOGGER.warning(
            "AGORA %s: a modell kizárási indoklásai hibás formátumúak; üres belső listával folytatom.",
            scope,
        )
        raw_excluded = []
    excluded = []
    for item in raw_excluded:
        if not isinstance(item, dict):
            continue
        event_id = str(item.get("event_id") or "").strip()
        reason = str(item.get("reason") or "").strip()
        if event_id in allowed_ids and reason:
            excluded.append({"event_id": event_id, "reason": reason})
    return selected_id, rationale, excluded


def select_international_news_event(candidates, client, recent_events=None):
    """Select at most one qualifying event; an empty ID means publish no item."""
    candidates = [
        item for item in candidates
        if isinstance(item, dict) and item.get("event_id")
    ]
    if not candidates:
        return {
            "selected_event_id": "",
            "internal_rationale": "Nincs értékelhető nemzetközi jelölt.",
            "excluded_candidates": [],
            "status": "no_candidates",
        }

    compact = []
    allowed_ids = set()
    for event in candidates:
        event_id = str(event["event_id"])
        if event_id in allowed_ids:
            continue
        allowed_ids.add(event_id)
        compact.append({
            "event_id": event_id,
            "title": event.get("representative_title") or event.get("title"),
            "scope": event.get("scope"),
            "latest_published_at": event.get("latest_published_at"),
            "articles": [
                {
                    "publisher": article.get("source_name") or article.get("source_code"),
                    "url": article.get("url"),
                    "title": article.get("title"),
                    "published_at": article.get("published_at"),
                    "summary": str(article.get("summary") or "")[:360],
                }
                for article in [_primary_source_article(event)] if article
            ],
        })

    result = client.generate_json(
        INTERNATIONAL_NEWS_SYSTEM,
        {"edition": "international", "candidates": compact,
         "recent_agora_events": list(recent_events or [])},
        NEWS_SELECTION_SCHEMA,
    )
    selected_id, rationale, excluded = _normalize_selection_fields(result, allowed_ids, "nemzetközi")
    return {
        "selected_event_id": selected_id,
        "internal_rationale": rationale,
        "excluded_candidates": excluded,
        "candidate_count": len(compact),
        "status": "selected" if selected_id else "no_qualifying_news",
        "publishing": False,
    }


HUNGARIAN_NEWS_SYSTEM = """
Te vagy a WORLD SHARDS MAGYAR AGORA szigorú hírszerkesztője.
A jelöltek közül azt a Magyarországhoz közvetlenül kapcsolódó eseményt válaszd,
amelynek a legnagyobb közérdekű jelentősége, hírértéke és ellenőrizhetősége van.

Értékelési szempontok: tényleges következmény, közérdekűség, aktualitás,
újdonság és a rendelkezésre álló tények minősége. A valódi jelentőség fontosabb a kattintottságnál, a források
számánál és a puszta frissességnél; részesítsd előnyben az országos vagy
rendszerszintű következményekkel járó eseményeket. Nincs politikai kvóta, bal-jobb egyensúly, kormány-ellenzék
arány vagy politikai irányultság szerinti súlyozás. A recent_agora_events mezőben
szereplő előző kiadások eseményeit eseményazonosság alapján kerüld: egy vonatbaleset
másnapi halálos áldozata vagy újabb helyzetjelentése nem új AGORA-téma. A hír tényellenőrzéséhez egyetlen kiválasztott, ellenőrizhető eredeti cikkforrás elegendő.

Választható témák: magyar közélet és intézmények, gazdaság, társadalom,
jog, tudomány, technológia, oktatás, egészségügy, kultúra, környezet,
infrastruktúra, biztonságpolitika és minden más jelentős magyar vonatkozású
fejlemény. A kiválasztáshoz egy kiadó és egy elérhető eredeti cikk-URL szükséges; további forrás nem követelmény. A pusztán helyi, jelentéktelen, promóciós, bulvár- vagy
kattintásvadász történeteket zárd ki. Sport- és celebhírek nem választhatók.

Legfeljebb egy eseményt válassz. Ha egyik jelölt sem éri el a mércét,
a selected_event_id legyen üres karakterlánc; ne töltsd fel a rovatot
gyenge hírrel. Kizárólag a megadott event_id értékek közül választhatsz.
Ne találj ki tényt. Az indoklás belső szerkesztőségi adat.
Kizárólag a megadott JSON-sémának megfelelő választ adj.
""".strip()


def select_hungarian_news_event(candidates, client, recent_events=None):
    """Gemini editorial gate for the Hungary-focused AGORA section."""
    candidates = [
        item for item in candidates
        if isinstance(item, dict)
        and item.get("event_id")
        and item.get("scope") == "hungary"
    ]
    if not candidates:
        return {
            "selected_event_id": "",
            "internal_rationale": "Nincs értékelhető magyar jelölt.",
            "excluded_candidates": [],
            "status": "no_candidates",
        }

    compact = []
    allowed_ids = set()
    for event in candidates:
        event_id = str(event["event_id"])
        if event_id in allowed_ids:
            continue
        allowed_ids.add(event_id)
        compact.append({
            "event_id": event_id,
            "title": event.get("representative_title") or event.get("title"),
            "latest_published_at": event.get("latest_published_at"),
            "articles": [
                {
                    "publisher": article.get("source_name") or article.get("source_code"),
                    "url": article.get("url"),
                    "title": article.get("title"),
                    "published_at": article.get("published_at"),
                    "summary": str(article.get("summary") or "")[:360],
                }
                for article in (event.get("articles") or [])[:3]
            ],
        })

    result = client.generate_json(
        HUNGARIAN_NEWS_SYSTEM,
        {"edition": "hungarian", "candidates": compact,
         "recent_agora_events": list(recent_events or [])},
        NEWS_SELECTION_SCHEMA,
    )
    selected_id, rationale, excluded = _normalize_selection_fields(result, allowed_ids, "magyar")
    return {
        "selected_event_id": selected_id,
        "internal_rationale": rationale,
        "excluded_candidates": excluded,
        "candidate_count": len(compact),
        "status": "selected" if selected_id else "no_qualifying_news",
        "publishing": False,
    }
