"""Fully automated AGORA generation and Supabase integration.

Runs both Hungarian and international editorial tracks, validates their structure,
and stores two edition-scoped content records for the existing WORLD SHARDS builder.
"""
import argparse
import json
import logging
import os
import time
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


from agora_daily_editorial import build_editorial_output
from agora_gemini_engine import GeminiClient, translate_event_to_hungarian, review_hungarian_translation
from agora_pipeline import build_pipeline_result, parse_datetime
from agora_rss_collector import collect_all
from agora_world_shards_adapter import build_content_items
from resilient_storage import create_resilient_client

TIMEZONE = ZoneInfo("Europe/Budapest")
REQUIRED_SCOPES = ("hungary", "international")
REQUIRED_DIMENSIONS = ("position",)
LOGGER = logging.getLogger("agora-automation")


def _long_form_ok(text):
    sentences=[x.strip() for x in re.split(r"(?<=[.!?])\s+",str(text or "").strip()) if len(x.strip().split())>=4]
    words=len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b",str(text or "")))
    return 4<=len(sentences)<=5 and 60<=words<=150


def automated_quality_gate(pipeline, editorial, now=None, client=None):
    """Structural safety checks; the dedicated strict editorial QA runs immediately afterward."""
    now = now or datetime.now(timezone.utc)
    groups = {item.get("event_id"): item for item in pipeline.get("groups", [])}
    errors, summary, all_figure_ids, event_ids = [], {}, set(), set()
    for scope in REQUIRED_SCOPES:
        item = editorial.get("daily_editorial", {}).get(scope) or {}
        decision = item.get("news_selection") or {}
        selection = item.get("historical_selection") or {}
        package = item.get("commentary_package") or {}
        event_id = selection.get("event_id")
        event = groups.get(event_id)
        if not event or event.get("scope") != scope:
            errors.append(f"{scope}: nincs a rovatnak megfelelő RSS-esemény.")
            continue
        if decision.get("selected_event_id") != event_id:
            errors.append(f"{scope}: a determinisztikus hírválasztás és a kiválasztott esemény eltér.")
        articles = event.get("articles") or []
        valid_source_articles = [
            article for article in articles
            if (article.get("source_code") or article.get("source_name"))
            and str(article.get("url") or "").startswith(("http://", "https://"))
        ]
        publishers = {
            str(article.get("source_code") or article.get("source_name")).strip().casefold()
            for article in valid_source_articles
        }
        source_urls = {
            str(article.get("url") or "").strip()
            for article in valid_source_articles
        }
        if len(publishers) < 2 or len(source_urls) < 2:
            errors.append(
                f"{scope}: legalább két külön kiadótól származó, külön eredeti cikk-URL-lel rendelkező forrás szükséges."
            )
        if scope == "international":
            translation = event.get("hungarian_translation") or {}
            translated = translation.get("articles") or []
            if (translation.get("language") != "hu" or not translation.get("event_title")
                    or not translated
                    or translation.get("translation_mode") == "source_preserving_fallback"
                    or any(not str(row.get("title") or "").strip()
                           or not str(row.get("summary") or "").strip() for row in translated[:1])):
                errors.append("international: hiányzik a teljes, valódi magyar nyelvű fordítás.")
        figures = selection.get("figures") or []
        briefs = package.get("briefs") or []
        figure_ids = [row.get("figure_id") for row in figures]
        brief_ids = [row.get("figure_id") for row in briefs]
        if len(figures) != 2 or len(set(figure_ids)) != 2 or not all(figure_ids):
            errors.append(f"{scope}: pontosan két különböző történelmi személy szükséges.")
        if len(briefs) != 2 or len(set(brief_ids)) != 2 or not all(brief_ids):
            errors.append(f"{scope}: pontosan két véleményrekord szükséges.")
        if len(briefs) == 2 and any(not str(row.get("position") or "").strip() for row in briefs):
            errors.append(f"{scope}: legalább egy vélemény üres.")
        if not str(package.get("verdict") or "").strip():
            errors.append(f"{scope}: a vita összegzése hiányzik.")
        for figure_id in figure_ids:
            if figure_id in all_figure_ids:
                errors.append(f"{scope}: ugyanaz a történelmi személy mindkét AGORA-rovatban szerepel.")
            all_figure_ids.add(figure_id)
        event_ids.add(event_id)
        summary[scope] = {"event_id": event_id,
            "title": event.get("representative_title") or event.get("title"),
            "source_count": len(publishers), "historical_figure_count": len(figures),
            "commentary_count": len(briefs)}
    if len(event_ids) != 2:
        errors.append("A magyar és a nemzetközi AGORA két külön eseményt igényel.")
    report = {
        "qa_engine": "AGORA_STRUCTURAL_SAFETY_CHECK_M3",
        "status": "approved" if not errors else "blocked", "approved": not errors,
        "generated_at": now.astimezone(timezone.utc).isoformat(), "summary": summary,
        "errors": errors, "human_review_required": False, "publishing_performed": False,
        "prose_quality_gates": False,
    }
    if errors:
        raise RuntimeError("AGORA szerkezeti ellenőrzés blokkolta a mentést:\n- " + "\n- ".join(errors))
    from agora_quality_gate import enforce_editorial_quality
    return enforce_editorial_quality(pipeline, editorial, report, now=now, client=client)




