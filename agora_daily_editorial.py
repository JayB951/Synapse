"""AGORA M3-M4: daily historical figure selection and commentary generation."""
import argparse
import json
import logging
import sys
from pathlib import Path

from agora_commentary_briefs import build_commentary_package
from agora_historical_matching import (
    DEFAULT_CATALOG,
    MATCHER_VERSION,
    select_historical_figures,
    validate_catalog,
)
from agora_gemini_engine import (
    DEFAULT_MODEL,
    GeminiClient,
    NoRelevantHistoricalPair,
    build_gemini_commentary_package,
    select_historical_figures as gemini_select_historical_figures,
    simulate_historical_figure,
)
from agora_news_selection import (
    select_hungarian_news_event,
    select_international_news_event,
)

ENGINE_VERSION = "AGORA_DAILY_EDITORIAL_M4.7"

LOGGER = logging.getLogger(__name__)

def _build_emergency_commentary_package(event, historical, client=None):
    """Build a no-AI fallback directly from curated profiles and verified event metadata."""
    profiles = historical.get("figures") or []
    news_title = str(event.get("representative_title") or event.get("title") or "a közölt esemény")
    news_urls = sorted({
        article.get("url") for article in event.get("articles", [])
        if str(article.get("url") or "").startswith(("http://", "https://"))
    })
    briefs = []
    for profile in profiles:
        name = str(profile.get("name") or "A történelmi vitapartner")
        core = profile.get("core_ideas") or []
        idea = str(core[0] if core else profile.get("role") or "dokumentált történelmi nézetei")
        works = [work for work in (profile.get("works") or []) if str(work.get("url") or "").startswith("https://")]
        if not works:
            raise ValueError(f"{name}: nincs ellenőrizhető történeti forrás a profilban.")
        relevance = profile.get("relevance_check") or {}
        connection = str(relevance.get("news_connection") or "").strip()
        angle = str(relevance.get("opinion_angle") or "").strip()
        if not connection or not angle:
            raise ValueError(f"{name}: a relevanciakapuból hiányzik a hírhez kötött véleményirány.")
        position = (
            f"{name} dokumentált gondolkodása alapján: {angle} "
            f"A konkrét kapcsolódás: {connection} "
            "Ez hipotetikus történelmi rekonstrukció, nem a személynek tulajdonított mai kijelentés; "
            "a hírben nem közölt szándékot vagy oksági kapcsolatot nem állít."
        )
        briefs.append({
            "figure_id": profile.get("figure_id") or profile.get("id"),
            "figure_name": name,
            "figure_role": profile.get("role"),
            "event_id": event.get("event_id"),
            "event_title": news_title,
            "historical_basis": {
                "core_ideas": core,
                "works": works,
                "profile_limitations": profile.get("limits"),
            },
            "position": position,
            "relevance_check": profile.get("relevance_check") or {},
            "provocative_question": (
                f"{name} mércéjével ki viseli a felelősséget, ha a döntés következményei eltérnek a meghirdetett céltól?"
            ),
            "evidence_notes": [
                "A szöveg a katalógusban rögzített történeti alapelvre és a hír címére épül; nem tulajdonít a személynek mai eseményről szóló valódi kijelentést."
            ],
            "historical_source_urls": [works[0]["url"]],
            "news_source_urls": news_urls,
            "historical_disclosure": "Dokumentált történelmi nézetekből készített hipotetikus szerkesztői rekonstrukció.",
            "deterministic_fallback": True,
            "publication_status": "awaiting_automated_quality_gate",
        })
    if len(briefs) != 2:
        raise ValueError("Az AGORA vészhelyzeti kommentárhoz pontosan két személy szükséges.")
    names = [item["figure_name"] for item in briefs]
    verdict = (
        f"{names[0]} az intézményi korlátok, {names[1]} pedig a történelmi felelősség oldaláról teszi próbára az eseményt. "
        "A két nézőpont nem helyettesíti a tényellenőrzést: a döntés valódi súlyát az mutatja meg, hogy kikre hat, milyen szabályokat ír át, és számon kérhető-e a következménye."
    )
    return {
        "engine": "AGORA_EVENT_MATCHED_DETERMINISTIC_FALLBACK_M2.0",
        "event_id": event.get("event_id"),
        "event_title": news_title,
        "figure_count": 2,
        "commentary_count": 2,
        "debate_count": 1,
        "debate_enabled": True,
        "briefs": briefs,
        "verdict": verdict,
        "status": "awaiting_automated_quality_gate",
        "emergency_personality_fallback": True,
        "deterministic_verdict_fallback": True,
        "publishing": False,
    }


