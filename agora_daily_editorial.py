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
            f"{name} dokumentált gondolkodása alapján: {angle.rstrip('. ')}. "
            f"A konkrét kapcsolódás ehhez az eseményhez: {connection.rstrip('. ')}. "
            "Ez a vélemény a személy történeti elveit alkalmazza a jelen ügyre, "
            "nem pedig egy neki tulajdonított mai kijelentés. "
            "A hírben nem közölt szándékot vagy oksági kapcsolatot nem állít, "
            "és különválasztja a dokumentált tényeket az értelmezéstől. "
            "A vitás kérdéseket ezért bizonyítékokkal, nem feltételezett indítékokkal kell megítélni."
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
    eligible.sort(key=lambda row: (row[0], row[1], row[2], row[3]), reverse=True)
    return eligible[0][-1]


def _deterministic_news_rank(event):
    articles = [a for a in (event.get("articles") or [])
                if str(a.get("url") or "").startswith(("http://", "https://"))]
    publishers = {str(a.get("source_code") or a.get("source_name") or "").casefold()
                  for a in articles if a.get("source_code") or a.get("source_name")}
    summary_chars = sum(len(str(a.get("summary") or "")) for a in articles)
    preferred = sum(1 for a in articles if str(a.get("source_code") or "").casefold()
                    in {"konfront", "hirtv", "ot", "origo"})
    return (preferred, len(publishers), len(articles), summary_chars,
            str(event.get("latest_published_at") or ""), str(event.get("event_id") or ""))


def _deterministic_event_allowed(event, scope, recent_events=None):
    if event.get("scope") != scope or not _has_source_url(event):
        return False
    title = str(event.get("representative_title") or event.get("title") or "").casefold()
    article_text = " ".join(
        str(a.get("title") or "") + " " + str(a.get("summary") or "")
        for a in event.get("articles") or []
    ).casefold()
    text = title + " " + article_text
    if scope == "international":
        excluded = ("sport", "football", "soccer", "basketball", "tennis", "match result",
                    "celebrity", "singer", "album", "concert", "tour dates", "died", "death",
                    "nekrológ", "gyász", "sporteredmény", "koncert", "album", "celeb", "bulvár")
        if any(term in text for term in excluded):
            return False
        if any(term in text for term in ("hungarian government", "budapest district",
                                          "magyar kormány", "magyarországi")):
            return False
    if scope == "hungary":
        routine_local = (
            "ismét teljes vonalon jár", "pótlóbusz", "forgalmi változás",
            "útlezárás", "megállóhely", "menetrend", "közlekedési rend",
            "járatkimaradás", "közlekedési változás", "villamospótlás",
        )
        if any(term in text for term in routine_local):
            return False
    if recent_events:
        recent_ids = {str(item.get("event_id") or "") for item in recent_events
                      if isinstance(item, dict) and item.get("event_id")}
        if str(event.get("event_id") or "") in recent_ids:
            return False
    return True


def _deterministic_news_event(events, scope, recent_events=None):
    candidates = [item for item in (events or [])
                  if _deterministic_event_allowed(item, scope, recent_events=recent_events)]
    return sorted(candidates, key=_deterministic_news_rank, reverse=True)[0] if candidates else None


