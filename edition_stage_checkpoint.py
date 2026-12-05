"""Resume WORLD SHARDS collection from durable, already-saved daily content.

The checkpoint is derived from shard_content_items and the current draft. It does
not create a second source of truth: each collector writes its result immediately,
and later scheduled attempts skip stages whose usable output is already present.
If the checkpoint cannot read storage, it fails open and allows collection.
"""
import logging
import os
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from content_deduplication import filter_recent_duplicates, load_recently_published
from resilient_storage import create_resilient_client

LOGGER = logging.getLogger("world-shards-stage-checkpoint")
TZ = ZoneInfo("Europe/Budapest")


def _output(name, value):
    rendered = str(value).lower()
    path = os.getenv("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={rendered}\n")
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


def _write_all(run=True):
    names = (
        "skip_all_collectors", "skip_core", "skip_m13", "skip_m14",
        "skip_music", "skip_agora", "skip_world_explorer_space",
        "skip_what_if", "skip_monster_hunt", "skip_vs", "skip_captain_bridge",
    )
    for name in names:
        _output(name, not run)


def draft_is_complete(link_rows):
    """Only skip collectors when the draft already has the exact 20-item composition."""
    expected = {
        "research_frontier": 5,
        "art_of_the_day": 1,
        "the_thinker": 1,
        "fundamentals": 1,
        "battlefield": 1,
        "what_if": 1,
        "world_explorer": 3,
        "unsolved": 1,
        "music_of_the_day": 1,
        "monster_hunt": 1,
        "vs": 1,
        "captain_bridge": 1,
        "closing": 2,
    }
    counts = Counter(row.get("section_code") for row in link_rows)
    notes = Counter(row.get("editor_note") for row in link_rows)
    positions = sorted(row.get("position") for row in link_rows)
    return (
        len(link_rows) == 20
        and all(counts.get(section, 0) == amount for section, amount in expected.items())
        and notes.get("MAGYAR AGORA", 0) == 1
        and notes.get("WORLD AGORA", 0) == 1
        and positions == list(range(1, 21))
    )


