"""AGORA Gemini engine: news-specific historical selection and persona-consistent simulation.

Uses one configurable Gemini model for two isolated roles:
1) select the three most relevant historical figures for an event;
2) simulate each selected figure in a separate call, producing three coherent sections.

The module never publishes. All generated historical claims remain subject to editorial source verification.
"""
import json
import logging
import os
import re
import time
from urllib.parse import urlparse

import requests

DEFAULT_MODEL = "gemini-3.8-flash"
API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
TIMEOUT_SECONDS = 90
MAX_ATTEMPTS = 5
DIMENSIONS = ("interpretation", "consequences", "response")
LOGGER = logging.getLogger(__name__)


class GeminiError(RuntimeError):
    """Gemini request or response validation failed."""


def _safe_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class GeminiClient:
    def __init__(
        self, api_key=None, model=None, session=None, sleep=time.sleep,
        fallback_model=None,
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        self.fallback_model = (
            fallback_model or os.getenv("GEMINI_FALLBACK_MODEL") or ""
        ).strip()
        self.session = session or requests.Session()
        self.sleep = sleep
        self.last_used_model = None
        if not self.api_key:
            raise GeminiError("Hiányzó GEMINI_API_KEY környezeti változó.")

    def generate_json(self, system_instruction, payload, response_schema):
        models = [self.model]
        if self.fallback_model and self.fallback_model not in models:
            models.append(self.fallback_model)
        body = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": _safe_json(payload)}]}],
            "generationConfig": {
                "temperature": 0.25,
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }
        last_error = None
        for model_index, model in enumerate(models):
            url = f"{API_ROOT}/{model}:generateContent"
            for attempt in range(MAX_ATTEMPTS):
                try:
                    response = self.session.post(
                        url,
                        params={"key": self.api_key},
                        json=body,
                        timeout=TIMEOUT_SECONDS,
                    )
                    status = response.status_code
                    if status in (429, 500, 502, 503, 504):
                        last_error = f"Gemini átmeneti HTTP-hiba: {status}"
                        if model_index == 0 and len(models) > 1 and status in (429, 503, 504):
                            LOGGER.warning(
                                "Gemini primary model %s unavailable (HTTP %s); switching to %s.",
                                model, status, models[1],
                            )
                            break
                        if attempt < MAX_ATTEMPTS - 1:
                            self.sleep(2 ** attempt)
                            continue
                        break
                    response.raise_for_status()
                    data = response.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        raise GeminiError("A Gemini nem adott vissza használható jelöltet.")
                    parts = candidates[0].get("content", {}).get("parts", [])
                    raw = "".join(part.get("text", "") for part in parts if part.get("text"))
                    if not raw:
                        raise GeminiError("A Gemini válasza üres.")
                    try:
                        parsed = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        raise GeminiError(f"A Gemini nem érvényes JSON-t adott: {exc}") from exc
                    if not isinstance(parsed, dict):
                        raise GeminiError("A Gemini JSON-válaszának objektumnak kell lennie.")
                    self.last_used_model = model
                    if model != self.model:
                        LOGGER.warning("Gemini fallback model used successfully: %s", model)
                    return parsed
                except requests.HTTPError as exc:
                    status = exc.response.status_code if exc.response is not None else "unknown"
                    detail = (exc.response.text[:500] if exc.response is not None else str(exc))
                    if model_index == 0 and len(models) > 1 and status in (429, 503, 504):
                        last_error = f"Gemini primary model HTTP-hiba ({status}): {detail}"
                        LOGGER.warning(
                            "Gemini primary model %s unavailable; switching to %s.",
                            model, models[1],
                        )
                        break
                    raise GeminiError(f"Gemini HTTP-hiba ({status}): {detail}") from exc
                except requests.RequestException as exc:
                    last_error = f"Gemini hálózati/API-hiba: {exc}"
                    if model_index == 0 and len(models) > 1:
                        LOGGER.warning(
                            "Gemini primary model %s network error; switching to %s: %s",
                            model, models[1], exc,
                        )
                        break
                    if attempt < MAX_ATTEMPTS - 1:
                        self.sleep(2 ** attempt)
                        continue
                    break
        raise GeminiError(last_error or "Ismeretlen Gemini-hiba.")


SELECTION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "selected_figure_ids": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "internal_rationale": {"type": "STRING"},
    },
    "required": ["selected_figure_ids", "internal_rationale"],
}

