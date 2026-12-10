"""Regenerate exactly one failed WORLD SHARDS section without rerunning the edition."""
import logging
import os

import edition_processor
import publish_edition
import edition_builder
from edition_schedule import edition_manifest, expected_item_count

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("world-shards-manual-section-recovery")


AGORA_PARTS = {
    "agora_hungary": "MAGYAR AGORA",
    "agora_world": "WORLD AGORA",
}


def select_missing_agora_parts(existing_rows, candidates_by_type):
    """Select only missing AGORA halves, never reusing an already linked item."""
    existing_notes = {
        row.get("editor_note")
        for row in existing_rows
        if row.get("section_code") == "research_frontier"
    }
    linked_ids = {
        str(row.get("content_item_id"))
        for row in existing_rows
        if row.get("content_item_id")
    }
    selected = {}
    for content_type, editor_note in AGORA_PARTS.items():
        if editor_note in existing_notes:
            continue
        candidates = candidates_by_type.get(content_type) or []
        candidate = next(
            (
                item for item in candidates
                if item.get("id") and str(item.get("id")) not in linked_ids
            ),
            None,
        )
        if candidate:
            selected[content_type] = candidate
    return selected


def agora_insertion_position(existing_rows, missing_types):
    """Keep the two AGORA parts together at the front of the edition."""
    notes_to_positions = {
        row.get("editor_note"): int(row.get("position") or 0)
        for row in existing_rows
        if row.get("section_code") == "research_frontier"
        and row.get("editor_note") in set(AGORA_PARTS.values())
    }
    if not notes_to_positions:
        return 1
    if "agora_hungary" in missing_types:
        world_position = notes_to_positions.get("WORLD AGORA")
        if world_position is not None:
            return world_position
    if "agora_world" in missing_types:
        hungary_position = notes_to_positions.get("MAGYAR AGORA")
        if hungary_position is not None:
            return hungary_position + 1
    return min(notes_to_positions.values())






