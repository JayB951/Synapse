"""Resume WORLD SHARDS collection from the date-specific edition manifest."""
import logging
import os
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from content_deduplication import filter_recent_duplicates, load_recently_published
from edition_builder import is_usable_unsolved_candidate
from edition_schedule import edition_manifest, expected_counts, expected_item_count
from resilient_storage import create_resilient_client

LOGGER = logging.getLogger("world-shards-stage-checkpoint")
TZ = ZoneInfo("Europe/Budapest")


def _output(name, value):
    rendered = str(value).lower()
    path = os.getenv("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={rendered}\\n")
    LOGGER.info("%s=%s", name, rendered)


def _records(client):
    response = (
        client.table("shard_content_items")
        .select("id,section_code,title,summary,body,source_url,image_url,status,metadata")
        .eq("status", "candidate")
        .limit(5000)
        .execute()
    )
    return [
        row for row in (response.data or [])
        if isinstance(row, dict) and isinstance(row.get("metadata") or {}, dict)
    ]


def _count(rows, section, predicate=None):
    return sum(
        1 for row in rows
        if row.get("section_code") == section
        and (predicate is None or predicate(row, row.get("metadata") or {}))
    )


def _daily(rows, section, content_type, edition_date):
    return [
        row for row in rows
        if row.get("section_code") == section
        and (row.get("metadata") or {}).get("edition_date") == edition_date
        and (row.get("metadata") or {}).get("content_type") == content_type
        and str(row.get("body") or row.get("summary") or "").strip()
    ]


def _closing_ready(rows, closing_type):
    if closing_type == "comic":
        return any(
            row.get("section_code") == "closing"
            and (row.get("metadata") or {}).get("comic_number") is not None
            for row in rows
        )
    return any(
        row.get("section_code") == "closing"
        and (row.get("metadata") or {}).get("joke_id") is not None
        for row in rows
    )


def _write_all(run=True):
    names = (
        "skip_all_collectors", "skip_core", "skip_m13", "skip_m14",
        "skip_music", "skip_agora", "skip_world_explorer_space",
        "skip_what_if", "skip_monster_hunt", "skip_vs", "skip_captain_bridge",
    )
    for name in names:
        _output(name, not run)


def readiness_from_draft_links(
    link_rows, metadata_by_id=None, edition_date=None, content_by_id=None
):
    """Decide whether collectors can be skipped using this date's active roster."""
    metadata_by_id = metadata_by_id or {}
    content_by_id = content_by_id or {}
    manifest = edition_manifest(edition_date)
    counts = Counter(row.get("section_code") for row in link_rows)
    notes = Counter(row.get("editor_note") for row in link_rows)
    missing_m13 = any(
        counts.get(section, 0) < 1
        for section in ("the_thinker", "battlefield", "fundamentals", "world_explorer")
        if section in manifest["counts"]
    )
    closing_types = [
        metadata_by_id.get(str(row.get("content_item_id")), {})
        for row in link_rows if row.get("section_code") == "closing"
    ]
    closing_ready = any(
        (item.get("comic_number") is not None if manifest["closing_type"] == "comic"
         else item.get("joke_id") is not None)
        for item in closing_types
    )
    # A linked Unsolved row is not enough: its actual title and source text must
    # pass the same quality gate used by edition_builder before we skip M1.4.
    unsolved_ready = (
        "unsolved" not in manifest["counts"]
        or any(
            row.get("section_code") == "unsolved"
            and is_usable_unsolved_candidate(
                content_by_id.get(str(row.get("content_item_id")), {})
            )
            for row in link_rows
        )
    )
    missing_m14 = (
        not unsolved_ready
        or counts.get("closing", 0) < 1
        or not closing_ready
    )
    return {
        "core": (
            counts.get("research_frontier", 0) - notes.get("MAGYAR AGORA", 0)
            - notes.get("WORLD AGORA", 0) >= manifest["counts"]["research_frontier"]
            and counts.get("art_of_the_day", 0) >= 1
        ),
        "m13": not missing_m13,
        "m14": not missing_m14,
        "music": counts.get("music_of_the_day", 0) >= 1,
        "agora": notes.get("MAGYAR AGORA", 0) == 1 and notes.get("WORLD AGORA", 0) == 1,
        "world_explorer_space": (
            manifest["world_explorer_type"] == "destination"
            or any(
                row.get("section_code") == "world_explorer"
                and metadata_by_id.get(str(row.get("content_item_id")), {}).get("world_explorer_type")
                == manifest["world_explorer_type"]
                for row in link_rows
            )
        ),
        "what_if": counts.get("what_if", 0) >= 1,
        "monster_hunt": counts.get("monster_hunt", 0) >= 1,
        "vs": counts.get("vs", 0) >= 1,
        "captain_bridge": counts.get("captain_bridge", 0) >= 1,
    }


def draft_is_complete(link_rows, edition_date=None):
    """Only skip collection when every item in the date-specific roster is linked."""
    expected = expected_counts(edition_date)
    counts = Counter(row.get("section_code") for row in link_rows)
    notes = Counter(row.get("editor_note") for row in link_rows)
    positions = sorted(row.get("position") for row in link_rows)
    total = expected_item_count(edition_date)
    return (
        len(link_rows) == total
        and all(counts.get(section, 0) == amount for section, amount in expected.items())
        and notes.get("MAGYAR AGORA", 0) == 1
        and notes.get("WORLD AGORA", 0) == 1
        and positions == list(range(1, total + 1))
    )