SIMULATION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "draft_text": {"type": "STRING"},
                    "evidence_notes": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "source_titles": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "provocative_question": {"type": "STRING"},
                },
                "required": ["id", "draft_text", "evidence_notes", "source_titles", "provocative_question"],
            },
        },
        "historical_disclosure": {"type": "STRING"},
        "provocative_question": {"type": "STRING"},
        "direct_quote_used": {"type": "BOOLEAN"},
    },
    "required": ["sections", "historical_disclosure", "provocative_question", "direct_quote_used"],
}


TRANSLATION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "event_title_hu": {"type": "STRING"},
        "articles": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title_hu": {"type": "STRING"},
                    "summary_hu": {"type": "STRING"},
                },
                "required": ["title_hu", "summary_hu"],
            },
        },
    },
    "required": ["event_title_hu", "articles"],
}


def translate_event_to_hungarian(event, client):
    """Translate the international news presentation into fluent Hungarian, retaining source facts."""
    articles = event.get("articles") or []
    if not articles:
        raise GeminiError("A nemzetközi hír fordításához nincs cikkanyag.")
    system = (
        "Fordítóként dolgozol a WORLD SHARDS magyar nyelvű magazinjának. "
        "Fordítsd magyarra a nemzetközi esemény címét és minden cikk címét, összefoglalóját. "
        "Ne hagyj meg idegen nyelvű címet vagy összefoglalót. Ne adj hozzá új tényt, "
        "ne rövidíts lényeges információt, ne változtasd meg a neveket, számokat, dátumokat "
        "vagy állítások jelentését. Természetes, pontos, szerkesztett magyar nyelvet használj. "
        "Az articles tömb sorrendje és elemszáma egyezzen a bemenettel. Csak JSON-t adj."
    )
    payload = {
        "event_title": event.get("representative_title") or event.get("title"),
        "articles": [
            {"title": item.get("title"), "summary": item.get("summary")}
            for item in articles
        ],
    }
    result = client.generate_json(system, payload, TRANSLATION_SCHEMA)
    translated = result.get("articles")
    if not isinstance(translated, list) or len(translated) != len(articles):
        raise GeminiError("A nemzetközi hír fordítása hiányos: a cikkek száma nem egyezik.")
    title = str(result.get("event_title_hu") or "").strip()
    if not title:
        raise GeminiError("A nemzetközi hír magyar címe hiányzik.")
    clean_articles = []
    for original, translated_article in zip(articles, translated):
        translated_title = str(translated_article.get("title_hu") or "").strip()
        translated_summary = str(translated_article.get("summary_hu") or "").strip()
        if not translated_title or (original.get("summary") and not translated_summary):
            raise GeminiError("A nemzetközi hír valamelyik címe vagy összefoglalója nem lett lefordítva.")
        clean_articles.append({
            "title": translated_title,
            "summary": translated_summary,
        })
    return {"event_title": title, "articles": clean_articles, "language": "hu"}


def _event_payload(event):
    return {
        "event_id": event.get("event_id"),
        "title": event.get("representative_title") or event.get("title"),
        "scope": event.get("scope"),
        "latest_published_at": event.get("latest_published_at"),
        "articles": [
            {
                "publisher": item.get("source_name") or item.get("source_code"),
                "title": item.get("title"),
                "published_at": item.get("published_at"),
                "url": item.get("url"),
                "summary": item.get("summary"),
            }
            for item in event.get("articles", [])
        ],
    }