def main():
    edition_date = (os.getenv("EDITION_DATE") or "").strip()
    section_code = (os.getenv("SECTION_CODE") or "").strip()
    if not edition_date:
        raise RuntimeError("Hiányzik a kiadás dátuma.")
    manifest = edition_manifest(edition_date)
    allowed_sections = set(manifest["counts"]) | {"agora"}
    if section_code not in allowed_sections:
        raise RuntimeError("A kiválasztott rovat ezen a napon nem aktív.")

    supabase = edition_processor.get_supabase_client()
    edition_response = (
        supabase.table("shard_editions")
        .select("id,edition_date,title,status,metadata")
        .eq("edition_date", edition_date)
        .in_("status", ["draft", "published"])
        .limit(1)
        .execute()
    )
    if not edition_response.data:
        raise RuntimeError(f"Nem található draft vagy published kiadás: {edition_date}.")
    edition = edition_response.data[0]

    rows_response = (
        supabase.table("shard_edition_items")
        .select(
            "id,edition_id,content_item_id,section_code,position,editor_note,"
            "processing_status,display_title,display_summary,display_body"
        )
        .eq("edition_id", edition["id"])
        .order("position")
        .execute()
    )
    all_rows = rows_response.data or []

    if section_code == "agora":
        os.environ["AGORA_REGENERATE_MODE"] = "true"
        os.environ["AGORA_FORCE_UPDATE_EXISTING"] = "true"
        import agora_automation
        agora_automation.run(edition_date)
        rows_response = (
            supabase.table("shard_edition_items")
            .select("id,edition_id,content_item_id,section_code,position,editor_note,processing_status,display_title,display_summary,display_body")
            .eq("edition_id", edition["id"]).order("position").execute()
        )
        all_rows = rows_response.data or []
        targets = [
            row for row in all_rows
            if row.get("section_code") == "research_frontier"
            and row.get("editor_note") in set(AGORA_PARTS.values())
        ]

        existing_notes = {row.get("editor_note") for row in targets}
        missing_types = [
            content_type for content_type, editor_note in AGORA_PARTS.items()
            if editor_note not in existing_notes
        ]
        candidates_by_type = {
            content_type: edition_builder.get_candidates(
                supabase,
                "research_frontier",
                limit=10,
                edition_date=edition_date,
                content_type=content_type,
            )
            for content_type in missing_types
        }
        missing_candidates = select_missing_agora_parts(targets, candidates_by_type)
        if set(missing_candidates) != set(missing_types):
            missing = sorted(set(missing_types) - set(missing_candidates))
            raise RuntimeError(
                "Az AGORA helyreállítás nem talált minden hiányzó részt: %s." % missing
            )

        if missing_candidates:
            selected_parts = list(missing_candidates.items())
            selected_candidates = [candidate for _, candidate in selected_parts]
            position = agora_insertion_position(all_rows, missing_types)
            shifted = []
            inserted_ids = []
            try:
                for existing in sorted(
                    [row for row in all_rows if int(row.get("position") or 0) >= position],
                    key=lambda row: int(row.get("position") or 0),
                    reverse=True,
                ):
                    old_position = int(existing.get("position") or 0)
                    supabase.table("shard_edition_items").update({
                        "position": old_position + len(selected_candidates)
                    }).eq("id", existing["id"]).execute()
                    shifted.append((existing["id"], old_position))

                links = [{
                    "edition_id": edition["id"],
                    "content_item_id": candidate["id"],
                    "section_code": "research_frontier",
                    "position": position + offset,
                    "editor_note": AGORA_PARTS[content_type],
                    "processing_status": "pending",
                } for offset, (content_type, candidate) in enumerate(selected_parts)]
                inserted = supabase.table("shard_edition_items").insert(links).execute()
                inserted_rows = inserted.data or []
                inserted_ids.extend(row.get("id") for row in inserted_rows if row.get("id"))
                if len(inserted_rows) != len(links):
                    raise RuntimeError("A hiányzó AGORA-részek nem kapcsolhatók a kiadáshoz.")
                supabase.table("shard_content_items").update({"status": "selected"}).in_(
                    "id", [candidate["id"] for candidate in selected_candidates]
                ).execute()
                targets.extend(inserted_rows)
            except Exception:
                if inserted_ids:
                    supabase.table("shard_edition_items").delete().in_("id", inserted_ids).execute()
                for row_id, old_position in sorted(shifted, key=lambda pair: pair[1]):
                    supabase.table("shard_edition_items").update({
                        "position": old_position
                    }).eq("id", row_id).execute()
                raise

        if len(targets) != 2 or {row.get("editor_note") for row in targets} != set(AGORA_PARTS.values()):
            raise RuntimeError("Az AGORA helyreállítás nem hozta létre pontosan a magyar és a világ részt.")

        targets.sort(key=lambda row: int(row.get("position") or 0))
        for target in targets:
            supabase.table("shard_edition_items").update({
                "processing_status": "pending",
                "display_title": None,
                "display_summary": None,
                "display_body": None,
            }).eq("id", target["id"]).execute()
            target["processing_status"] = "pending"
    else:
        targets = [
            row for row in all_rows
            if row.get("section_code") == section_code
            and row.get("editor_note") not in {"MAGYAR AGORA", "WORLD AGORA"}
            and not (row.get("processing_status") == "completed" and row.get("display_title") and row.get("display_summary") and row.get("display_body"))
        ]
        # A failed artwork candidate with missing catalog metadata should not be retried forever.
        # Reject that source and let recovery select a different verified artwork candidate.
        replacement_position = None
        if section_code == "art_of_the_day" and targets:
            for failed in [row for row in targets if row.get("processing_status") == "failed"]:
                replacement_position = min(replacement_position or int(failed.get("position") or 1), int(failed.get("position") or 1))
                if failed.get("content_item_id"):
                    supabase.table("shard_content_items").update({"status": "rejected"}).eq("id", failed["content_item_id"]).execute()
                supabase.table("shard_edition_items").delete().eq("id", failed["id"]).execute()
            targets = [row for row in targets if row.get("processing_status") != "failed"]
            if not targets:
                all_rows = [row for row in all_rows if row.get("processing_status") != "failed" or row.get("section_code") != "art_of_the_day"]
        # The Language of the Day copy is authored in Hungarian; keep it out of the translation path.
        if section_code == "language_of_the_day":
            for language_row in targets:
                if language_row.get("content_item_id"):
                    supabase.table("shard_content_items").update({"source_language": "hu"}).eq("id", language_row["content_item_id"]).execute()
        if not targets:
            # A missing section may have no edition-item row yet. Reuse an existing candidate;
            # for the new learning sections and date-selected World Explorer, recollect first.
            if section_code in {"language_of_the_day", "cisa_daily_challenge"}:
                import daily_learning_collector
                try:
                    daily_learning_collector.main()
                except Exception:
                    logger.exception("A napi tanulási gyűjtő részleges hibát adott; a meglévő jelöltet még ellenőrzöm.")
            elif section_code == "editorial_oracle":
                import editorial_oracle_collector
                editorial_oracle_collector.main()
            elif section_code == "team_up":
                import team_up_collector
                team_up_collector.main()
            elif section_code == "world_explorer":
                if manifest["world_explorer_type"] == "destination":
                    import shards_collector_m13
                    try:
                        shards_collector_m13.main()
                    except Exception:
                        logger.exception("Az M1.3 gyűjtő részleges hibát adott; a meglévő jelöltet még ellenőrzöm.")
                else:
                    import world_explorer_space_collector
                    try:
                        world_explorer_space_collector.main()
                    except Exception:
                        logger.exception("A World Explorer gyűjtő részleges hibát adott; a meglévő jelöltet még ellenőrzöm.")
            elif section_code in {"the_thinker", "fundamentals", "battlefield"}:
                import shards_collector_m13
                try:
                    shards_collector_m13.main()
                except Exception:
                    logger.exception("Az M1.3 gyűjtő részleges hibát adott; a meglévő jelöltet még ellenőrzöm.")
            elif section_code in {"unsolved", "closing"}:
                existing_candidates = (
                    edition_builder.get_candidates(supabase, "unsolved", limit=100)
                    if section_code == "unsolved"
                    else edition_builder.select_closing_items(supabase, edition_date, manifest["closing_type"], recent_history=[])
                )
                if not existing_candidates:
                    import shards_collector_m14
                    try:
                        shards_collector_m14.main()
                    except Exception:
                        logger.exception("Az M1.4 gyűjtő részleges hibát adott; a meglévő jelöltet még ellenőrzöm.")

            if section_code == "closing":
                candidates = edition_builder.select_closing_items(
                    supabase, edition_date, manifest["closing_type"], recent_history=[]
                )
            elif section_code == "research_frontier":
                existing_papers = [row for row in all_rows if row.get("section_code") == "research_frontier" and row.get("editor_note") not in {"MAGYAR AGORA", "WORLD AGORA"}]
                needed = max(1, manifest["counts"]["research_frontier"] - len(existing_papers))
                candidates = edition_builder.choose_research_candidates(
                    edition_builder.get_candidates(supabase, section_code, limit=25, edition_date=None), limit=needed
                )
            else:
                scoped_date = edition_date if section_code in {"music_of_the_day", "monster_hunt", "vs", "captain_bridge", "team_up", "language_of_the_day", "cisa_daily_challenge"} else None
                if section_code == "world_explorer" and manifest["world_explorer_type"] != "destination":
                    scoped_date = edition_date
                candidates = edition_builder.get_candidates(
                    supabase, section_code, limit=20, edition_date=scoped_date,
                    content_type=section_code if section_code in {"monster_hunt", "team_up"} else None,
                )
                if section_code == "world_explorer":
                    if manifest["world_explorer_type"] == "destination":
                        candidates = [item for item in candidates if (item.get("metadata") or {}).get("world_explorer_type") not in {"life", "exoplanet"}]
                    else:
                        candidates = [item for item in candidates if (item.get("metadata") or {}).get("world_explorer_type") == manifest["world_explorer_type"]]
                if section_code == "art_of_the_day":
                    candidates = [
                        item for item in candidates
                        if item.get("image_url")
                        and (item.get("metadata") or {}).get("artist")
                        and (item.get("metadata") or {}).get("medium")
                    ]
            if not candidates:
                raise RuntimeError("Nem található újra felhasználható forrástartalom a(z) %s rovat helyreállításához." % section_code)
            selected_candidates = candidates if section_code == "research_frontier" else [candidates[0]]
            max_position = max((int(row.get("position") or 0) for row in all_rows), default=0)
            closing_positions = [
                int(row.get("position") or 0) for row in all_rows
                if row.get("section_code") == "closing"
            ]
            oracle_positions = [
                int(row.get("position") or 0) for row in all_rows
                if row.get("section_code") == "editorial_oracle"
            ]
            if section_code == "editorial_oracle":
                position = max_position + 1
            elif replacement_position is not None:
                position = replacement_position
            else:
                position = (
                    min(closing_positions) if closing_positions
                    else min(oracle_positions) if oracle_positions
                    else max_position + 1
                )

            shifted = []
            inserted_ids = []
            try:
                for existing in sorted(
                    [row for row in all_rows if int(row.get("position") or 0) >= position],
                    key=lambda row: int(row.get("position") or 0),
                    reverse=True,
                ):
                    old_position = int(existing.get("position") or 0)
                    supabase.table("shard_edition_items").update({
                        "position": old_position + len(selected_candidates)
                    }).eq("id", existing["id"]).execute()
                    shifted.append((existing["id"], old_position))

                links = [{
                    "edition_id": edition["id"], "content_item_id": candidate["id"],
                    "section_code": section_code, "position": position + offset,
                    "processing_status": "pending",
                } for offset, candidate in enumerate(selected_candidates)]
                inserted = supabase.table("shard_edition_items").insert(links).execute()
                inserted_ids.extend(row.get("id") for row in (inserted.data or []) if row.get("id"))
                if len(inserted.data or []) != len(links):
                    raise RuntimeError("A helyreállított rovat nem kapcsolható a kiadáshoz.")
            except Exception:
                if inserted_ids:
                    supabase.table("shard_edition_items").delete().in_("id", inserted_ids).execute()
                for row_id, old_position in sorted(shifted, key=lambda pair: pair[1]):
                    supabase.table("shard_edition_items").update({
                        "position": old_position
                    }).eq("id", row_id).execute()
                raise
            supabase.table("shard_content_items").update({"status": "selected"}).in_("id", [candidate["id"] for candidate in selected_candidates]).execute()
            targets = inserted.data
    if not targets:
        raise RuntimeError(f"A(z) {section_code} rovatban nincs helyreállítható hibás tétel.")

    os.environ["WORLD_SHARDS_MANUAL_RECOVERY"] = "true"
    for row in targets:
        logger.info(
            "Kézi rovat-helyreállítás: %s / pozíció %s / státusz %s",
            section_code, row.get("position"), row.get("processing_status"),
        )
        supabase.table("shard_edition_items").update({
            "processing_status": "pending",
        }).eq("id", row["id"]).execute()
        row["processing_status"] = "pending"
        try:
            edition_processor.process_item(supabase, row)
        except Exception:
            supabase.table("shard_edition_items").update({
                "processing_status": "failed",
            }).eq("id", row["id"]).execute()
            raise

    verified_rows = (
        supabase.table("shard_edition_items")
        .select(
            "id,content_item_id,section_code,position,editor_note,processing_status,"
            "display_title,display_summary,display_body"
        )
        .eq("edition_id", edition["id"])
        .order("position")
        .execute().data or []
    )
    target_ids = {str(row["id"]) for row in targets}
    verified_targets = [row for row in verified_rows if str(row["id"]) in target_ids]
    if len(verified_targets) != len(targets) or any(
        row.get("processing_status") != "completed"
        or not row.get("display_title")
        or not row.get("display_summary")
        or not row.get("display_body")
        for row in verified_targets
    ):
        raise RuntimeError(f"A(z) {section_code} rovat kézi helyreállítása nem igazolható.")

    completed_rows = [
        row for row in verified_rows
        if row.get("processing_status") == "completed"
        and row.get("display_title") and row.get("display_summary") and row.get("display_body")
    ]
    missing = publish_edition.missing_logical_sections(completed_rows, edition_date)
    if edition.get("status") == "published":
        publish_edition.mark_linked_content_published(supabase, verified_targets)
    metadata = edition.get("metadata") if isinstance(edition.get("metadata"), dict) else {}
    metadata["missing_sections"] = missing
    metadata["planned_item_count"] = expected_item_count(edition_date)
    metadata["edition_manifest_version"] = 1
    metadata["edition_parity"] = manifest["parity"]
    metadata["publication_mode"] = "partial" if missing else "full"
    metadata["manual_section_recovery"] = {
        "last_recovered_section": section_code,
        "recovered_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
    }
    supabase.table("shard_editions").update({"metadata": metadata}).eq("id", edition["id"]).execute()

    logger.info(
        "A(z) %s rovat kézi helyreállítása sikeres. Továbbra is hiányzó rovatok: %s",
        section_code, missing or "nincs",
    )
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("recovered=true\n")
            output.write(f"section_code={section_code}\n")
            output.write(f"remaining_failed_sections={len(missing)}\n")
            output.write(f"edition_status={edition.get('status', 'draft')}\n")


if __name__ == "__main__":
    main()
