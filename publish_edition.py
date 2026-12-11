"""
WORLD SHARDS – Date-specific publication gate
Publishes the active Budapest-local edition, allowing at most three failed logical sections.
"""
import json
import logging
import os
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from resilient_storage import create_resilient_client
from content_deduplication import load_recently_published, is_duplicate
from edition_schedule import edition_manifest, expected_counts as schedule_expected_counts
EXPECTED_COUNTS = schedule_expected_counts()
EXPECTED_TOTAL = sum(EXPECTED_COUNTS.values())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("world-shards-publisher")
TIMEZONE = ZoneInfo("Europe/Budapest")


def get_target_edition_date():
    """Return the Budapest-local date; never publish an older leftover draft."""
    return os.getenv("EDITION_DATE") or datetime.now(TIMEZONE).date().isoformat()


def get_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)

def write_github_output(**values):
    output_path = os.getenv("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as output:
        for key, value in values.items():
            output.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


def expected_counts_for_date(edition_date=None):
    return schedule_expected_counts(edition_date)

def missing_logical_sections(items, edition_date=None):
    """Count missing logical sections; the two AGORA columns are one rovat."""
    expected = edition_manifest(edition_date)["counts"]
    actual = Counter(item.get("section_code") for item in items)
    missing = {}
    research_items = [
        item for item in items
        if item.get("section_code") == "research_frontier"
        and item.get("editor_note") not in {"MAGYAR AGORA", "WORLD AGORA"}
    ]
    if len(research_items) < expected.get("research_frontier", 0):
        missing["research_frontier"] = expected.get("research_frontier", 0) - len(research_items)
    for section, count in expected.items():
        if section != "research_frontier" and actual.get(section, 0) < count:
            missing[section] = count - actual.get(section, 0)
    agora_notes = Counter(item.get("editor_note") for item in items if item.get("section_code") == "research_frontier")
    if any(agora_notes.get(note, 0) != 1 for note in ("MAGYAR AGORA", "WORLD AGORA")):
        missing["agora"] = 1
    return missing

def validate_full_edition(items, edition_date=None):
    """Allow publication with at most three failed logical sections for this date."""
    manifest = edition_manifest(edition_date)
    expected = expected_counts_for_date(edition_date)
    total = manifest["planned_item_count"]
    actual = Counter(item.get("section_code") for item in items)
    missing = missing_logical_sections(items, edition_date)
    unexpected = {section: count for section, count in actual.items() if section not in expected or count > expected[section]}
    if unexpected:
        raise RuntimeError("Ismeretlen vagy túl sok rovat-elem: %s." % unexpected)
    # Both AGORA blocks are mandatory for every publication mode. This is
    # stricter than the general <=3 failed-section tolerance and cannot be
    # bypassed by the partial-edition allowance.
    if "agora" in missing:
        write_github_output(
            missing_sections=";".join(missing),
            missing_section_names="; ".join(missing),
            edition_completion="%s/%s" % (len(items), total),
            failed_section_count=len(missing),
            publication_blocker="mandatory_agora_missing",
            publication_mode="blocked",
        )
        raise RuntimeError(
            "A publikálási kapu blokkolta a kiadást: kötelező AGORA-tartalom hiányzik "
            "(MAGYAR AGORA és WORLD AGORA egyaránt szükséges); hibák=%s." % missing
        )
    if len(missing) > 3:
        write_github_output(missing_sections=";".join(missing), missing_section_names="; ".join(missing),
                            edition_completion="%s/%s" % (len(items), total), failed_section_count=len(missing),
                            publication_mode="blocked")
        raise RuntimeError("A publikálási kapu blokkolta a kiadást: %s hibás rovat (maximum 3); hibák=%s." % (len(missing), missing))
    logger.info("Publikálási kapu: %s/%s tétel; %s hibás logikai rovat.", len(items), total, len(missing))
    write_github_output(missing_sections=";".join(missing),
                        missing_section_names="; ".join(missing) or "Nincs hiányzó rovat",
                        edition_completion="%s/%s" % (len(items), total), failed_section_count=len(missing))
    return actual

def save_local_archive(edition, items, supabase):
    """Persist the complete validated edition before attempting the DB status change."""
    content_ids = list(dict.fromkeys(
        item["content_item_id"] for item in items if item.get("content_item_id")
    ))
    source_by_id = {}
    if content_ids:
        try:
            response = (
                supabase.table("shard_content_items")
                .select("id,source_name,source_url,image_url,metadata")
                .in_("id", content_ids)
                .execute()
            )
            source_by_id = {str(row["id"]): row for row in (response.data or [])}
        except Exception:
            # Article bodies remain complete in shard_edition_items. Missing source
            # decoration must not prevent preserving or emailing the edition.
            logger.exception(
                "A forrás-metaadatok lekérése nem sikerült; "
                "a tartalmi archívum ezek nélkül is elkészül."
            )

    archive = {
        "schema_version": 1,
        "archive_type": "world_shards_edition",
        "archived_at": datetime.now(TIMEZONE).isoformat(),
        "edition": edition,
        "items": items,
        "source_by_id": source_by_id,
    }
    archive_dir = Path(os.getenv("WORLD_SHARDS_ARCHIVE_DIR", "world-shards-archive"))
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"edition-{edition['edition_date']}.json"
    temporary_path = archive_path.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(archive, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(archive_path)
    logger.info("Az ellenőrzött kiadás helyi archívumba mentve: %s", archive_path)
    return str(archive_path)


def validate_global_deduplication(supabase, items):
    """Fail closed if any current edition item repeats a prior 365-day publication."""
    content_ids = [item.get("content_item_id") for item in items if item.get("content_item_id")]
    current_response = (
        supabase.table("shard_content_items")
        .select("id,section_code,title,summary,source_name,source_url,collected_at,status,metadata")
        .in_("id", content_ids)
        .execute()
    )
    current_records = current_response.data or []
    if len(current_records) != len(set(content_ids)):
        raise RuntimeError("A kiadás forrásrekordjai nem kérdezhetők le hiánytalanul; duplikációs kapu leállt.")
    current_ids = {str(item.get("id")) for item in current_records}
    history = [
        item for item in load_recently_published(supabase)
        if str(item.get("id")) not in current_ids
    ]
    duplicates = []
    seen = list(history)
    for item in current_records:
        if is_duplicate(item, seen):
            duplicates.append(item.get("title") or item.get("source_url") or item.get("id"))
        else:
            seen.append(item)
    if duplicates:
        raise RuntimeError(
            "Globális 365 napos duplikáció: " + "; ".join(duplicates[:10])
            + ". A kiadás draft marad."
        )
    logger.info("Globális 365 napos duplikációs kapu sikeres (%s tétel).", len(current_records))


def mark_linked_content_published(supabase, items):
    """Mark the source records as published once their edition is published."""
    content_ids = [
        item.get("content_item_id") for item in items if item.get("content_item_id")
    ]
    if not content_ids or len(set(content_ids)) != len(content_ids):
        raise RuntimeError("A publikált kiadástételekhez nem tartoznak egyedi forrásrekordok.")

    supabase.table("shard_content_items").update(
        {"status": "published"}
    ).in_("id", content_ids).execute()

    verified = (
        supabase.table("shard_content_items")
        .select("id,status")
        .in_("id", content_ids)
        .execute().data or []
    )
    actual = {str(row["id"]): row.get("status") for row in verified}
    if len(actual) != len(content_ids) or any(
        actual.get(str(content_id)) != "published" for content_id in content_ids
    ):
        raise RuntimeError(f"A kiadás forrásrekordjainak publikált státusza nem igazolható ({len(actual)}/{len(content_ids)} rekord; teljes kiadásnál {EXPECTED_TOTAL} tétel az elvárt).")
    logger.info("Mind a %s meglévő kiadástétel forrásrekordja published státuszt kapott.", len(content_ids))


def discard_incomplete_edition_items(supabase, edition_id, items):
    """Exclude failed rows from this email/archive while retaining them for UI recovery."""
    incomplete = [
        item for item in items
        if not (
            item.get("processing_status") == "completed"
            and bool(item.get("display_title"))
            and bool(item.get("display_summary"))
            and bool(item.get("display_body"))
            and bool(item.get("content_item_id"))
        )
    ]
    if incomplete:
        logger.warning(
            "A kiadásból %s hibás tétel kimarad a publikált tartalomból, "
            "de az adatbázisban megmarad kézi rovat-helyreállításhoz: %s",
            len(incomplete),
            [f"{item.get('section_code')}@{item.get('position')}" for item in incomplete],
        )
    return [
        item for item in items
        if item not in incomplete
    ]


def main():
    supabase = get_client()

    target_date = get_target_edition_date()
    daily_expected_counts = expected_counts_for_date(target_date)
    daily_expected_total = edition_manifest(target_date)["planned_item_count"]
    logger.info("Publikálási cél dátuma (Europe/Budapest): %s", target_date)

    edition_response = (
        supabase.table("shard_editions")
        .select("id,edition_date,title,status,metadata")
        .eq("edition_date", target_date)
        .eq("status", "draft")
        .order("edition_date", desc=True)
        .limit(1)
        .execute()
    )
    if not edition_response.data:
        raise RuntimeError("Nincs publikálásra váró draft kiadás.")

    edition = edition_response.data[0]
    edition_id = edition["id"]
    logger.info("Ellenőrzött kiadás: %s (%s)", edition["title"], edition["edition_date"])

    items_response = (
        supabase.table("shard_edition_items")
        .select(
            "id,content_item_id,section_code,position,processing_status,editor_note,"
            "display_title,display_summary,display_body"
        )
        .eq("edition_id", edition_id)
        .order("position")
        .execute()
    )
    items = items_response.data or []

    if not items:
        raise RuntimeError("A kiadás teljesen üres; publikálás megtagadva.")

    items = discard_incomplete_edition_items(supabase, edition_id, items)
    if not items:
        raise RuntimeError("A kiadásban egyetlen teljes rovat sem maradt; publikálás megtagadva.")

    actual_counts = Counter(item.get("section_code") for item in items)
    unexpected = {
        section: count for section, count in actual_counts.items()
        if section not in daily_expected_counts or count > daily_expected_counts[section]
    }
    if unexpected:
        raise RuntimeError(f"Ismeretlen vagy túl sok rovat-elem: {unexpected}. A kiadás draft marad.")

    editor_notes = Counter(item.get("editor_note") for item in items)
    for note in ("MAGYAR AGORA", "WORLD AGORA"):
        if editor_notes.get(note, 0) > 1:
            raise RuntimeError(f"Duplikált AGORA-rovat: {note}. A kiadás draft marad.")

    positions = [item.get("position") for item in items]
    if (
        len(positions) != len(set(positions))
        or any(not isinstance(position, int) or position < 1 or position > daily_expected_total for position in positions)
    ):
        raise RuntimeError("A pozíciók hibásak vagy ismétlődnek. A kiadás draft marad.")

    validate_global_deduplication(supabase, items)

    missing_sections = missing_logical_sections(items, target_date)
    # The date manifest defines the expected roster; no inactive section is required.
    validate_full_edition(items, target_date)
    metadata = edition.get("metadata") if isinstance(edition.get("metadata"), dict) else {}
    metadata["publication_mode"] = "partial" if missing_sections else "full"
    metadata["missing_sections"] = missing_sections
    edition["metadata"] = metadata
    logger.info("Kiadás: %s; tételek: %s/%s; hiányzó rovatok: %s",
                "RÉSZLEGES" if missing_sections else "TELJES",
                len(items), daily_expected_total, missing_sections or "nincs")

    # A validált teljes vagy részleges kiadás előbb helyi archívumba kerül.
    # Így a DB-státuszváltás hibája nem semmisíti meg a kész magazint.
    archive_path = save_local_archive(edition, items, supabase)
    # The archive is a recovery artifact, not proof of online publication.
    write_github_output(archive_path=archive_path)

    try:
        update_response = (
            supabase.table("shard_editions")
            .update({"status": "published", "published_at": datetime.now(timezone.utc).isoformat(), "metadata": metadata})
            .eq("id", edition_id)
            .eq("status", "draft")
            .execute()
        )
        if not update_response.data:
            raise RuntimeError("A publikálási státuszváltás nem igazolható.")

        verify_response = (
            supabase.table("shard_editions")
            .select("id,status,edition_date,title")
            .eq("id", edition_id)
            .limit(1)
            .execute()
        )
        if not verify_response.data or verify_response.data[0].get("status") != "published":
            raise RuntimeError("A publikálás utáni visszaellenőrzés sikertelen.")

        mark_linked_content_published(supabase, items)
        if getattr(supabase, "local_fallback_used", False):
            raise RuntimeError("A Supabase-kliens helyi fallbackot használt; az online publikáció nem igazolható.")
        # Persist a published archive only after Supabase status is read back as published.
        edition["status"] = "published"
        edition["published_at"] = datetime.now(timezone.utc).isoformat()
        save_local_archive(edition, items, supabase)
    except Exception as exc:
        logger.exception(
            "A Supabase publikációs státuszváltása nem sikerült; "
            "a helyi archívum megmaradt, de online publikáció hiányában e-mail nem küldhető: %s",
            exc,
        )
        write_github_output(archive_path=archive_path, published=False)
        # Keep the recovery archive, but never treat it as a deliverable publication.
        raise RuntimeError("A kiadás archívumban megőrződött, de az online publikáció nem igazolható.")

    logger.info(
        "AUTOMATIKUS PUBLIKÁLÁS SIKERES: %s – %s (%s/%s elem).",
        edition["title"], edition["edition_date"], len(items), daily_expected_total
    )
    write_github_output(archive_ready=True, archive_path=archive_path, published=True)

if __name__ == "__main__":
    main()