def build_editorial_output(pipeline, catalog, figure_limit=2, gemini_client=None,
                           recent_events=None, recent_figure_ids=None,
                           preferred_source_codes=None):
    """Deterministic RSS/person selection followed by AI opinions and a debate."""
    validate_catalog(catalog)
    result, used_figure_ids = {}, set()
    groups = pipeline.get("groups", [])
    for scope in ("hungary", "international"):
        event = next(
            (item for item in groups
             if item.get("scope") == scope and item.get("frozen_from_accepted_edition")),
            None,
        )
        if event is None:
            event = _deterministic_news_event(groups, scope, recent_events=recent_events)
        if event is None:
            result[scope] = {
                "status": "no_eligible_rss_event",
                "news_selection": {"status": "no_candidates", "selection_method": "deterministic_rss"},
                "historical_selection": None, "commentary_package": None,
            }
            continue
        eligible_count = sum(1 for item in groups
                             if _deterministic_event_allowed(item, scope, recent_events=recent_events))
        news_selection = {
            "status": "selected", "selected_event_id": event.get("event_id"),
            "selection_method": ("frozen_accepted_news" if event.get("frozen_from_accepted_edition")
                                else "deterministic_rss_source_freshness_and_relevance"),
            "candidate_count": eligible_count, "ai_selection_calls": 0,
        }
        frozen_ids = event.get("frozen_figure_ids") or []
        if len(frozen_ids) == 2:
            frozen_profiles = [
                profile for profile in (catalog.get("figures") or [])
                if str(profile.get("id") or profile.get("figure_id") or "") in set(frozen_ids)
            ]
            if len(frozen_profiles) == 2:
                historical = gemini_select_historical_figures(
                    event, {"figures": frozen_profiles}, None,
                    excluded_figure_ids=None, prefer_hungarian=False,
                    recent_figure_ids=[],
                )
                LOGGER.info("%s: a korábban rögzített két történelmi személy megőrizve.", scope)
            else:
                historical = gemini_select_historical_figures(
                    event, catalog, None, excluded_figure_ids=used_figure_ids,
                    prefer_hungarian=(scope == "hungary"), recent_figure_ids=recent_figure_ids)
        else:
            historical = gemini_select_historical_figures(
                event, catalog, None, excluded_figure_ids=used_figure_ids,
                prefer_hungarian=(scope == "hungary"), recent_figure_ids=recent_figure_ids)
        selected_ids = {item.get("figure_id") for item in historical.get("figures", [])}
        if len(selected_ids) != 2 or selected_ids & used_figure_ids:
            raise ValueError(f"{scope}: a determinisztikus személyválasztás nem adott két egyedi szereplőt.")
        used_figure_ids.update(selected_ids)
        if gemini_client is not None:
            try:
                package = build_gemini_commentary_package(event, historical, gemini_client)
            except Exception as error:
                LOGGER.exception("AGORA %s kommentárcsomag-hiba; helyi tartalék készül: %s", scope, error)
                profiles = [{**item, "id": item.get("id") or item.get("figure_id")}
                            for item in historical.get("figures", [])]
                briefs = [simulate_historical_figure(event, profile, None) for profile in profiles]
                from agora_gemini_engine import build_inter_persona_debate
                package = {
                    "engine": "AGORA_PARTIAL_PRESERVING_FALLBACK", "event_id": event.get("event_id"),
                    "event_title": event.get("representative_title") or event.get("title"),
                    "figure_count": 2, "commentary_count": 2, "debate_count": 1,
                    "debate_enabled": True, "briefs": briefs,
                    "verdict": build_inter_persona_debate(event, briefs, profiles, None),
                    "status": "generated_with_fallback", "publishing": False,
                }
            status = package.get("status") or "generated"
        else:
            historical = select_historical_figures(event, catalog, limit=2)
            package = build_commentary_package(event, historical)
            status = "editorial_preview"
        for brief, profile in zip(package.get("briefs") or [], historical.get("figures") or []):
            brief["relevance_check"] = profile.get("relevance_check") or {}
            brief["selection_rationale_internal"] = ""
        result[scope] = {
            "status": status, "news_selection": news_selection,
            "historical_selection": historical, "commentary_package": package,
            "emergency_personality_fallback": bool(package.get("status") == "generated_with_fallback"),
        }
    return {
        "engine": "AGORA_DAILY_EDITORIAL_M5_DETERMINISTIC",
        "model_provider": "gemini_opinions_and_debate" if gemini_client is not None else "offline_keyword_preview",
        "model": getattr(gemini_client, "model", None),
        "matcher": "DETERMINISTIC_CATALOG_MATCHER",
        "generated_at": pipeline.get("generated_at"), "event_pipeline": pipeline.get("pipeline"),
        "figure_catalog_version": catalog.get("schema_version"), "daily_editorial": result,
        "quality_gates": {
            "rss_news_selection_deterministic": True, "historical_selection_deterministic": True,
            "ai_relevance_gate": False, "opinion_format_gate": False, "debate_format_gate": False,
            "two_distinct_figures_required": True, "world_translation_required": True,
            "publishing_performed": False,
        },
        "status": "generated" if gemini_client is not None else "editorial_preview",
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
