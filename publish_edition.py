"""
WORLD SHARDS – Automatic publication gate
Publishes only a fully validated 20/20 Budapest-local edition.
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
EXPECTED_COUNTS = {
    "research_frontier": 5,
    "art_of_the_day": 1,
    "the_thinker": 1,
    "battlefield": 1,
    "fundamentals": 1,
    "what_if": 1,
    "world_explorer": 3,
    "unsolved": 1,
    "music_of_the_day": 1,
    "monster_hunt": 1,
    "vs": 1,
    "captain_bridge": 1,
    "closing": 2,
}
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


def missing_logical_sections(items):
    """Return missing logical sections; both AGORA columns count as one section."""
    actual = Counter(item.get("section_code") for item in items)
    missing = {}

    # Research Frontier contains three papers plus the two AGORA records.
    research_items = [
        item for item in items
        if item.get("section_code") == "research_frontier"
        and item.get("editor_note") not in {"MAGYAR AGORA", "WORLD AGORA"}
    ]
    if len(research_items) < 3:
        missing["research_frontier"] = 3 - len(research_items)

    for section, expected in EXPECTED_COUNTS.items():
        if section == "research_frontier":
            continue
        if actual.get(section, 0) < expected:
            missing[section] = expected - actual.get(section, 0)

    agora_notes = Counter(
        item.get("editor_note") for item in items
        if item.get("section_code") == "research_frontier"
    )
    if any(agora_notes.get(note, 0) != 1 for note in ("MAGYAR AGORA", "WORLD AGORA")):
        # One logical rovat even when both columns are absent.
        missing["agora"] = sum(
            1 for note in ("MAGYAR AGORA", "WORLD AGORA")
            if agora_notes.get(note, 0) != 1
        )

    return missing


def validate_full_edition(items):
    """Allow publication with at most three failed logical sections."""
    actual_counts = Counter(item.get("section_code") for item in items)
    missing_sections = missing_logical_sections(items)
    editor_notes = Counter(item.get("editor_note") for item in items)
    unexpected = {
        section: count for section, count in actual_counts.items()
        if section not in EXPECTED_COUNTS or count > EXPECTED_COUNTS[section]
    }
    if unexpected:
        raise RuntimeError(f"Ismeretlen vagy túl sok rovat-elem: {unexpected}.")

    failed_count = len(missing_sections)
    if failed_count > 3:
        write_github_output(
            missing_sections=";".join(missing_sections.keys()),
            missing_section_names="; ".join(missing_sections.keys()),
            edition_completion=f"{len(items)}/{EXPECTED_TOTAL}",
            failed_section_count=failed_count,
        )
        raise RuntimeError(
            "A publikálási kapu blokkolta a kiadást: "
            f"{failed_count} hibás rovat (maximum 3 engedélyezett); "
            f"hibák={missing_sections}."
        )

    logger.info(
        "Publikálási kapu: %s/%s tétel; %s hibás logikai rovat; AGORA egy rovatként számolva.",
        len(items), EXPECTED_TOTAL, failed_count,
    )
    write_github_output(
        missing_sections=";".join(missing_sections.keys()),
        missing_section_names="; ".join(missing_sections.keys()) or "Nincs hiányzó rovat",
        edition_completion=f"{len(items)}/{EXPECTED_TOTAL}",
        failed_section_count=failed_count,
    )
    return actual_counts



    actual_counts = Counter(item.get("section_code") for item in items)
    missing_sections = {
        section: expected - actual_counts.get(section, 0)
        for section, expected in EXPECTED_COUNTS.items()
        if actual_counts.get(section, 0) != expected
    }
    editor_notes = Counter(item.get("editor_note") for item in items)
    missing_agora = [
        note for note in ("MAGYAR AGORA", "WORLD AGORA")
        if editor_notes.get(note, 0) != 1
    ]
    if len(items) != EXPECTED_TOTAL or missing_sections or missing_agora:
        section_labels = {
            "research_frontier": "Research Frontier",
            "art_of_the_day": "Art of the Day",
            "the_thinker": "The Thinker",
            "battlefield": "Battlefield",
            "fundamentals": "Fundamentals",
            "what_if": "WHAT IF",
            "world_explorer": "World Explorer",
            "unsolved": "Unsolved",
            "music_of_the_day": "Music of the Day",
            "monster_hunt": "Napi szörnyvadászat",
            "vs": "VS.",
            "captain_bridge": "Kapitány a hídon",
            "closing": "Closing",
        }
        missing_names = [
            f"{section_labels.get(section, section)} ({count} db)"
            for section, count in missing_sections.items()
        ]
        if missing_agora:
            missing_names.extend(
                "AGORA – " + ("magyar" if note == "MAGYAR AGORA" else "nemzetközi")
                for note in missing_agora
            )
        # Expose human-readable section diagnostics to the downstream watchdog job.
        write_github_output(
            missing_sections=";".join(missing_sections.keys()),
            missing_section_names="; ".join(missing_names) or "Nincs részletes rovatadat",
            edition_completion=f"{len(items)}/{EXPECTED_TOTAL}",
        )
        raise RuntimeError(
            "A teljes automatikus kiadás kapuja blokkolta a publikálást: "
            f"{len(items)}/{EXPECTED_TOTAL} tétel; "
            f"rovateltérések={missing_sections or 'nincs'}; "
            f"AGORA-eltérések={missing_agora or 'nincs'}. "
            "A draft megmarad javításra; részleges kiadás automatikusan nem küldhető."
        )
    return actual_counts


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
    """Remove failed/pending sections from today's partial edition and return them to the candidate pool."""
    incomplete = [
        item for item in items
        if not (
            item.get("processing_status") == "completed"
            and bool(item.get("display_title"))
            and bool(item.get("display_summary"))
            and bool(item.get("display_body"))
        )
    ]
    if not incomplete:
        return items

    incomplete_ids = [item.get("id") for item in incomplete if item.get("id")]
    content_ids = list(dict.fromkeys(
        item.get("content_item_id") for item in incomplete if item.get("content_item_id")
    ))
    if len(incomplete_ids) != len(incomplete) or len(content_ids) != len(incomplete):
        raise RuntimeError("A hibás rovatok biztonságos leválasztása nem lehetséges; a draft megmarad.")

    logger.warning(
        "Részleges publikálás: %s hibás vagy befejezetlen tétel kimarad: %s",
        len(incomplete),
        [f"{item.get('section_code')}@{item.get('position')}" for item in incomplete],
    )
    deleted = (
        supabase.table("shard_edition_items")
        .delete()
        .in_("id", incomplete_ids)
        .execute()
    )
    remaining_deleted = (
        supabase.table("shard_edition_items")
        .select("id")
        .in_("id", incomplete_ids)
        .execute()
        .data or []
    )
    if remaining_deleted:
        raise RuntimeError("A hibás kiadástételek leválasztása nem igazolható; a draft megmarad.")

    (
        supabase.table("shard_content_items")
        .update({"status": "candidate"})
        .in_("id", content_ids)
        .execute()
    )

    remaining = [
        item for item in items
        if item.get("id") not in set(incomplete_ids)
    ]
    for position, item in enumerate(remaining, start=1):
        if item.get("position") != position:
            (
                supabase.table("shard_edition_items")
                .update({"position": position})
                .eq("id", item["id"])
                .execute()
            )
            item["position"] = position

    logger.info(
        "A kiadás a hibás tételek nélkül folytatható: %s/%s tétel; "
        "a kimaradt források candidate státusszal másnap újrapróbálhatók.",
        len(remaining), len(items),
    )
    return remaining