def get_supabase_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)

def retry_stage(stage_name, operation, attempts=3):
    """Retry a complete external-data/AI stage before declaring it unavailable."""
    last_error = None
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as error:
            last_error = error
            if attempt == attempts - 1:
                break
            delay = 3 * (2 ** attempt)
            LOGGER.warning(
                "%s hiba (%s/%s): %s. Újrapróbálkozás %s mp múlva.",
                stage_name, attempt + 1, attempts, error, delay,
            )
            time.sleep(delay)
    raise RuntimeError(
        f"{stage_name} három próbálkozás után sikertelen: {last_error}"
    ) from last_error


def source_preserving_translation_fallback(event, error):
    """Return a transparent Hungarian wrapper when every translation provider is unavailable."""
    articles = []
    for article in event.get("articles") or []:
        original_title = str(article.get("title") or "Cím nem érhető el").strip()
        original_summary = str(article.get("summary") or "").strip()
        articles.append({
            "title": "Eredeti cím: " + original_title,
            "summary": (
                "A magyar fordítási szolgáltatás átmenetileg nem érhető el. "
                "Az eredeti forrásösszefoglaló: "
                + (original_summary or "A forrás nem közölt külön összefoglalót.")
            ),
        })
    return {
        "event_title": "Nemzetközi hír – a magyar fordítás átmenetileg nem érhető el",
        "articles": articles,
        "language": "hu",
        "translation_mode": "source_preserving_fallback",
        "translation_error": str(error)[:500],
    }


def get_recent_agora_figures(
    supabase, edition_limit=3, exclude_edition_date=None,
    include_candidate_history=False,
):
    """Resolve historical persona IDs from the latest editions, including a replaced current issue."""
    query = (
        supabase.table("shard_content_items").select("metadata,status")
        .eq("section_code", "research_frontier")
    )
    if not include_candidate_history:
        query = query.eq("status", "published")
    response = query.order("collected_at", desc=True).limit(1000).execute()

    catalog = json.loads(
        Path("agora_historical_figures.json").read_text(encoding="utf-8")
    )
    id_by_name = {
        re.sub(r"\s+", " ", str(item.get("name") or "").strip().casefold()): item.get("id")
        for item in catalog.get("figures", [])
        if item.get("id") and item.get("name")
    }
    editions, seen, figure_ids = [], set(), []
    rows = list(response.data or [])
    rows.sort(
        key=lambda row: str((row.get("metadata") or {}).get("edition_date") or ""),
        reverse=True,
    )
    for row in rows:
        metadata = row.get("metadata") or {}
        if metadata.get("content_type") not in {"agora_hungary", "agora_world"}:
            continue
        date = str(metadata.get("edition_date") or "")
        if not date or (exclude_edition_date and date >= str(exclude_edition_date)):
            continue
        if date not in seen:
            if len(seen) >= edition_limit:
                continue
            seen.add(date)
            editions.append(date)
        if date in seen:
            for figure in metadata.get("historical_figures") or []:
                figure_id = figure.get("figure_id")
                if not figure_id:
                    normalized_name = re.sub(
                        r"\s+", " ", str(figure.get("name") or "").strip().casefold()
                    )
                    figure_id = id_by_name.get(normalized_name)
                if figure_id and figure_id not in figure_ids:
                    figure_ids.append(figure_id)
    return {"edition_dates": editions, "figure_ids": figure_ids}