def readiness_from_rows(rows, edition_date):
    """Return stage-level readiness using only persisted candidate content."""
    core_ready = (
        _count(rows, "research_frontier", lambda row, meta: (
            meta.get("content_type") not in {"agora_hungary", "agora_world"}
        )) >= 3
        and _count(rows, "art_of_the_day") >= 1
    )
    m13_ready = all(
        _count(rows, section, lambda row, meta: (
            (section != "world_explorer" or meta.get("world_explorer_type") not in {"life", "exoplanet"})
            and (section not in {"world_explorer", "battlefield"} or bool(row.get("image_url")))
        )) >= 5
        for section in ("the_thinker", "battlefield", "fundamentals", "world_explorer")
    )
    unsolved_ready = _count(rows, "unsolved") >= 1
    closing = [row for row in rows if row.get("section_code") == "closing"]
    comic_ready = any((row.get("metadata") or {}).get("comic_number") is not None for row in closing)
    jokes_ready = sum(1 for row in closing if (row.get("metadata") or {}).get("joke_id") is not None)
    closing_ready = (comic_ready and jokes_ready >= 1) or (not comic_ready and jokes_ready >= 2)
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
    life_ready = any(
        row.get("section_code") == "world_explorer"
        and (row.get("metadata") or {}).get("edition_date") == edition_date
        and (row.get("metadata") or {}).get("world_explorer_type") == "life"
        for row in rows
    )
    planet_ready = any(
        row.get("section_code") == "world_explorer"
        and (row.get("metadata") or {}).get("edition_date") == edition_date
        and (row.get("metadata") or {}).get("world_explorer_type") == "exoplanet"
        for row in rows
    )
    return {
        "core": core_ready,
        "m13": m13_ready,
        "m14": unsolved_ready and closing_ready,
        "music": music_ready,
        "agora": bool(agora_hu and agora_world),
        "world_explorer_space": life_ready and planet_ready,
        "what_if": any(row.get("section_code") == "what_if" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
        "monster_hunt": any(row.get("section_code") == "monster_hunt" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
        "vs": any(row.get("section_code") == "vs" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
        "captain_bridge": any(row.get("section_code") == "captain_bridge" and (row.get("metadata") or {}).get("edition_date") == edition_date for row in rows),
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
    client = create_resilient_client(
        os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY")
    )

    # A non-empty draft already owns selected content. edition_builder has
    # idempotent repair paths for its missing sections, so do not regenerate
    # any source material before that repair is attempted.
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
            if link_rows and draft_is_complete(link_rows):
                LOGGER.info(
                    "A mai draft már mind a 20 tételt tartalmazza; a gyűjtők nem generálnak duplikátumot."
                )
                _write_all(run=False)
                return
            if link_rows:
                # A meglévő draft az igazság forrása. Ne a teljes, régi
                # candidate-pool méretéből következtessünk arra, hogy a mai
                # rovatok elkészültek-e: ez korábban kihagyta a hiányzó
                # Battlefield/Fundamentals/Unsolved gyűjtéseket.
                counts = Counter(row.get("section_code") for row in link_rows)
                notes = Counter(row.get("editor_note") for row in link_rows)
                research_regular = (
                    counts.get("research_frontier", 0)
                    - notes.get("MAGYAR AGORA", 0)
                    - notes.get("WORLD AGORA", 0)
                )
                content_ids = [
                    row.get("content_item_id") for row in link_rows
                    if row.get("content_item_id")
                ]
                content_rows = []
                if content_ids:
                    content_response = (
                        client.table("shard_content_items")
                        .select("id,metadata")
                        .in_("id", content_ids)
                        .execute()
                    )
                    content_rows = content_response.data or []
                metadata_by_id = {
                    str(row.get("id")): row.get("metadata") or {}
                    for row in content_rows
                }
                world_types = {
                    metadata_by_id.get(str(row.get("content_item_id")), {}).get("world_explorer_type")
                    for row in link_rows
                    if row.get("section_code") == "world_explorer"
                }

                missing_m13 = any(
                    counts.get(section, 0) < 1
                    for section in ("the_thinker", "battlefield", "fundamentals", "world_explorer")
                )
                missing_m14 = (
                    counts.get("unsolved", 0) < 1
                    or counts.get("closing", 0) < 2
                )
                readiness = {
                    "core": research_regular >= 3 and counts.get("art_of_the_day", 0) >= 1,
                    "m13": not missing_m13,
                    "m14": not missing_m14,
                    "music": counts.get("music_of_the_day", 0) >= 1,
                    "agora": (
                        notes.get("MAGYAR AGORA", 0) == 1
                        and notes.get("WORLD AGORA", 0) == 1
                    ),
                    "world_explorer_space": {"life", "exoplanet"}.issubset(world_types),
                    "what_if": counts.get("what_if", 0) >= 1,
                    "monster_hunt": counts.get("monster_hunt", 0) >= 1,
                    "vs": counts.get("vs", 0) >= 1,
                    "captain_bridge": counts.get("captain_bridge", 0) >= 1,
                }
                LOGGER.warning(
                    "Hiányos mai draft: %s/20. A gyűjtőket kizárólag a draftban hiányzó rovatok alapján engedélyezem. "
                    "M1.3 szükséges=%s; M1.4 szükséges=%s; állapot=%s",
                    len(link_rows), missing_m13, missing_m14, readiness,
                )
                _output("skip_all_collectors", False)
                for key, ready in readiness.items():
                    _output("skip_" + key, ready)
                return

        rows = _records(client)
        history = load_recently_published(client)
        rows, duplicates = filter_recent_duplicates(rows, history)
        if duplicates:
            LOGGER.info(
                "A checkpoint %s már publikált vagy ismétlődő jelöltet kiszűrt.",
                len(duplicates),
            )
        readiness = readiness_from_rows(rows, edition_date)
        LOGGER.info("Mai tartalom-ellenőrzés (%s): %s", edition_date, readiness)
        _output("skip_all_collectors", False)
        for key, ready in readiness.items():
            _output("skip_" + key, ready)

    except Exception:
        LOGGER.exception(
            "A napi mentett tartalmak állapotát nem sikerült ellenőrizni; "
            "biztonságosan minden hiányzó gyűjtést engedélyezek."
        )
        _write_all(run=True)


if __name__ == "__main__":
    main()
