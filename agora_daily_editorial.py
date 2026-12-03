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
    build_gemini_commentary_package,
    select_historical_figures as gemini_select_historical_figures,
    simulate_historical_figure,
)
from agora_news_selection import (
    select_hungarian_news_event,
    select_international_news_event,
)

ENGINE_VERSION = "AGORA_DAILY_EDITORIAL_M4.6"

LOGGER = logging.getLogger(__name__)

EMERGENCY_PERSONA_IDS = {
    "hungary": ("rejto_jeno", "orkeny_istvan"),
    "international": ("john_f_kennedy", "gandhi"),
}


def _emergency_persona_selection(event, catalog, scope):
    """Fixed, scope-specific safety pair; intentionally bypasses rotation/deduplication."""
    by_id = {item.get("id"): item for item in catalog.get("figures", [])}
    ids = EMERGENCY_PERSONA_IDS[scope]
    missing = [figure_id for figure_id in ids if figure_id not in by_id]
    if missing:
        raise ValueError(
            "Az AGORA vészhelyzeti személyiségpár hiányzik a katalógusból: "
            + ", ".join(missing)
        )
    figures = [{**by_id[figure_id], "figure_id": figure_id} for figure_id in ids]
    return {
        "event_id": event.get("event_id"),
        "candidate_count": len(catalog.get("figures", [])),
        "selected_count": 2,
        "figures": figures,
        "selection_policy": {
            "method": "fixed_emergency_persona_pair",
            "forced_fill": True,
            "recent_figure_rotation_enabled": False,
            "duplicate_filter_enabled": False,
            "rotation_and_duplicate_filters_bypassed": True,
            "reason": "A normál AI-személyválasztás nem adott használható eredményt.",
        },
        "status": "emergency_fixed_pair",
    }


def _build_emergency_commentary_package(event, historical, client):
    """Generate each fixed persona's comment; use disclosed deterministic text if AI is unavailable."""
    profiles = historical.get("figures") or []
    briefs = [simulate_historical_figure(event, profile, client) for profile in profiles]
    names = [str(profile.get("name") or "A történelmi vitapartner") for profile in profiles]
    if len(names) != 2 or len(briefs) != 2:
        raise ValueError("Az AGORA vészhelyzeti kommentárhoz pontosan két személy szükséges.")
    if event.get("scope") == "hungary":
        verdict = (
            f"{names[0]} és {names[1]} irodalmi nézőpontja a hatalmi abszurditást és a hétköznapi "
            "ember kiszolgáltatottságát világítja meg, de nem tekinthető tőlük származó történelmi "
            "állásfoglalásnak. A döntés megítéléséhez a hírben közölt tényeket és a tényleges "
            "következményeket külön kell ellenőrizni."
        )
    else:
        verdict = (
            f"{names[0]} államférfiúi, illetve {names[1]} erőszakmentes politikai-etikai nézőpontja "
            "eltérő eszközökkel vizsgálja a hatalom és a felelősség kérdését. Egyik történelmi "
            "nézőpont sem helyettesíti a hírben közölt tények, az érintettek és a következmények "
            "ellenőrzését."
        )
    return {
        "engine": "AGORA_EMERGENCY_FIXED_PERSONA_PAIR_M1.0",
        "event_id": event.get("event_id"),
        "event_title": event.get("representative_title") or event.get("title"),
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
                selected_ids = {item.get("figure_id") for item in historical.get("figures", [])}
                if selected_ids & used_figure_ids:
                    raise ValueError("Az AGORA ugyanazt a történelmi személyt két hírhez is kiválasztotta.")
                package = build_gemini_commentary_package(event, historical, gemini_client)
            except Exception as error:
                LOGGER.exception(
                    "AGORA %s normál személyválasztása vagy kommentárgenerálása elakadt; "
                    "a rögzített vészhelyzeti személypár következik: %s",
                    scope, error,
                )
                historical = _emergency_persona_selection(event, catalog, scope)
                emergency_persona_fallback = True
                try:
                    package = build_gemini_commentary_package(event, historical, gemini_client)
                except Exception as emergency_error:
                    LOGGER.exception(
                        "AGORA %s vészhelyzeti AI-kommentárja sem készült el; "
                        "a dokumentált profilokra épülő determinisztikus kommentár következik: %s",
                        scope, emergency_error,
                    )
                    package = _build_emergency_commentary_package(
                        event, historical, gemini_client
                    )
            if not emergency_persona_fallback:
                used_figure_ids.update(
                    item.get("figure_id") for item in historical.get("figures", [])
                )
            else:
                package["emergency_personality_fallback"] = True
                package["emergency_persona_ids"] = [
                    item.get("figure_id") for item in historical.get("figures", [])
                ]
                package["emergency_persona_rotation_and_duplicate_filters_bypassed"] = True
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