def get_recent_agora_events(
    supabase, limit=1000, edition_limit=3, exclude_edition_date=None
):
    """Load event identities from the latest three AGORA editions, not an arbitrary row slice."""
    response = (
        supabase.table("shard_content_items")
        .select("metadata")
        .eq("section_code", "research_frontier")
        .order("collected_at", desc=True)
        .limit(limit)
        .execute()
    )
    recent = []
    seen = set()
    seen_editions = set()
    rows = list(response.data or [])
    rows.sort(
        key=lambda row: str((row.get("metadata") or {}).get("edition_date") or ""),
        reverse=True,
    )
    for row in rows:
        metadata = row.get("metadata") or {}
        if metadata.get("content_type") not in {"agora_hungary", "agora_world"}:
            continue
        date = str(metadata.get("edition_date") or "")
        if not date or (exclude_edition_date and date >= str(exclude_edition_date)):
            continue
        if date not in seen_editions:
            if len(seen_editions) >= edition_limit:
                continue
            seen_editions.add(date)
        if date not in seen_editions:
            continue
        for event in metadata.get("news_items") or []:
            event_id = event.get("event_id")
            identity = (event.get("scope"), event_id)
            if not event_id or identity in seen:
                continue
            seen.add(identity)
            recent.append({
                "scope": event.get("scope"),
                "event_id": event_id,
                "title": event.get("title"),
                "article_summaries": event.get("article_summaries") or [],
                "sources": [
                    {"publisher": source.get("publisher"), "title": source.get("title")}
                    for source in (event.get("sources") or [])[:5]
                ],
            })
    return recent


def save_content_item(supabase, record):
    section_code = record["section_code"]
    content_type = record["metadata"]["content_type"]
    edition_date = record["metadata"]["edition_date"]
    existing_query = (
        supabase.table("shard_content_items")
        .select("id,status")
        .eq("section_code", section_code)
    )
    reissue_mode = os.getenv("AGORA_REISSUE_MODE", "").strip().lower() == "true"
    regenerate_mode = os.getenv("AGORA_REGENERATE_MODE", "").strip().lower() == "true"
    if reissue_mode and not regenerate_mode:
        # Historical reissues keep published records untouched. A same-edition
        # AGORA regeneration deliberately updates the two existing linked records
        # in place, preserving their current status and IDs.
        existing_query = existing_query.eq("status", "candidate")
    existing = (
        existing_query
        .contains("metadata", {"edition_date": edition_date, "content_type": content_type})
        .limit(1)
        .execute()
    )
    if existing.data:
        current = existing.data[0]
        if current.get("status") == "candidate" or os.getenv("AGORA_FORCE_UPDATE_EXISTING") == "true":
            update_record = dict(record)
            update_record["status"] = current.get("status") or record["status"]
            response = (
                supabase.table("shard_content_items")
                .update(update_record)
                .eq("id", current["id"])
                .execute()
            )
            if not response.data:
                raise RuntimeError(f"{content_type}: a meglévő jelölt frissítése nem igazolható.")
            LOGGER.info("%s: meglévő napi jelölt frissítve.", content_type)
            return current["id"]
        LOGGER.info("%s: már kiválasztott tartalom, változatlanul hagyva (force update kikapcsolva).", content_type)
        return current["id"]

    response = supabase.table("shard_content_items").insert(record).execute()
    if not response.data:
        raise RuntimeError(f"{content_type}: a Supabase-beszúrás nem adott vissza rekordot.")
    LOGGER.info("%s: új napi tartalom mentve.", content_type)
    return response.data[0]["id"]