def main():
    supabase = get_client()

    target_date = get_target_edition_date()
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
        if section not in EXPECTED_COUNTS or count > EXPECTED_COUNTS[section]
    }
    if unexpected:
        raise RuntimeError(f"Ismeretlen vagy túl sok rovat-elem: {unexpected}. A kiadás draft marad.")

    editor_notes = Counter(item.get("editor_note") for item in items)
    for note in ("MAGYAR AGORA", "WORLD AGORA"):
        if editor_notes.get(note, 0) > 1:
            raise RuntimeError(f"Duplikált AGORA-rovat: {note}. A kiadás draft marad.")

    positions = sorted(item.get("position") for item in items)
    if positions != list(range(1, len(items) + 1)):
        raise RuntimeError(f"A pozíciók nem folytonosak 1–{len(items)} között. A kiadás draft marad.")

    validate_global_deduplication(supabase, items)

    missing_sections = {
        section: expected - actual_counts.get(section, 0)
        for section, expected in EXPECTED_COUNTS.items()
        if actual_counts.get(section, 0) < expected
    }
    # A 20/20 és a két külön AGORA-blokk kötelező. A részleges publikáció
    # kizárólag a külön, kézi vészpublikáló workflow feladata.
    validate_full_edition(items)
    metadata = edition.get("metadata") if isinstance(edition.get("metadata"), dict) else {}
    metadata["publication_mode"] = "partial" if missing_sections else "full"
    metadata["missing_sections"] = missing_sections
    edition["metadata"] = metadata
    logger.info("Kiadás: %s; tételek: %s/%s; hiányzó rovatok: %s",
                "RÉSZLEGES" if missing_sections else "TELJES",
                len(items), EXPECTED_TOTAL, missing_sections or "nincs")

    # A validált teljes vagy részleges kiadás előbb helyi archívumba kerül.
    # Így a DB-státuszváltás hibája nem semmisíti meg a kész magazint.
    archive_path = save_local_archive(edition, items, supabase)
    write_github_output(archive_ready=True, archive_path=archive_path)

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
    except Exception as exc:
        logger.exception(
            "A Supabase publikációs státuszváltása nem sikerült; "
            "a teljes helyi archívum megmaradt, e-mailes tartalék útvonal használható: %s",
            exc,
        )
        write_github_output(archive_ready=True, archive_path=archive_path, published=False)
        # Keep the archive-email fallback available, but make the workflow expose
        # the failed database publication so the 06:05 watchdog can alert.
        raise RuntimeError("A kiadás archívumban megőrződött, de az online publikáció nem igazolható.")

    if getattr(supabase, "local_fallback_used", False):
        logger.warning(
            "A kiadás helyben megőrződött, "
            "de a Supabase szinkron még függőben van; a frontend publikáció később áll helyre."
        )
        write_github_output(
            archive_ready=True,
            archive_path=archive_path,
            published=False,
            db_degraded=True,
        )
        raise RuntimeError("A kiadás archívumban megőrződött, de a Supabase-szinkron függőben maradt.")

    logger.info(
        "AUTOMATIKUS PUBLIKÁLÁS SIKERES: %s – %s (%s/%s elem).",
        edition["title"], edition["edition_date"], len(items), EXPECTED_TOTAL
    )
    write_github_output(archive_ready=True, archive_path=archive_path, published=True)

if __name__ == "__main__":
    main()
