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
from agora_gemini_engine import GeminiClient, translate_event_to_hungarian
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
    return 2<=len(sentences)<=5 and 35<=words<=120


def automated_quality_gate(pipeline, editorial, now=None):
    """Validate two factual, distinct historical positions and one concise verdict per AGORA."""
    now=now or datetime.now(timezone.utc)
    groups={item.get("event_id"):item for item in pipeline.get("groups",[])}
    errors=[]; summary={}; daily_figure_ids=set()
    for scope in REQUIRED_SCOPES:
        item=editorial.get("daily_editorial",{}).get(scope) or {}
        decision=item.get("news_selection") or {}
        selection=item.get("historical_selection") or {}
        package=item.get("commentary_package") or {}
        event_id=selection.get("event_id"); event=groups.get(event_id)
        if not event or event.get("scope")!=scope:
            errors.append(f"{scope}: nincs megfelelően kiválasztott esemény."); continue
        articles=event.get("articles") or []
        if scope=="international":
            translation=event.get("hungarian_translation") or {}
            translated=translation.get("articles") or []
            if (translation.get("language") != "hu"
                    or not translation.get("event_title")
                    or len(translated) != len(articles)
                    or translation.get("translation_mode") == "source_preserving_fallback"
                    or any(
                        not str(item.get("title") or "").strip()
                        or (articles[index].get("summary") and not str(item.get("summary") or "").strip())
                        for index, item in enumerate(translated)
                    )):
                errors.append("international: hiányzik a teljes, valódi magyar nyelvű hírfordítás.")
        if decision.get("status")!="selected" or decision.get("selected_event_id")!=event_id:
            errors.append(f"{scope}: a hírválasztás nem egyezik a kiválasztott eseménnyel.")
        latest=parse_datetime(event.get("latest_published_at"))
        age=(now-latest).total_seconds()/3600 if latest else None
        fixed_source_fallback = decision.get("selection_method") in {"preferred_source_first_feed_item", "best_available_source_backed_event"}
        if not fixed_source_fallback and (age is None or age < -1 or age > 72):
            errors.append(f"{scope}: a hír nem rendelkezik érvényes, 72 órán belüli dátummal.")
        publishers={str(a.get("source_code")) for a in articles if a.get("source_code")}
        urls={a.get("url") for a in articles if str(a.get("url") or "").startswith(("http://","https://"))}
        if not publishers or not urls:
            errors.append(f"{scope}: legalább egy ellenőrizhető kiadó és cikk-URL szükséges.")
        figures=selection.get("figures") or []
        briefs=package.get("briefs") or []
        if len(figures)!=2 or len({x.get("figure_id") for x in figures})!=2:
            errors.append(f"{scope}: pontosan két különböző történelmi személy szükséges.")
        if len(briefs)!=2 or len({x.get("figure_id") for x in briefs})!=2:
            errors.append(f"{scope}: pontosan két személyes álláspont szükséges.")
        for figure in figures:
            fid=figure.get("figure_id")
            if fid in daily_figure_ids: errors.append(f"{scope}: ugyanaz a történelmi személy két AGORA-hírben szerepel: {fid}.")
            if fid: daily_figure_ids.add(fid)
        for brief in briefs:
            name=brief.get("figure_name") or brief.get("figure_id")
            if not _long_form_ok(brief.get("position")):
                errors.append(f"{scope}/{name}: az álláspont legyen 2–5 mondat és 35–120 szó.")
            question=str(brief.get("provocative_question") or "").strip()
            if not question.endswith("?") or len(question.split())<6:
                errors.append(f"{scope}/{name}: hiányzik a konkrét, személyre szabott kérdés.")
            if not brief.get("evidence_notes") or not brief.get("historical_source_urls") or not brief.get("news_source_urls"):
                errors.append(f"{scope}/{name}: hiányzik a történeti vagy hírforrás-alap.")
        verdict=str(package.get("verdict") or "").strip()
        verdict_sentences=[x for x in re.split(r"(?<=[.!?])\s+",verdict) if x.strip()]
        if not 2<=len(verdict_sentences)<=3 or not 25<=len(verdict.split())<=70:
            errors.append(f"{scope}: a VITA zárásnak 2–3 mondatból és 25–70 szóból kell állnia.")
        if package.get("figure_count")!=2 or package.get("commentary_count")!=2 or package.get("debate_count")!=1:
            errors.append(f"{scope}: a csomag nem két álláspontot és egy VITA-zárást tartalmaz.")
        summary[scope]={"event_id":event_id,"title":event.get("representative_title"),
            "source_count":len(publishers),"historical_figure_count":len(figures),"commentary_count":len(briefs)}
    if len({(editorial.get("daily_editorial",{}).get(scope,{}).get("historical_selection") or {}).get("event_id") for scope in REQUIRED_SCOPES})!=2:
        errors.append("A magyar és a nemzetközi rovat nem használhatja ugyanazt az eseményt.")
    report={"qa_engine":"AGORA_AUTOMATED_PUBLICATION_GATE_M2","status":"approved" if not errors else "blocked",
        "approved":not errors,"generated_at":now.astimezone(timezone.utc).isoformat(),"summary":summary,
        "errors":errors,"human_review_required":False,"publishing_performed":False}
    if errors: raise RuntimeError("AGORA automatikus minőségkapu blokkolta a mentést:\n- "+"\n- ".join(errors))
    return report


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


def run(edition_date=None):
    edition_date = edition_date or datetime.now(TIMEZONE).date().isoformat()
    LOGGER.info("AGORA teljes automatizálás indul: %s", edition_date)

    collection = retry_stage('AGORA RSS-gyűjtés', collect_all)
    if not collection.get("candidates"):
        raise RuntimeError("Az AGORA RSS-gyűjtés egyetlen jelöltet sem adott.")
    pipeline = retry_stage('AGORA eseményfeldolgozás', lambda: build_pipeline_result(collection, shortlist_limit=30))
    client = GeminiClient()
    supabase = get_supabase_client()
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
    try:
        international_event["hungarian_translation"] = translate_event_to_hungarian(
            international_event, client
        )
        LOGGER.info("A nemzetközi AGORA-hír magyar fordítása elkészült.")
    except Exception as error:
        # Translation is an enhancement, not a publication dependency. Preserve
        # every source title and summary and clearly disclose the unavailable
        # translation instead of losing both otherwise-complete AGORA records.
        international_event["hungarian_translation"] = (
            source_preserving_translation_fallback(international_event, error)
        )
        LOGGER.exception(
            "A nemzetközi AGORA fordítása nem érhető el; átlátható, "
            "eredeti szöveget megőrző tartalék-megjelenítés készül."
        )

    qa_report = automated_quality_gate(pipeline, editorial)
    records = build_content_items(pipeline, editorial, qa_report, edition_date)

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