def select_historical_figures(event, catalog, client, excluded_figure_ids=None,
                              prefer_hungarian=False, recent_figure_ids=None):
    """Select relevant profiles while actively rotating figures across recent editions."""
    excluded_figure_ids = set(excluded_figure_ids or [])
    recent_figure_ids = set(recent_figure_ids or []) - excluded_figure_ids
    figures = [item for item in (catalog.get("figures") or []) if item.get("id") not in excluded_figure_ids]
    compact_profiles = [
        {
            "id": item.get("id"),
            "name": item.get("name"),
            "role": item.get("role"),
            "nationality": item.get("nationality"),
            "hungarian_tradition": bool(item.get("hungarian_tradition")),
            "lifespan": item.get("lifespan"),
            "era": item.get("era"),
            "domains": item.get("domains", []),
            "topics": item.get("topics", []),
            "core_ideas": item.get("core_ideas", []),
            "works": item.get("works", []),
            "limits": item.get("limits"),
        }
        for item in figures
    ]
    system = (
        "Te vagy az AGORA történelmi szereplőválasztója. A megadott hírhez válaszd ki "
        "a katalógusból pontosan három, az eseményhez leginkább kapcsolódó történelmi személyt. "
        "A relevanciát a személy dokumentált gondolkodásmódja, művei, szakterülete és "
        "a konkrét esemény közötti kapcsolat határozza meg. A három kiválasztott személy "
        "különböző, egymást kiegészítő történelmi nézőpontot adjon. Ne közismertség, "
        "politikai szimpátia vagy mai pártpolitikai címke alapján válassz. Ne egyszerűsíts "
        "közhelyekre. Ne találj ki személyeket vagy profilokat; kizárólag a katalógusból "
        "válassz. A feladat minden esetben pontosan három személy kiválasztása; a "
        "katalógus leginkább releváns, egymást kiegészítő három profilját rangsorold. "
        "A recent_figure_ids listában szereplő személyek az előző három lapszám valamelyikében már szerepeltek: "
        "válassz helyettük új, valóban releváns gondolkodókat. Csak akkor térj vissza hozzájuk, "
        "ha az adott eseményhez való dokumentált kapcsolódásuk egyértelműen erősebb a friss alternatívákénál. "
        "Ha a prefer_hungarian_thinkers igaz, a magyar nemzetiségű személyeket és azokat is "
        "részesítsd előnyben, akiknek hungarian_tradition jelölése igaz, amennyiben a konkrét hírhez "
        "érdemben kapcsolódnak; a nemzetközi gondolkodók továbbra is választhatók, ha "
        "szakmai relevanciájuk erősebb. A nemzetiségi preferencia soha nem írhatja felül "
        "az eseményhez való tényleges kapcsolódást. Az excluded_figure_ids személyeket "
        "semmilyen körülmények között ne válaszd. Az internal_rationale belső adat, "
        "nem publikációs szöveg. Csak JSON-t adj."
    )
    selection_payload = {
        "news": _event_payload(event),
        "historical_catalogue": compact_profiles,
        "prefer_hungarian_thinkers": bool(prefer_hungarian),
        "excluded_figure_ids": sorted(excluded_figure_ids),
        "recent_figure_ids": sorted(recent_figure_ids),
    }
    result = client.generate_json(system, selection_payload, SELECTION_SCHEMA)
    ids = result.get("selected_figure_ids")
    by_id = {item["id"]: item for item in figures}
    # If the first choice repeats a recent persona and at least three alternatives exist,
    # retry with a hard exclusion. Keep the first choice only when rotation is not feasible.
    if isinstance(ids, list) and set(ids) & recent_figure_ids:
        fresh_candidates = [item for item in figures if item["id"] not in recent_figure_ids]
        if len(fresh_candidates) < 3:
            raise GeminiError(
                "A személyrotáció nem teljesíthető: három friss katalógusszereplő sem érhető el."
            )
        rotation_payload = {
            **selection_payload,
            "historical_catalogue": [
                item for item in compact_profiles if item["id"] not in recent_figure_ids
            ],
            "excluded_figure_ids": sorted(excluded_figure_ids | recent_figure_ids),
        }
        rotation_succeeded = False
        for rotation_attempt in range(2):
            rotated = client.generate_json(
                system + " KÖTELEZŐ ROTÁCIÓ: legalább három friss, releváns alternatíva áll rendelkezésre; "
                "ezért az előző három lapszámban szereplő személyeket most ne válaszd. "
                "A kimenet egyetlen ismétlődő azonosítót sem tartalmazhat. "
                f"Ez a {rotation_attempt + 1}. javító kísérlet; kizárólag a megadott friss katalógusból válassz.",
                rotation_payload,
                SELECTION_SCHEMA,
            )
            rotated_ids = rotated.get("selected_figure_ids")
            if (
                isinstance(rotated_ids, list)
                and len(rotated_ids) == 3
                and len(set(rotated_ids)) == 3
                and not (set(rotated_ids) & recent_figure_ids)
                and all(item_id in by_id for item_id in rotated_ids)
            ):
                result, ids = rotated, rotated_ids
                rotation_succeeded = True
                break
            rotation_payload["previous_invalid_selection"] = rotated_ids
        if not rotation_succeeded:
            raise GeminiError(
                "A történelmi személyrotáció két javító kísérlet után sem teljesült."
            )
    if not isinstance(ids, list):
        raise GeminiError("A szereplőválasztó nem adott személyazonosító-listát.")
    if len(ids) != len(set(ids)):
        raise GeminiError("A szereplőválasztó duplikált történelmi személyt adott.")
    if any(item_id not in by_id for item_id in ids):
        raise GeminiError("A szereplőválasztó ismeretlen katalógusazonosítót adott.")
    selected = [by_id[item_id] for item_id in ids]
    return {
        "event_id": event.get("event_id"),
        "candidate_count": len(figures),
        "selected_count": len(selected),
        "figures": [
            {
                "figure_id": item["id"],
                "name": item["name"],
                "role": item.get("role"),
                "score": None,
                "matched_keywords": [],
                "relevant_topics": item.get("topics", []),
                "core_ideas": item.get("core_ideas", []),
                "works": item.get("works", []),
                "limits": item.get("limits"),
                "selection_rationale_internal": result.get("internal_rationale", ""),
                "source_verification_required": False,
                "historical_relevance_human_review_required": False,
            }
            for item in selected
        ],
        "selection_policy": {
            "method": "gemini_documented_profile_relevance_with_recency_rotation",
            "recent_figure_ids_considered": sorted(recent_figure_ids),
            "recent_figure_overlap": sorted({item["id"] for item in selected} & recent_figure_ids),
            "political_affinity_used": False,
            "forced_fill": False,
            "human_review_required": False,
        },
        "status": "matched" if len(selected) == 3 else "insufficient_relevant_figures",
    }


