"""Regenerate both AGORA tracks and refresh only their rows in an existing edition.

This command never rebuilds the rest of WORLD SHARDS and never sends an email.
"""
import json
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import edition_processor
from agora_automation import get_supabase_client, run as run_agora
from edition_builder import add_agora_to_existing_edition

LOGGER = logging.getLogger("agora-edition-regenerator")
TIMEZONE = ZoneInfo("Europe/Budapest")
AGORA_TYPES = {"agora_hungary", "agora_world"}
EDITOR_NOTES = {
    "agora_hungary": "MAGYAR AGORA",
    "agora_world": "WORLD AGORA",
}


def _one(query, description):
    rows = query.execute().data or []
    if len(rows) != 1:
        raise RuntimeError(f"{description}: pontosan egy rekord szükséges, talált: {len(rows)}.")
    return rows[0]


def regenerate(edition_date=None):
    target_date = edition_date or datetime.now(TIMEZONE).date().isoformat()
    db = get_supabase_client()

    edition = _one(
        db.table("shard_editions")
        .select("id,edition_date,status,metadata")
        .eq("edition_date", target_date)
        .limit(2),
        f"Napi kiadás ({target_date})",
    )
    if edition.get("status") not in {"draft", "published"}:
        raise RuntimeError(
            f"AGORA-frissítés tiltva: a kiadás státusza {edition.get('status')!r}."
        )

    LOGGER.info("Teljes AGORA-újragenerálás indul: %s", target_date)
    result = run_agora(target_date)
    if not result.get("qa", {}).get("approved"):
        raise RuntimeError("Az AGORA minőségkapuja nem hagyta jóvá az új tartalmat.")
    if set(result.get("sections") or []) != AGORA_TYPES:
        raise RuntimeError(
            "A teljes AGORA-újragenerálás nem adott vissza magyar és nemzetközi rovatot."
        )

    # Add a missing AGORA link, if the current published edition lacks one.
    add_agora_to_existing_edition(db, edition, target_date)

    edition_rows = (
        db.table("shard_edition_items")
        .select(
            "id,edition_id,content_item_id,section_code,position,editor_note,"
            "processing_status,display_title,display_summary,display_body"
        )
        .eq("edition_id", edition["id"])
        .order("position")
        .execute()
        .data or []
    )
    source_ids = [
        row["content_item_id"] for row in edition_rows
        if row.get("content_item_id")
    ]
    sources = (
        db.table("shard_content_items")
        .select("id,title,summary,body,status,metadata")
        .in_("id", source_ids)
        .execute()
        .data or []
    ) if source_ids else []
    source_by_id = {str(row["id"]): row for row in sources}

    agora_rows = []
    for row in edition_rows:
        source = source_by_id.get(str(row.get("content_item_id")))
        content_type = (source.get("metadata") or {}).get("content_type") if source else None
        if content_type in AGORA_TYPES:
            agora_rows.append((row, source, content_type))

    actual_types = [content_type for _, _, content_type in agora_rows]
    if len(agora_rows) != 2 or set(actual_types) != AGORA_TYPES:
        raise RuntimeError(
            "A kiadásban nem található pontosan egy MAGYAR AGORA és egy WORLD AGORA rekord."
        )
    for _, source, content_type in agora_rows:
        metadata = source.get("metadata") or {}
        if metadata.get("qa_status") != "approved":
            raise RuntimeError(f"{content_type}: a mentett tartalom nem jóváhagyott.")
        if content_type == "agora_world":
            news = metadata.get("news_items") or []
            if len(news) != 1 or not news[0].get("title"):
                raise RuntimeError("WORLD AGORA: hiányos magyar hírfordítási metaadat.")
            summaries = news[0].get("article_summaries") or []
            if not summaries or any(
                not str(item.get("title") or "").strip()
                or not str(item.get("summary") or "").strip()
                for item in summaries
            ):
                raise RuntimeError("WORLD AGORA: minden hírforrásnak teljes magyar címmel és összefoglalóval kell rendelkeznie.")

    # Only the two AGORA display rows are reset and rebuilt. The edition status,
    # other sections, publication record and email delivery are left untouched.
    for row, _, content_type in agora_rows:
        (
            db.table("shard_edition_items")
            .update({
                "processing_status": "pending",
                "display_title": None,
                "display_summary": None,
                "display_body": None,
                "processed_at": None,
                "model_name": None,
            })
            .eq("id", row["id"])
            .execute()
        )
        edition_processor.ACTIVE_AI_MODEL = "AGORA upstream editorial"
        edition_processor._process_item_once(db, row)
        LOGGER.info("%s: a frissített megjelenítési tartalom elmentve.", content_type)

    verified_rows = (
        db.table("shard_edition_items")
        .select("id,content_item_id,processing_status,display_title,display_summary,display_body")
        .eq("edition_id", edition["id"])
        .in_("id", [row["id"] for row, _, _ in agora_rows])
        .execute()
        .data or []
    )
    if len(verified_rows) != 2 or any(
        row.get("processing_status") != "completed"
        or not all(str(row.get(field) or "").strip() for field in (
            "display_title", "display_summary", "display_body"
        ))
        for row in verified_rows
    ):
        raise RuntimeError("Az AGORA két megjelenítési sora nem ment át az utóellenőrzésen.")

    # The backfill helper may have updated planned_item_count and other
    # edition metadata while inserting a missing WORLD AGORA link. Reload it
    # before adding the regeneration audit fields so no metadata is overwritten.
    refreshed_edition = _one(
        db.table("shard_editions")
        .select("id,metadata")
        .eq("id", edition["id"])
        .limit(2),
        "Frissített napi kiadás metaadatai",
    )
    edition_metadata = dict(refreshed_edition.get("metadata") or {})
    edition_metadata.update({
        "agora_regenerated_at": datetime.now(TIMEZONE).isoformat(),
        "agora_regeneration_mode": "agora_only",
        "agora_sections_regenerated": sorted(AGORA_TYPES),
    })
    updated = (
        db.table("shard_editions")
        .update({"metadata": edition_metadata})
        .eq("id", edition["id"])
        .execute()
        .data or []
    )
    if not updated:
        raise RuntimeError("Az AGORA-frissítés kiadásszintű naplózása nem igazolható.")

    summary = {
        "edition_date": target_date,
        "edition_status_unchanged": edition["status"],
        "sections": sorted(AGORA_TYPES),
        "content_item_ids": result.get("content_item_ids"),
        "display_rows_completed": len(verified_rows),
        "qa": result.get("qa"),
        "email_sent": False,
        "other_sections_changed": False,
    }
    LOGGER.info("AGORA-újragenerálás sikeres: %s", target_date)
    return summary


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition-date", help="Célkiadás dátuma YYYY-MM-DD formátumban; alapértelmezés a mai budapesti dátum.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    result = regenerate(args.edition_date)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    with open("agora-regeneration-report.json", "w", encoding="utf-8") as handle:
        handle.write(rendered)
    print(rendered, end="")


if __name__ == "__main__":
    main()
