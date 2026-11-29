"""Safely back up and remove one WORLD SHARDS edition before a controlled rebuild.

This script uses the direct Supabase client deliberately: a destructive reissue must
never fall back to a local SQLite cache and report a false success.
"""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from supabase import create_client


def get_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SECRET_KEY are required.")
    return create_client(url, key)


def fetch_backup(db, edition_date):
    editions = (
        db.table("shard_editions")
        .select("*")
        .eq("edition_date", edition_date)
        .execute()
        .data or []
    )
    if len(editions) != 1:
        raise RuntimeError(
            f"Expected exactly one edition for {edition_date}; found {len(editions)}."
        )
    edition = editions[0]
    items = (
        db.table("shard_edition_items")
        .select("*")
        .eq("edition_id", edition["id"])
        .order("position")
        .execute()
        .data or []
    )
    if not items:
        raise RuntimeError("The target edition has no edition-item rows; refusing deletion.")
    content_ids = list(dict.fromkeys(
        item.get("content_item_id") for item in items if item.get("content_item_id")
    ))
    if len(content_ids) != len(items):
        raise RuntimeError("At least one edition item has no content_item_id; refusing deletion.")
    sources = (
        db.table("shard_content_items")
        .select("*")
        .in_("id", content_ids)
        .execute()
        .data or []
    )
    if {str(row["id"]) for row in sources} != {str(value) for value in content_ids}:
        raise RuntimeError("Could not back up every linked content item; refusing deletion.")
    item_ids = [row["id"] for row in items]
    ratings = (
        db.table("shard_article_ratings").select("*")
        .in_("edition_item_id", item_ids).execute().data or []
    )
    feedback = (
        db.table("shard_article_feedback").select("*")
        .in_("edition_item_id", item_ids).execute().data or []
    )
    return {
        "backup_schema": "world-shards-reissue-backup-v1",
        "backed_up_at": datetime.now(timezone.utc).isoformat(),
        "edition_date": edition_date,
        "edition": edition,
        "edition_items": items,
        "content_items": sources,
        "ratings": ratings,
        "feedback": feedback,
    }