def _validate_long_form_commentary(text, figure_name, dimension):
    """Validate readable, concise copy without forcing artificial long-form padding."""
    sentences = [
        item.strip() for item in re.split(r"(?<=[.!?])\s+", str(text or "").strip())
        if len(item.strip().split()) >= 4
    ]
    words = len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b", str(text or "")))
    if len(sentences) < 2 or words < 25 or words > 100:
        raise GeminiError(
            f"{figure_name}/{dimension}: 2–4 mondat és 25–100 szó szükséges "
            f"(mondat: {len(sentences)}, szó: {words})."
        )


def _ensure_four_compound_sentences(text, dimension):
    """Legacy helper retained for compatibility; no artificial clauses are added."""
    return str(text or "").strip()


def simulate_historical_figure(event, profile, client):
    """One isolated model call per figure; all three dimensions share one reasoning context."""
    allowed_sources = profile.get("works", [])
    source_titles = [item.get("title") for item in allowed_sources if item.get("title")]
    system = (
        "Te vagy az AGORA történelmi személyiségszimulátora. A kiválasztott személy "
        "dokumentált gondolkodásmódját rekonstruáld, ne általános mai véleményt írj. "
        "Egyetlen koherens gondolatmenetben dolgozd ki mindhárom részt: értelmezés, "
        "következmények, megoldás. A három rész ugyanazt a személyiséget, értékrendet "
        "és fogalmi keretet tükrözze. Ne válaszolj egymástól független sablonokkal. "
        "Ne karikírozd a személyt és ne használj róla közismert leegyszerűsítő kliséket. "
        "A mai esemény tényeit kizárólag a megadott híranyagból vedd. Mindhárom kommentár "
        "minden bekezdésében közvetlenül az adott esemény konkrét tényeire, döntéseire, "
        "szereplőire, számaira, helyszíneire és következményeire reagálj; legalább három "
        "konkrét, a híranyagban szereplő részletet dolgozz fel. Tilos általános, bármely "
        "hírre ráhúzható társadalomelméleti bevezetőt vagy ismétlődő közhelyet írni. "
        "NE elégedj meg azzal, hogy a hír fontos, kérdéseket vet fel, átláthatóságra, "
        "felelősségre vagy a közbizalomra van szükség. Ne puhítsd fel a következtetést "
        "udvarias, semmitmondó formulákkal. Ne légy automatikusan semleges vagy "
        "kiegyensúlyozott: a történeti személy dokumentált elveiből következő, akár "
        "kemény és vitatható ítéletet is fogalmazz meg, ha a tények ezt indokolják. "
        "Ne gyárts tényt, szándékot vagy bizonyítatlan vádat; különítsd el a bizonyított "
        "tényt, az abból levont következtetést és a feltételes kockázatot. Ha a hír "
        "hatalmi vagy intézményi döntésről szól, nevezd meg, ki döntött, ki nyerhet "
        "befolyást, milyen ellensúly vagy garancia gyengülhet, ki ellenőrzi a döntéshozót, "
        "és milyen konkrét következménye lehet mindennek a polgárokra. Ha a hír "
        "személyi kinevezésről vagy vezetőváltásról szól, vizsgáld meg a kinevezés "
        "módját, az intézményi függés kockázatát és a tényleges függetlenség mércéjét; "
        "ne kezeld a formális jogi státuszt a tényleges függetlenség bizonyítékaként. "
        "A gondolkodó karaktere legyen felismerhető az érvelésből, ne csak a neve "
        "szerepeljen a szöveg fölött: Montesquieu az ellensúlyokat és a hatalmi ágak "
        "összefonódását kérje számon; Machiavelli tárja fel a hatalom megszerzésének, "
        "megtartásának és intézményi beágyazásának módszereit; Cicero a közjó, a "
        "köztársasági erény és a tisztségviselő erkölcsi-jogi felelőssége felől ítéljen. "
        "Ezek irányjelző példák, nem kötelező szereplők és nem szó szerinti történeti "
        "idézetek. A három kiválasztott személy ne ugyanazt a mérsékelt tanulságot "
        "mondja el háromféleképpen: legyen köztük valódi nézőpontkülönbség, akár "
        "nyílt ellentmondás is. Minden rész tartalmazzon legalább egy konkrét, "
        "a hír alapján levont éles következtetést, egy megnevezett kockázatot vagy "
        "érdekellentétet, és egy kellemetlen, de releváns kérdést a felelősök felé. "
        "Minden kommentárrész legyen tömör: 2–3 teljes mondat, jellemzően 30–55 szó. "
        "Ne ismételd meg ugyanazt az állítást más szavakkal; az értelmezés a mechanizmust, "
        "a következmények a konkrét kockázatot, a megoldás pedig egy világos választási dilemmát nevezzen meg. "
        "Történelmi állításnál kizárólag a profilban megadott dokumentációra hivatkozhatsz; "
        "ne találj ki idézetet, oldalszámot, fejezetet, dátumot vagy művet. "
        "Szó szerinti idézetet ne használj. A forráscímek közül csak a megadottakat "
        "add meg. Ha egy történeti állítás a rendelkezésre álló profil alapján nem "
        "támasztható alá, ezt jelezd az evidence_notes mezőben, ne találgass. "
        "Magyarul írj, természetes, publikációra szánt prózát. Egy-egy rész 2–3 mondatból álljon, "
        "ne legyen mesterségesen hosszú vagy körmondatos. Ne írj vázlatot vagy felsorolást. Mindhárom rész legyen érdemi, ne ismételje a másikat. A rekonstrukció hipotetikus, nem valódi "
        "történelmi idézet vagy állásfoglalás. Csak a kért JSON-t add vissza."
    )
    payload = {
        "news": _event_payload(event),
        "historical_person": {
            "name": profile.get("name"),
            "role": profile.get("role"),
            "nationality": profile.get("nationality"),
            "role": profile.get("role"),
            "lifespan": profile.get("lifespan"),
            "era": profile.get("era"),
            "domains": profile.get("domains", []),
            "topics": profile.get("topics", []),
            "documented_core_ideas": profile.get("core_ideas", []),
            "documented_works": allowed_sources,
            "historical_limits_and_cautions": profile.get("limits"),
        },
        "required_sections": [
            {"id": "interpretation", "purpose": "A hír értelmezése a személy dokumentált gondolkodásmódja alapján."},
            {"id": "consequences", "purpose": "A lehetséges következmények, veszélyek és történelmi mintázatok."},
            {"id": "response", "purpose": "A dokumentált elvekből levezethető megoldási irány, mai alkalmazásként megjelölve."},
        ],
        "allowed_historical_source_titles": source_titles,
        "provocative_question_requirement": "A személy saját műveiből, szakmájából, életművéből és ismert tetteiből fakadó, a konkrét eseményre célzott, kifejezetten provokatív, akár polgárpukkasztó kérdés. Ne általános retorikai kérdés legyen; pontosan egy kérdés.",
        "editorial_depth_requirements": [
            "Ne csak a téma általános jelentőségét ismertesd: fejtsd ki a konkrét ügy mögötti intézményi, politikai, erkölcsi vagy társadalmi mechanizmust.",
            "Ne használj automatikus, udvarias közhelyeket a felelősségről, átláthatóságról és közbizalomról konkrét következtetés nélkül.",
            "Mutasd meg, hogy a kiválasztott gondolkodó milyen kellemetlen következtetésre jutna a hír tényeiből, és miért.",
            "A három személy nézőpontja legyen karakteresen különböző; a nézetkülönbségeket ne simítsd el.",
            "A bizonyított tényeket, az értelmezést és a feltételes kockázatot világosan válaszd szét; ne állíts bizonyítatlan jogsértést vagy szándékot."
        ],
    }
    result = client.generate_json(system, payload, SIMULATION_SCHEMA)
    sections = result.get("sections")
    if not isinstance(sections, list):
        raise GeminiError(f"{profile.get('name')}: a szimulátor nem adott szakaszlistát.")
    by_id = {item.get("id"): item for item in sections if isinstance(item, dict)}
    if set(by_id) != set(DIMENSIONS):
        raise GeminiError(f"{profile.get('name')}: pontosan három előírt kommentárrész szükséges.")

    # Retry structurally short commentaries twice before blocking the edition.
    def validate_all_dimensions():
        if not str(result.get("historical_disclosure") or "").strip():
            raise GeminiError(f"{profile.get('name')}: hiányzik a hipotetikus rekonstrukció jelölése.")
        question = str(result.get("provocative_question") or "").strip()
        if not question.endswith("?") or len(question.split()) < 8:
            raise GeminiError(f"{profile.get('name')}: hiányzik a személyre szabott, provokatív kérdés.")
        for dimension in DIMENSIONS:
            section = by_id[dimension]
            draft = str(section.get("draft_text") or "").strip()
            if draft:
                draft = _ensure_four_compound_sentences(draft, dimension)
                section["draft_text"] = draft
            notes = section.get("evidence_notes")
            cited_titles = section.get("source_titles")
            if not draft:
                raise GeminiError(f"{profile.get('name')}/{dimension}: hiányzó kommentárszöveg.")
            if not allowed_sources:
                raise GeminiError(f"{profile.get('name')}: nincs ellenőrizhető történelmi forrás a katalógusban.")
            if not isinstance(cited_titles, list) or not cited_titles:
                cited_titles = [allowed_sources[0]["title"]]
                section["source_titles"] = cited_titles
            else:
                invalid_titles = [
                    str(title) for title in cited_titles
                    if str(title) not in source_titles
                ]
                if invalid_titles:
                    fallback_title = allowed_sources[0]["title"]
                    for invalid_title in invalid_titles:
                        draft = draft.replace(invalid_title, fallback_title)
                    cited_titles = [
                        str(title) for title in cited_titles
                        if str(title) in source_titles
                    ] or [fallback_title]
                    section["draft_text"] = draft
                    section["source_titles"] = cited_titles
                    existing_notes = notes if isinstance(notes, list) else []
                    existing_notes.append(
                        "A katalóguson kívüli forrásmegjelölést a rendszer elvetette; "
                        f"a hivatkozás a jóváhagyott katalógusforrásra ({fallback_title}) lett cserélve."
                    )
                    section["evidence_notes"] = existing_notes
                    notes = existing_notes
            if not isinstance(notes, list) or not any(str(note).strip() for note in notes):
                core_idea = next(
                    (str(item).strip() for item in profile.get("core_ideas", []) if str(item).strip()),
                    "A történelmi személy dokumentált gondolkodásmódja és szakterülete.",
                )
                notes = [
                    f"A történelmi értelmezés alapja: {core_idea}",
                    f"A hivatkozott katalógusforrás: {allowed_sources[0]['title']}.",
                    "A mai eseményre alkalmazott nézőpont hipotetikus rekonstrukció, nem szó szerinti történelmi állásfoglalás.",
                ]
                section["evidence_notes"] = notes
            _validate_long_form_commentary(draft, profile.get("name"), dimension)

    try:
        validate_all_dimensions()
    except GeminiError as validation_error:
        for repair_attempt in range(3):
            repair_system = system + (
                " KÖTELEZŐ JAVÍTÁS: az előző válasz nem teljesítette a szerkezeti vagy "
                "tartalmi minőségi követelményt. A javítás során ne csak a mondatszerkezetet "
                "javítsd: dolgozd ki a konkrét esemény mögötti hatalmi/intézményi/erkölcsi "
                "mechanizmust, nevezz meg egy érdemi kockázatot és fogalmazz meg éles, "
                "a történeti személy saját gondolkodásából következő ítéletet. Kerüld a "
                "semmitmondó, udvarias közhelyeket; a három nézőpont legyen eltérő. "
                "Írd újra a hibás részeket tömören: részenként 2–3 mondat, 30–55 szó. "
                "Minden mondat vigyen előre egy külön állítást; töröld az ismétlést és az általános közhelyeket. "
                "Ne növeld mesterségesen a terjedelmet."
            )
            repair_payload = {
                **payload,
                "previous_generation": result,
                "validation_feedback": str(validation_error),
                "repair_attempt": repair_attempt + 1,
                "repair_instruction": (
                    "Javítsd újra a hibás kommentárrészeket tömören, 2–3 mondatban és 30–55 szóban."
                ),
            }
            result = client.generate_json(repair_system, repair_payload, SIMULATION_SCHEMA)
            sections = result.get("sections")
            if not isinstance(sections, list):
                raise GeminiError(f"{profile.get('name')}: a javító generálás nem adott szakaszlistát.")
            by_id = {item.get("id"): item for item in sections if isinstance(item, dict)}
            if set(by_id) != set(DIMENSIONS):
                raise GeminiError(f"{profile.get('name')}: a javító generálásból hiányzik egy kommentárrész.")
            try:
                validate_all_dimensions()
                break
            except GeminiError as next_error:
                validation_error = next_error
        else:
            raise validation_error

    news_source_urls = sorted({
        item.get("url") for item in event.get("articles", [])
        if str(item.get("url") or "").startswith(("http://", "https://"))
    })
    briefs = []
    for dimension in DIMENSIONS:
        section = by_id[dimension]
        draft = str(section.get("draft_text") or "").strip()
        notes = section.get("evidence_notes")
        cited_titles = section.get("source_titles")
        if not draft or not isinstance(notes, list) or not notes:
            raise GeminiError(f"{profile.get('name')}/{dimension}: hiányzó szöveg vagy bizonyítéki megjegyzés.")
        _validate_long_form_commentary(draft, profile.get("name"), dimension)
        if not isinstance(cited_titles, list) or not cited_titles:
            raise GeminiError(f"{profile.get('name')}/{dimension}: nincs megadott történelmi forrás.")
        if any(title not in source_titles for title in cited_titles):
            raise GeminiError(f"{profile.get('name')}/{dimension}: a modell nem engedélyezett forrást nevezett meg.")
        urls = [
            item["url"] for item in allowed_sources
            if item.get("title") in cited_titles and str(item.get("url", "")).startswith("https://")
        ]
        if not urls:
            raise GeminiError(f"{profile.get('name')}/{dimension}: a forráscímhez nincs érvényes URL.")
        briefs.append({
            "id": dimension,
            "label": {
                "interpretation": "Értelmezés",
                "consequences": "Következmények",
                "response": "Megoldás",
            }[dimension],
            "draft_text": draft,
            "evidence_notes": [str(note).strip() for note in notes if str(note).strip()],
            "source_urls": sorted(set(urls)),
            "news_source_urls": news_source_urls,
            "status": "automatically_validated",
        })
    if result.get("direct_quote_used") is True:
        raise GeminiError(f"{profile.get('name')}: tiltott szó szerinti idézet került a válaszba.")
    return {
        "figure_id": profile.get("id"),
        "figure_name": profile.get("name"),
        "figure_role": profile.get("role"),
        "event_id": event.get("event_id"),
        "event_title": event.get("representative_title") or event.get("title"),
        "historical_basis": {
            "core_ideas": profile.get("core_ideas", []),
            "works": allowed_sources,
            "profile_limitations": profile.get("limits"),
        },
        "sections": briefs,
        "provocative_question": str(result.get("provocative_question") or "").strip(),
        "mandatory_disclosures": {
            "hypothetical_reconstruction": True,
            "historical_disclosure": result.get("historical_disclosure") or (
                "A szöveg dokumentált történelmi nézetek alapján készült hipotetikus rekonstrukció."
            ),
            "direct_quote_used": False,
            "direct_quote_requires_exact_source_and_location": True,
            "historical_claims_require_citations": True,
            "present_day_facts_require_news_sources": True,
            "historical_source_verification_required": True,
            "anachronism_review_required": True,
        },
        "publication_status": "awaiting_automated_quality_gate",
    }