def _load_frozen_agora_events(supabase, edition_date):
    """Reuse the two already-selected news stories; never rerun RSS selection on regeneration."""
    response = (
        supabase.table("shard_content_items")
        .select("metadata,status")
        .eq("section_code", "research_frontier")
        .contains("metadata", {"edition_date": edition_date})
        .execute()
    )
    by_scope = {}
    for row in response.data or []:
        metadata = row.get("metadata") or {}
        content_type = metadata.get("content_type")
        scope = "hungary" if content_type == "agora_hungary" else (
            "international" if content_type == "agora_world" else None
        )
        if not scope:
            continue
        news_items = metadata.get("news_items") or []
        if len(news_items) != 1:
            continue
        news = news_items[0]
        sources = news.get("verified_sources") or news.get("sources") or []
        summaries = news.get("article_summaries") or []
        if not news.get("event_id") or not news.get("title") or not sources:
            continue
        articles = []
        for index, source in enumerate(sources):
            summary = summaries[index] if index < len(summaries) else {}
            url = str(source.get("url") or "").strip()
            if not url.startswith(("https://", "http://")):
                continue
            articles.append({
                "source_name": source.get("publisher") or "Hírforrás",
                "source_code": source.get("source_code") or source.get("publisher"),
                "title": summary.get("title") or source.get("title") or news.get("title"),
                "summary": summary.get("summary") or "",
                "url": url,
                "published_at": source.get("published_at"),
            })
        if not articles:
            continue
        event = {
            "event_id": news["event_id"],
            "scope": scope,
            "representative_title": news["title"],
            "title": news["title"],
            "articles": articles,
            "summary": articles[0].get("summary") or "",
            "frozen_from_accepted_edition": True,
            "frozen_figure_ids": [
                str(figure.get("figure_id") or "")
                for figure in (metadata.get("historical_figures") or [])
                if figure.get("figure_id")
            ][:2],
            "frozen_positions": {
                str(figure.get("figure_id") or ""): {
                    "position": figure.get("position") or "",
                    "provocative_question": figure.get("provocative_question") or "",
                    "figure_name": figure.get("name") or "",
                    "figure_role": figure.get("role") or "",
                    "figure_nationality": figure.get("nationality"),
                    "figure_lifespan": figure.get("lifespan") or figure.get("figure_lifespan") or "",
                }
                for figure in (metadata.get("historical_figures") or [])
                if figure.get("figure_id") and figure.get("position")
            },
            "frozen_verdict": str(metadata.get("agora_verdict") or ""),
        }
        if scope == "international":
            event["hungarian_translation"] = {
                "event_title": news["title"],
                "articles": [{"title": item["title"], "summary": item["summary"]} for item in articles],
                "language": "hu",
                "translation_mode": "reused_accepted_translation",
            }
        by_scope[scope] = event
    if set(by_scope) != set(REQUIRED_SCOPES):
        return None
    return list(by_scope.values())


def enrich_frozen_agora_sources(frozen_events):
    """Refresh evidence for the already accepted event IDs without selecting replacement news."""
    collection = retry_stage("AGORA elfogadott hírek forráskiegészítése", collect_all)
    refreshed = retry_stage(
        "AGORA forrásesemények csoportosítása",
        lambda: build_pipeline_result(collection, shortlist_limit=30),
    )
    by_id = {item.get("event_id"): item for item in refreshed.get("groups", [])}
    enriched = []
    for frozen in frozen_events:
        event_id = frozen.get("event_id")
        current = by_id.get(event_id)
        if not current:
            raise RuntimeError(
                f"AGORA: a már elfogadott {event_id} esemény nem található a friss RSS-adatokban; "
                "a hírt nem cseréljük le automatikusan."
            )
        articles = current.get("articles") or []
        publishers = {
            str(item.get("source_code") or item.get("source_name") or "").strip().casefold()
            for item in articles
            if (item.get("source_code") or item.get("source_name"))
            and str(item.get("url") or "").startswith(("https://", "http://"))
        }
        urls = {
            str(item.get("url") or "").strip()
            for item in articles
            if str(item.get("url") or "").startswith(("https://", "http://"))
        }
        if len(publishers) < 2 or len(urls) < 2:
            raise RuntimeError(
                f"AGORA: a már elfogadott {event_id} eseményhez nem sikerült két független "
                "kiadótól származó eredeti cikk-URL-t igazolni; a hírválasztás változatlan marad."
            )
        merged = dict(current)
        for key in (
            "event_id", "scope", "representative_title", "title",
            "frozen_from_accepted_edition", "frozen_figure_ids",
            "frozen_positions", "frozen_verdict", "hungarian_translation",
        ):
            if key in frozen:
                merged[key] = frozen[key]
        merged["articles"] = articles
        enriched.append(merged)
    return {
        "generated_at": refreshed.get("generated_at"),
        "pipeline": "FROZEN_ACCEPTED_NEWS_WITH_REFRESHED_SOURCE_EVIDENCE",
        "groups": enriched,
    }


