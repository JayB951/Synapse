"""Manually publish only fully processed items after all three AI quotas are exhausted."""
import json
import logging
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from supabase import create_client
from content_deduplication import load_recently_published, is_duplicate
from edition_schedule import expected_item_count

TZ = ZoneInfo("Europe/Budapest")
LOGGER = logging.getLogger("world-shards-partial-publisher")


def validate_ready_positions(ready, expected_total):
    positions = [int(item["position"]) for item in ready]
    if any(position < 1 or position > expected_total for position in positions):
        raise RuntimeError(f"A részleges kiadás pozíciója kívül esik a napi manifesten (1–{expected_total}).")
    if len(positions) != len(set(positions)):
        raise RuntimeError("A részleges kiadásban ismétlődő kiadási pozíció szerepel.")
    return positions

def validate_mandatory_agora(ready):
    """Manual emergency publication must also contain both completed AGORA blocks."""
    notes = [item.get("editor_note") for item in ready]
    missing = [
        note for note in ("MAGYAR AGORA", "WORLD AGORA")
        if notes.count(note) != 1
    ]
    if missing:
        raise RuntimeError(
            "A kézi részleges publikációt blokkolja a kötelező AGORA-kapu; "
            "hiányzó vagy duplikált blokkok: " + ", ".join(missing)
        )



def output(**values):
    path = os.getenv("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            for key, value in values.items():
                handle.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    target_date = os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
    if target_date != datetime.now(TZ).date().isoformat():
        raise RuntimeError("A kézi vészpublikálás kizárólag a mai budapesti kiadásra engedélyezett.")
    expected_total = expected_item_count(target_date)
    db = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY"))

    quota = (
        db.table("shard_ai_quota_status")
        .select("groq_exhausted,gemini_exhausted,cloudflare_exhausted")
        .eq("edition_date", target_date).limit(1).execute().data or []
    )
    if not quota or not all(quota[0].get(k) is True for k in (
        "groq_exhausted", "gemini_exhausted", "cloudflare_exhausted"
    )):
        raise RuntimeError("Vészpublikálás tiltva: nincs igazolva mindhárom AI-szolgáltató napi kvótakimerülése.")

    request_row = (
        db.table("shard_partial_publish_requests")
        .select("status")
        .eq("edition_date", target_date).limit(1).execute().data or []
    )
    if not request_row or request_row[0].get("status") not in {"requested", "processing"}:
        raise RuntimeError("Vészpublikálás tiltva: nem található érvényes kézi indítási kérés.")

    edition_rows = (
        db.table("shard_editions")
        .select("id,edition_date,title,introduction,status,metadata")
        .eq("edition_date", target_date).eq("status", "draft").limit(1).execute().data or []
    )
    if not edition_rows:
        raise RuntimeError("Nincs publikálható napi draft.")
    edition = edition_rows[0]
    edition_id = edition["id"]

    all_items = (
        db.table("shard_edition_items")
        .select("id,content_item_id,section_code,position,editor_note,processing_status,display_title,display_summary,display_body")
        .eq("edition_id", edition_id).order("position").execute().data or []
    )
    ready = [
        item for item in all_items
        if item.get("processing_status") == "completed"
        and all(str(item.get(field) or "").strip() for field in ("display_title", "display_summary", "display_body"))
        and item.get("content_item_id")
    ]
    if not ready:
        raise RuntimeError("Nincs egyetlen teljesen feldolgozott rovat sem; vészpublikálás nem lehetséges.")
    if len(ready) >= expected_total:
        raise RuntimeError("A kiadás teljes; a normál automatikus publikációs útvonalat kell használni.")
    validate_mandatory_agora(ready)
    valid_positions = validate_ready_positions(ready, expected_total)
    ids = [item["content_item_id"] for item in ready]
    if len(ids) != len(set(ids)):
        raise RuntimeError("A részleges kiadásban ismétlődő forrásrekord szerepel.")

    sources = (
        db.table("shard_content_items")
        .select("id,section_code,title,summary,source_name,source_url,collected_at,status,metadata,image_url,gallery_images")
        .in_("id", ids).execute().data or []
    )
    source_by_id = {str(row["id"]): row for row in sources}
    if len(source_by_id) != len(set(ids)):
        raise RuntimeError("Nem minden kész rovat forrásrekordja érhető el; a publikáció leállt.")

    current_ids = set(ids)
    history = [
        row for row in load_recently_published(db)
        if str(row.get("id")) not in current_ids
    ]
    seen = list(history)
    duplicates = []
    for row in sources:
        if is_duplicate(row, seen):
            duplicates.append(row.get("title") or row.get("source_url") or row.get("id"))
        else:
            seen.append(row)
    if duplicates:
        raise RuntimeError("A részleges kiadás 365 napos duplikációs kapun fennakadt: " + "; ".join(duplicates[:8]))

    missing_positions = sorted(
        set(range(1, expected_total + 1)) - {int(item["position"]) for item in ready}
    )
    metadata = dict(edition.get("metadata") or {})
    metadata.update({
        "publication_mode": "partial",
        "manual_force_publish": True,
        "completed_count": len(ready),
        "expected_count": expected_total,
        "missing_positions": missing_positions,
        "ai_quota_exhausted": ["groq", "gemini", "cloudflare"],
        "partial_published_at": datetime.now(TZ).isoformat(),
    })
    published_edition = dict(edition)
    published_edition.update({"status": "published", "metadata": metadata})

    archive = {
        "schema_version": 1,
        "archive_type": "world_shards_edition",
        "archived_at": datetime.now(TZ).isoformat(),
        "edition": published_edition,
        "items": ready,
        "source_by_id": source_by_id,
    }
    archive_dir = Path(os.getenv("WORLD_SHARDS_ARCHIVE_DIR", "world-shards-archive"))
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"edition-{target_date}.json"
    temporary = archive_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(archive_path)

    db.table("shard_partial_publish_requests").update({
        "status": "processing", "completed_count": len(ready), "expected_count": expected_total
    }).eq("edition_date", target_date).execute()

    updated = (
        db.table("shard_editions")
        .update({"status": "published", "published_at": datetime.now(TZ).isoformat(), "metadata": metadata})
        .eq("id", edition_id).eq("status", "draft").execute().data or []
    )
    if not updated:
        raise RuntimeError("A draft publikált státuszra váltása nem igazolható.")
    verify = (
        db.table("shard_editions").select("id,status,metadata")
        .eq("id", edition_id).limit(1).execute().data or []
    )
    if not verify or verify[0].get("status") != "published":
        raise RuntimeError("A részleges publikáció utóellenőrzése sikertelen.")

    db.table("shard_content_items").update({"status": "published"}).in_("id", ids).execute()
    db.table("shard_partial_publish_requests").update({
        "status": "published", "published_at": datetime.now(TZ).isoformat(),
        "completed_count": len(ready)
    }).eq("edition_date", target_date).execute()

    output(published=True, partial=True, completed_count=len(ready), expected_count=expected_total, archive_path=archive_path)
    LOGGER.info("KÉZI RÉSZLEGES PUBLIKÁCIÓ: %s/%s elem – %s", len(ready), expected_total, target_date)


if __name__ == "__main__":
    main()