def save_backup(backup, path):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(backup, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    print(
        f"Backup ready: edition={backup['edition']['id']}, "
        f"items={len(backup['edition_items'])}, "
        f"content_items={len(backup['content_items'])}, path={target}"
    )


def restore_source_statuses(db, backup):
    """Undo the candidate-pool reset if a later destructive step was blocked."""
    restored = []
    for source in backup.get("content_items", []):
        source_id = source.get("id")
        original_status = source.get("status")
        if not source_id or not original_status:
            raise RuntimeError("Backup is missing a source ID or original status.")
        (
            db.table("shard_content_items")
            .update({"status": original_status})
            .eq("id", source_id)
            .execute()
        )
        restored.append((source_id, original_status))

    verified = (
        db.table("shard_content_items")
        .select("id,status")
        .in_("id", [item[0] for item in restored])
        .execute()
        .data or []
    )
    actual = {str(row["id"]): row.get("status") for row in verified}
    if len(actual) != len(restored) or any(
        actual.get(str(source_id)) != status for source_id, status in restored
    ):
        raise RuntimeError("Could not verify restoration of original content statuses.")
    print(f"Restored {len(restored)} source records to their backed-up statuses.")


def execute_reissue(db, backup):
    edition = backup["edition"]
    edition_date = backup["edition_date"]
    edition_id = edition["id"]

    current = (
        db.table("shard_editions")
        .select("id,edition_date,status")
        .eq("id", edition_id)
        .limit(1)
        .execute()
        .data or []
    )
    if not current or current[0].get("edition_date") != edition_date:
        raise RuntimeError("Edition changed after backup; refusing destructive operation.")

    current_items = (
        db.table("shard_edition_items")
        .select("id,content_item_id")
        .eq("edition_id", edition_id)
        .execute()
        .data or []
    )
    expected_ids = {str(row["id"]) for row in backup["edition_items"]}
    current_ids = {str(row["id"]) for row in current_items}
    if current_ids != expected_ids:
        raise RuntimeError("Edition items changed after backup; refusing destructive operation.")

    if backup.get("ratings") or backup.get("feedback"):
        raise RuntimeError(
            "The old edition has ratings or feedback attached. "
            "They must be exported and migrated before deleting edition items."
        )

    source_ids = [row["id"] for row in backup["content_items"]]
    # Return every source used by the old issue to the candidate pool so the
    # standard builder can assemble and process a fresh 17-item edition.
    (
        db.table("shard_content_items")
        .update({"status": "candidate"})
        .in_("id", source_ids)
        .execute()
    )
    reset_rows = (
        db.table("shard_content_items")
        .select("id,status")
        .in_("id", source_ids)
        .execute()
        .data or []
    )
    if len(reset_rows) != len(source_ids) or any(row.get("status") != "candidate" for row in reset_rows):
        raise RuntimeError("Could not verify that all source items returned to candidate status.")

    (
        db.table("shard_edition_items")
        .delete()
        .eq("edition_id", edition_id)
        .execute()
    )
    remaining_items = (
        db.table("shard_edition_items")
        .select("id")
        .eq("edition_id", edition_id)
        .execute()
        .data or []
    )
    if remaining_items:
        raise RuntimeError("Could not verify deletion of all old edition-item rows.")

    (
        db.table("shard_editions")
        .delete()
        .eq("id", edition_id)
        .eq("edition_date", edition_date)
        .execute()
    )

    remaining = (
        db.table("shard_editions")
        .select("id")
        .eq("edition_date", edition_date)
        .execute()
        .data or []
    )
    if remaining:
        raise RuntimeError("A shard_editions row for the target date still exists.")

    print(
        f"Old edition removed: {edition_date}; "
        f"{len(backup['edition_items'])} edition rows deleted; "
        f"{len(source_ids)} source records returned to candidate."
    )


def restore_edition(db, backup):
    """Restore the exact backed-up edition if a rebuild fails before publication."""
    edition = backup["edition"]
    edition_id = edition["id"]
    edition_date = backup["edition_date"]
    existing = (
        db.table("shard_editions").select("id,status")
        .eq("edition_date", edition_date).execute().data or []
    )
    if len(existing) > 1:
        raise RuntimeError("Rollback found multiple editions for the target date.")
    if existing and existing[0]["id"] != edition_id:
        replacement_id = existing[0]["id"]
        replacement_items = (
            db.table("shard_edition_items").select("content_item_id")
            .eq("edition_id", replacement_id).execute().data or []
        )
        replacement_content_ids = [
            row["content_item_id"] for row in replacement_items if row.get("content_item_id")
        ]
        db.table("shard_editions").delete().eq("id", replacement_id).execute()
        if replacement_content_ids:
            db.table("shard_content_items").update({"status": "candidate"}).in_(
                "id", replacement_content_ids
            ).execute()
        existing = []

    if not existing:
        db.table("shard_editions").insert(edition).execute()
    else:
        db.table("shard_editions").update(edition).eq("id", edition_id).execute()

    current_items = (
        db.table("shard_edition_items").select("id")
        .eq("edition_id", edition_id).execute().data or []
    )
    if current_items:
        db.table("shard_edition_items").delete().eq("edition_id", edition_id).execute()
    db.table("shard_edition_items").insert(backup["edition_items"]).execute()

    for source in backup["content_items"]:
        db.table("shard_content_items").update(
            {"status": source["status"]}
        ).eq("id", source["id"]).execute()

    verified = (
        db.table("shard_edition_items").select("id")
        .eq("edition_id", edition_id).execute().data or []
    )
    if {row["id"] for row in verified} != {
        row["id"] for row in backup["edition_items"]
    }:
        raise RuntimeError("Rollback verification failed: edition items differ from backup.")
    print(
        f"Original published edition restored: {edition_date}; "
        f"{len(verified)} edition items."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition-date", required=True)
    parser.add_argument("--backup", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--restore-source-statuses", action="store_true")
    parser.add_argument("--restore-edition", action="store_true")
    args = parser.parse_args()

    if args.edition_date != "2026-11-29":
        raise RuntimeError("This one-time reissue tool is locked to edition 2026-11-29.")

    db = get_client()
    if not args.execute and not args.restore_source_statuses and not args.restore_edition:
        backup = fetch_backup(db, args.edition_date)
        save_backup(backup, args.backup)
        return

    backup_path = Path(args.backup)
    if not backup_path.exists():
        raise RuntimeError("Verified pre-deletion backup file is missing.")
    backup = json.loads(backup_path.read_text(encoding="utf-8"))
    if (
        backup.get("backup_schema") != "world-shards-reissue-backup-v1"
        or backup.get("edition_date") != args.edition_date
    ):
        raise RuntimeError("Backup file does not match the locked target edition.")
    if args.restore_source_statuses:
        restore_source_statuses(db, backup)
        return
    if args.restore_edition:
        restore_edition(db, backup)
        return
    execute_reissue(db, backup)


if __name__ == "__main__":
    main()