def _preferred_source_event(groups, scope, source_code):
    """Return the event containing the publisher's first RSS item."""
    matches = []
    for event in groups:
        if event.get("scope") != scope:
            continue
        for article in event.get("articles") or []:
            if article.get("source_code") != source_code:
                continue
            url = str(article.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            position = article.get("feed_position")
            try:
                position = int(position)
            except (TypeError, ValueError):
                position = 10**9
            published = str(article.get("published_at") or "")
            matches.append((position, -len(published), event))
    if not matches:
        return None
    matches.sort(key=lambda item: (item[0], item[1], str(item[2].get("event_id") or "")))
    return matches[0][2]


def _has_source_url(event):
    articles = event.get("articles") or []
    publishers = {
        str(article.get("source_code") or article.get("source_name") or "").strip()
        for article in articles
        if article.get("source_code") or article.get("source_name")
    }
    urls = {
        str(article.get("url") or "").strip()
        for article in articles
        if str(article.get("url") or "").startswith(("http://", "https://"))
    }
    return len(publishers) >= 1 and len(urls) >= 1


def _best_available_event(events, scope):
    """Choose the strongest source-backed event when every AI news selector fails."""
    eligible = []
    for event in events or []:
        if event.get("scope") != scope or not _has_source_url(event):
            continue
        articles = [
            article for article in (event.get("articles") or [])
            if str(article.get("url") or "").startswith(("http://", "https://"))
        ]
        publishers = {
            str(article.get("source_code") or article.get("source_name") or "").strip().casefold()
            for article in articles
            if article.get("source_code") or article.get("source_name")
        }
        summary_size = sum(len(str(article.get("summary") or "")) for article in articles)
        latest = str(event.get("latest_published_at") or "")
        eligible.append((
            len(publishers), len(articles), summary_size, latest,
            str(event.get("event_id") or ""), event,
        ))
    if not eligible:
        return None
    eligible.sort(key=lambda row: (-row[0], -row[1], -row[2]))
    eligible.sort(key=lambda row: row[3], reverse=True)
    return eligible[0][-1]


def build_editorial_output(pipeline, catalog, figure_limit=2, gemini_client=None,
                           recent_events=None, recent_figure_ids=None,
                           preferred_source_codes=None):
    validate_catalog(catalog)
    groups = {item.get("event_id"): item for item in pipeline.get("groups", [])}
    result = {}
    used_figure_ids = set()
    preferred_source_codes = preferred_source_codes or {
        "hungary": "ot",
        "international": "bbc_world",
    }
    all_groups = pipeline.get("groups", [])
    for scope in ("hungary", "international"):
        selection = pipeline.get("daily_selection", {}).get(scope, {})
        news_selection = None
        preferred_event = _preferred_source_event(
            all_groups, scope, preferred_source_codes.get(scope, "")
        )

        # Preserve the complete editorial process as the primary path. Fixed-source
        # RSS items are emergency fallbacks only when normal selection cannot proceed.
        if gemini_client is not None:
            shortlist = pipeline.get("shortlists", {}).get(scope, {}).get("events")
            if shortlist is not None:
                candidates = [
                    item for item in shortlist
                    if item.get("eligible_for_daily_proposal") is True
                    and _has_source_url(item)
                ][:25]
            else:
                fallback_id = selection.get("event_id")
                candidates = (
                    [groups[fallback_id]]
                    if fallback_id in groups and _has_source_url(groups[fallback_id])
                    else []
                )
            selector = (
                select_hungarian_news_event
                if scope == "hungary"
                else select_international_news_event
            )
            try:
                news_selection = selector(candidates, gemini_client, recent_events=recent_events)
            except Exception as error:
                LOGGER.warning(
                    "AGORA %s AI-hírválasztás sikertelen; végső forrásalapú tartalék következik: %s",
                    scope, error,
                )
                news_selection = {
                    "selected_event_id": "",
                    "internal_rationale": "Az AI-hírválasztás nem fejeződött be.",
                    "excluded_candidates": [],
                    "candidate_count": len(candidates),
                    "status": "selection_error",
                }
            event_id = news_selection.get("selected_event_id") or None
            selection = {
                **selection,
                "event_id": event_id,
                "status": news_selection.get("status"),
                "editorial_review_required": False,
            }

        selected_id = selection.get("event_id")
        if not selected_id or selected_id not in groups:
            # If the AI selector fails or returns an unusable ID, choose the
            # strongest source-backed event from the eligible shortlist. This
            # avoids dropping WORLD AGORA merely because one model response failed.
            fallback_pool = candidates if gemini_client is not None else []
            if not fallback_pool:
                fallback_pool = [
                    item for item in all_groups
                    if item.get("scope") == scope and _has_source_url(item)
                ]
            fallback_event = preferred_event or _best_available_event(fallback_pool, scope)
            if fallback_event is not None:
                method = (
                    "preferred_source_first_feed_item"
                    if preferred_event is not None
                    else "best_available_source_backed_event"
                )
                selection = {**selection, "event_id": fallback_event.get("event_id")}
                news_selection = {
                    **(news_selection or {}),
                    "selected_event_id": fallback_event.get("event_id"),
                    "internal_rationale": (
                        "Az AI-hírválasztás nem adott használható eredményt; "
                        "a rendszer a rendelkezésre álló, forrás-URL-lel rendelkező "
                        "jelöltek közül választotta a legerősebb forrásfedezetű eseményt."
                    ),
                    "candidate_count": len(fallback_pool),
                    "status": "selected",
                    "selection_method": method,
                    "preferred_source": preferred_source_codes.get(scope, "") if preferred_event is not None else "",
                    "ai_selection_fallback": True,
                }

        selected_id = selection.get("event_id")
        if (not selected_id or selected_id not in groups) and preferred_event is not None:
            source_label = "ÖT" if scope == "hungary" else "BBC World"
            source_code = preferred_source_codes.get(scope, "")
            selection = {**selection, "event_id": preferred_event.get("event_id")}
            news_selection = {
                "selected_event_id": preferred_event.get("event_id"),
                "internal_rationale": (
                    f"Végső safety-tartalék: a normál AGORA-hírválasztás nem adott "
                    f"használható eredményt; a {source_label} RSS-feed első érvényes cikke."
                ),
                "excluded_candidates": [],
                "candidate_count": 1,
                "status": "selected",
                "selection_method": "preferred_source_first_feed_item",
                "preferred_source": source_code,
                "ai_selection_fallback": True,
            }

        event_id = selection.get("event_id")
        if not event_id:
            result[scope] = {
                "status": (
                    "no_qualifying_international_news"
                    if scope == "international" and news_selection is not None
                    else "no_event_selected"
                ),
                "news_selection": news_selection,
                "historical_selection": None,
                "commentary_package": None,
            }
            continue

        event = groups.get(event_id)
        if event is None:
            raise ValueError(f"A kiválasztott esemény nem található a pipeline-ban: {event_id}")

        emergency_persona_fallback = False
        if gemini_client is not None:
            try:
                historical = gemini_select_historical_figures(
                    event, catalog, gemini_client,
                    excluded_figure_ids=used_figure_ids,
                    prefer_hungarian=(scope == "hungary"),
                    recent_figure_ids=recent_figure_ids,
                )
            except NoRelevantHistoricalPair as error:
                LOGGER.warning("AGORA %s: nincs két releváns, ellenőrzött történelmi szereplő; a rovat kimarad: %s", scope, error)
                result[scope] = {
                    "status": "no_relevant_historical_pair",
                    "news_selection": news_selection,
                    "historical_selection": None,
                    "commentary_package": None,
                    "emergency_personality_fallback": False,
                }
                continue

            selected_ids = {item.get("figure_id") for item in historical.get("figures", [])}
            if len(selected_ids) != 2 or selected_ids & used_figure_ids:
                LOGGER.warning("AGORA %s: a kiválasztott pár nem egyedi vagy ismétlődik; a rovat kimarad.", scope)
                result[scope] = {
                    "status": "invalid_or_repeated_historical_pair",
                    "news_selection": news_selection,
                    "historical_selection": historical,
                    "commentary_package": None,
                    "emergency_personality_fallback": False,
                }
                continue

            try:
                package = build_gemini_commentary_package(event, historical, gemini_client)
            except Exception as error:
                LOGGER.exception(
                    "AGORA %s normál véleménygenerálása nem sikerült; a már relevancián átment "
                    "két személyre épülő vészhelyzeti vélemény következik: %s",
                    scope, error,
                )
                emergency_persona_fallback = True
                package = _build_emergency_commentary_package(event, historical)
                package["emergency_personality_fallback"] = True
                package["emergency_persona_ids"] = sorted(selected_ids)
                package["emergency_persona_rotation_and_duplicate_filters_bypassed"] = False
            used_figure_ids.update(selected_ids)
            status = package["status"]
        else:
            historical = select_historical_figures(event, catalog, limit=figure_limit)
            package = build_commentary_package(event, historical)
            status = "editorial_research_required"
        result[scope] = {
            "status": status,
            "news_selection": news_selection,
            "historical_selection": historical,
            "commentary_package": package,
            "emergency_personality_fallback": emergency_persona_fallback,
        }

    return {
        "engine": ENGINE_VERSION,
        "model_provider": "google_gemini" if gemini_client is not None else "offline_keyword_preview",
        "model": getattr(gemini_client, "model", None) or (DEFAULT_MODEL if gemini_client is not None else None),
        "matcher": MATCHER_VERSION if gemini_client is None else "GEMINI_DOCUMENTED_PROFILE_RELEVANCE_M1.0",
        "generated_at": pipeline.get("generated_at"),
        "event_pipeline": pipeline.get("pipeline"),
        "figure_catalog_version": catalog.get("schema_version"),
        "daily_editorial": result,
        "quality_gates": {
            "international_newsworthiness_review_required": True,
            "international_edition_may_have_no_story": True,
            "two_distinct_figures_per_item_required": 2,
            "no_forced_historical_matches": True,
            "one_event_specific_position_per_figure": 1,
            "concise_commentary_required": True,
            "two_persona_verdict_required": True,
                        "recent_figure_rotation_enabled": True,
            "emergency_persona_fallback_enabled": True,
            "emergency_persona_rotation_and_duplicate_filters_bypassed": True,
            "hypothetical_reconstruction_disclosure_required": True,
            "direct_quotes_must_be_verified": True,
            "human_editorial_review_required": False,
            "publishing_performed": False,
        },
        "status": "generated" if gemini_client is not None else "editorial_research_required",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON output from agora_pipeline.py")
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    parser.add_argument("--output")
    parser.add_argument("--figure-limit", type=int, default=3)
    parser.add_argument("--use-gemini", action="store_true", help="Use Gemini for news selection, historical selection and simulations.")
    args = parser.parse_args()
    if args.figure_limit < 1:
        parser.error("--figure-limit must be positive")

    pipeline = json.loads(Path(args.input).read_text(encoding="utf-8"))
    catalog = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    client = GeminiClient() if args.use_gemini else None
    result = build_editorial_output(pipeline, catalog, args.figure_limit, client)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)


if __name__ == "__main__":
    main()