def run(edition_date=None):
    edition_date = edition_date or datetime.now(TIMEZONE).date().isoformat()
    LOGGER.info("AGORA automatizálás indul: %s", edition_date)

    supabase = get_supabase_client()
    regenerate_mode = os.getenv("AGORA_REGENERATE_MODE", "").strip().lower() == "true"
    frozen_events = None if regenerate_mode else _load_frozen_agora_events(supabase, edition_date)
    if frozen_events:
        pipeline = enrich_frozen_agora_sources(frozen_events)
        LOGGER.info(
            "A két elfogadott AGORA-hír változatlan; csak a két független forrás bizonyítékát frissítettük RSS-ből."
        )
    else:
        collection = retry_stage('AGORA RSS-gyűjtés', collect_all)
        if not collection.get("candidates"):
            raise RuntimeError("Az AGORA RSS-gyűjtés egyetlen jelöltet sem adott.")
        pipeline = retry_stage('AGORA eseményfeldolgozás', lambda: build_pipeline_result(collection, shortlist_limit=30))
        LOGGER.info("Első AGORA-hírválasztás: RSS-ből determinisztikusan.")
    client = GeminiClient()
    reissue_mode = os.getenv("AGORA_REISSUE_MODE", "").lower() == "true"
    history_exclusion = None if reissue_mode else edition_date
    recent_events = get_recent_agora_events(
        supabase, limit=1000, edition_limit=3,
        exclude_edition_date=history_exclusion,
    )
    recent_figures = get_recent_agora_figures(
        supabase,
        edition_limit=3,
        exclude_edition_date=history_exclusion,
        include_candidate_history=reissue_mode,
    )
    LOGGER.info(
        "Korábbi AGORA-események: %s; személyrotáció: %s fő / %s lapszám; újrakiadás=%s",
        len(recent_events), len(recent_figures["figure_ids"]),
        len(recent_figures["edition_dates"]), reissue_mode,
    )
    historical_figures = json.loads(
        Path("agora_historical_figures.json").read_text(encoding="utf-8")
    )
    # AI editorial is intentionally single-pass: retrying the whole stage multiplies
    # every Gemini request and can exhaust the shared daily quota.
    editorial = build_editorial_output(
        pipeline, historical_figures,
        gemini_client=client, recent_events=recent_events,
        recent_figure_ids=recent_figures["figure_ids"]
    )
    for scope in REQUIRED_SCOPES:
        decision = (editorial.get("daily_editorial", {}).get(scope) or {}).get("news_selection") or {}
        LOGGER.info(
            "%s hírválasztás: státusz=%s, jelöltek=%s, kiválasztott=%s",
            scope, decision.get("status"), decision.get("candidate_count"),
            decision.get("selected_event_id") or "nincs",
        )
    international_item = editorial.get("daily_editorial", {}).get("international") or {}
    international_id = (international_item.get("historical_selection") or {}).get("event_id")
    international_event = next(
        (item for item in pipeline.get("groups", []) if item.get("event_id") == international_id),
        None,
    )
    if international_event is None:
        raise RuntimeError("A nemzetközi hír magyar fordítása nem készíthető el: nincs kiválasztott esemény.")
    if international_event.get("hungarian_translation", {}).get("translation_mode") == "reused_accepted_translation":
        translation = international_event["hungarian_translation"]
        if not translation.get("translation_review"):
            translation["translation_review"] = review_hungarian_translation(
                international_event, translation, client
            )
        LOGGER.info("A korábban elfogadott magyar hírfordítás változatlanul megőrizve és újraellenőrizve.")
    else:
        try:
            international_event["hungarian_translation"] = translate_event_to_hungarian(
                international_event, client
            )
            LOGGER.info("A nemzetközi AGORA-hír magyar fordítása elkészült.")
        except Exception as error:
            # Translation is an enhancement, not a publication dependency.
            international_event["hungarian_translation"] = (
                source_preserving_translation_fallback(international_event, error)
            )
            LOGGER.exception(
                "A nemzetközi AGORA fordítása nem érhető el; átlátható, "
                "eredeti szöveget megőrző tartalék-megjelenítés készül."
            )

    qa_report = automated_quality_gate(pipeline, editorial, client=client)
    records = build_content_items(pipeline, editorial, qa_report, edition_date)
    from agora_quality_gate import enforce_export_quality
    qa_report = enforce_export_quality(records, qa_report, edition_date=edition_date)
    for record in records:
        metadata = record.setdefault("metadata", {})
        metadata["qa_status"] = qa_report.get("status")
        metadata["qa_engine"] = qa_report.get("qa_engine")
        metadata["qa_summary"] = qa_report.get("summary")
        metadata["qa_offline_export"] = qa_report.get("offline_export_qa")

    saved = [save_content_item(supabase, record) for record in records]
    LOGGER.info("AGORA sikeresen integrálva: %s", ", ".join(record["metadata"]["content_type"] for record in records))
    return {
        "edition_date": edition_date,
        "content_item_ids": saved,
        "sections": [record["metadata"]["content_type"] for record in records],
        "qa": qa_report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition-date", help="Target WORLD SHARDS date (YYYY-MM-DD); defaults to Budapest today.")
    parser.add_argument("--output", help="Optional JSON result path.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    result = run(args.edition_date)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