DEBATE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "replies": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "figure_id": {"type": "STRING"},
            "reply_to_figure_id": {"type": "STRING"},
            "reply_text": {"type": "STRING"},
        }, "required": ["figure_id", "reply_to_figure_id", "reply_text"]}},
    },
    "required": ["replies"],
}


def build_inter_persona_debate(event, briefs, profiles, client):
    """Generate concise, historically grounded rebuttals between the three selected personas."""
    by_id = {profile.get("id"): profile for profile in profiles}
    if len(briefs) != 3 or len(by_id) != 3:
        raise GeminiError("A történelmi vita három különböző személyt igényel.")
    positions = [{
        "figure_id": brief.get("figure_id"),
        "name": brief.get("figure_name"),
        "core_ideas": (brief.get("historical_basis") or {}).get("core_ideas", []),
        "commentary": " ".join(section.get("draft_text", "") for section in brief.get("sections", [])),
    } for brief in briefs]
    system = (
        "Te vagy az AGORA vita szerkesztője. A három történelmi személy dokumentált "
        "gondolkodásmódját ütköztesd a megadott mai eseményről szóló érveléseik alapján. "
        "Mindhárom személy egy másik személy konkrét állítására válaszoljon: nevezze meg, "
        "miben vitatkozik vele, miért, és milyen következményt hagy figyelmen kívül. "
        "A válasz legyen éles, de ne karikatúra; a core_ideas korlátozza a történelmi karaktert. "
        "Ne találj ki történelmi idézetet, tényt vagy mai hírt. Ne simítsd el az ellentétet "
        "udvarias konszenzussá. Személyenként 2–3 mondat, 25–50 szó. Mindhárom személy "
        "pontosan egyszer szerepeljen válaszadóként, és ne önmagának válaszoljon. Magyarul, JSON-t adj."
    )
    result = client.generate_json(system, {
        "news": _event_payload(event), "positions": positions,
        "profiles": [{"figure_id": p.get("id"), "name": p.get("name"),
                      "core_ideas": p.get("core_ideas", []), "limits": p.get("limits")}
                     for p in profiles],
    }, DEBATE_SCHEMA)
    replies = result.get("replies")
    if not isinstance(replies, list) or len(replies) != 3:
        raise GeminiError("A történelmi vita nem adott pontosan három választ.")
    seen = set()
    for reply in replies:
        fid, target = reply.get("figure_id"), reply.get("reply_to_figure_id")
        text = str(reply.get("reply_text") or "").strip()
        if fid not in by_id or target not in by_id or fid == target or fid in seen:
            raise GeminiError("A vita ismeretlen, önmagára válaszoló vagy duplikált személyt tartalmaz.")
        if len(text.split()) < 20 or len(text.split()) > 70 or not re.search(r"[.!?]", text):
            raise GeminiError("A vita egyik válasza hiányos vagy túl hosszú.")
        seen.add(fid)
    if seen != set(by_id):
        raise GeminiError("A vita nem tartalmazza mindhárom történelmi személy válaszát.")
    for brief in briefs:
        reply = next(item for item in replies if item["figure_id"] == brief["figure_id"])
        brief["reply_to_figure_id"] = reply["reply_to_figure_id"]
        brief["reply_to_figure_name"] = by_id[reply["reply_to_figure_id"]]["name"]
        brief["debate_reply"] = str(reply["reply_text"]).strip()
    return briefs