def readiness_from_rows(rows, edition_date):
    """Return readiness for only the sections active in this edition."""
    manifest = edition_manifest(edition_date)
    active = manifest["counts"]
    regular_research = _count(rows, "research_frontier", lambda row, meta: (
        meta.get("content_type") not in {"agora_hungary", "agora_world"}
    ))
    core_ready = regular_research >= active["research_frontier"] and _count(rows, "art_of_the_day") >= 1

    m13_sections = [section for section in ("the_thinker", "battlefield", "fundamentals") if section in active]
    m13_ready = all(_count(rows, section) >= 1 for section in m13_sections)
    world_type = manifest["world_explorer_type"]
    if world_type == "destination":
        m13_ready = m13_ready and _count(rows, "world_explorer", lambda row, meta: (
            meta.get("world_explorer_type") not in {"life", "exoplanet"} and bool(row.get("image_url"))
        )) >= 1
    else:
        m13_ready = m13_ready and _count(rows, "world_explorer", lambda row, meta: (
            meta.get("edition_date") == edition_date and meta.get("world_explorer_type") == world_type
        )) >= 1

    # Match the edition builder's semantic Unsolved gate. Old generic or
    # unverified candidate rows must never suppress a needed M1.4 retry.
    unsolved_ready = (
        "unsolved" not in active
        or _count(rows, "unsolved", lambda row, _meta: is_usable_unsolved_candidate(row)) >= 1
    )
    closing_ready = _closing_ready(rows, manifest["closing_type"])
    music_ready = any(
        row.get("section_code") == "music_of_the_day"
        and (row.get("metadata") or {}).get("edition_date") == edition_date
        and (row.get("metadata") or {}).get("track_name")
        and (row.get("metadata") or {}).get("artist_name")
        and row.get("source_url")
        for row in rows
    )
    agora_hu = _daily(rows, "research_frontier", "agora_hungary", edition_date)
    agora_world = _daily(rows, "research_frontier", "agora_world", edition_date)
    return {
        "core": core_ready,
        "m13": m13_ready,
        "m14": unsolved_ready and closing_ready,
        "music": music_ready,
        "agora": bool(agora_hu and agora_world),
        "world_explorer_space": world_type == "destination" or _count(rows, "world_explorer", lambda row, meta: (
            meta.get("edition_date") == edition_date and meta.get("world_explorer_type") == world_type
        )) >= 1,
        "what_if": "what_if" not in active or any(row.get("section_code") == "what_if" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
        "monster_hunt": "monster_hunt" not in active or any(row.get("section_code") == "monster_hunt" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
        "vs": any(row.get("section_code") == "vs" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
        "captain_bridge": "captain_bridge" not in active or any(row.get("section_code") == "captain_bridge" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
    client = create_resilient_client(
        os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY")
    )

    try:
        draft_response = (
            client.table("shard_editions")
            .select("id,status")
            .eq("edition_date", edition_date)
            .eq("status", "draft")
            .limit(1)
            .execute()
        )
        draft = (draft_response.data or [None])[0]
        if draft:
            links = (
                client.table("shard_edition_items")
                .select("id,content_item_id,section_code,editor_note,position")
                .eq("edition_id", draft["id"])
                .order("position")
                .execute()
            )
            link_rows = links.data or []
            if link_rows and draft_is_complete(link_rows, edition_date):
                LOGGER.info("A mai draft már a dátum-manifest teljes tartalmát tartalmazza; a gyűjtők kimaradnak.")
                _write_all(run=False)
                return
            if link_rows:
                content_ids = [row.get("content_item_id") for row in link_rows if row.get("content_item_id")]
                content_rows = []
                if content_ids:
                    content_response = client.table("shard_content_items").select("id,title,summary,body,metadata").in_("id", content_ids).execute()
                    content_rows = content_response.data or []
                metadata_by_id = {str(row.get("id")): row.get("metadata") or {} for row in content_rows}
                content_by_id = {str(row.get("id")): row for row in content_rows}
                readiness = readiness_from_draft_links(
                    link_rows, metadata_by_id, edition_date, content_by_id=content_by_id
                )
                LOGGER.warning("Hiányos mai draft: %s/%s. Dátumfüggő gyűjtőállapot: %s", len(link_rows), expected_item_count(edition_date), readiness)
                _output("skip_all_collectors", False)
                for key, ready in readiness.items():
                    _output("skip_" + key, ready)
                return

        rows = _records(client)
        history = load_recently_published(client)
        rows, duplicates = filter_recent_duplicates(rows, history)
        if duplicates:
            LOGGER.info("A checkpoint %s már publikált vagy ismétlődő jelöltet kiszűrt.", len(duplicates))
        readiness = readiness_from_rows(rows, edition_date)
        LOGGER.info("Mai tartalom-ellenőrzés (%s): %s", edition_date, readiness)
        _output("skip_all_collectors", False)
        for key, ready in readiness.items():
            _output("skip_" + key, ready)

    except Exception:
        LOGGER.exception("A napi mentett tartalmak állapotát nem sikerült ellenőrizni; minden hiányzó gyűjtést engedélyezek.")
        _write_all(run=True)


if __name__ == "__main__":
    main()