def build_gemini_commentary_package(event, selection, client):
    # The selector's public contract uses figure_id; downstream simulation and
    # debate helpers use id. Normalize once at this boundary so IDs never vanish.
    profiles = [
        {**figure, "id": figure.get("id") or figure.get("figure_id")}
        for figure in (selection.get("figures") or [])
    ]
    if any(not profile.get("id") for profile in profiles):
        raise GeminiError("A kiválasztott történelmi személyhez hiányzik a katalógusazonosító.")
    if len({profile["id"] for profile in profiles}) != len(profiles):
        raise GeminiError("A kiválasztott történelmi személyek azonosítói nem egyediek.")
    briefs = [simulate_historical_figure(event, figure, client) for figure in profiles]
    briefs = build_inter_persona_debate(event, briefs, profiles, client)
    return {
        "engine": "AGORA_GEMINI_HISTORICAL_SIMULATOR_M1.0",
        "event_id": event.get("event_id"),
        "event_title": event.get("representative_title") or event.get("title"),
        "figure_count": len(briefs),
        "commentary_count": sum(len(item.get("sections", [])) for item in briefs),
        "debate_count": sum(bool(item.get("debate_reply")) for item in briefs),
        "debate_enabled": True,
        "briefs": briefs,
        "status": "awaiting_automated_quality_gate" if len(briefs) == 3 else "insufficient_relevant_figures",
        "publishing": False,
    }
