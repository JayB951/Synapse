"""Date-anchored WORLD SHARDS edition manifest.

The manifest is deterministic for an edition date: reruns never advance a rotation.
"""
from datetime import date
from zoneinfo import ZoneInfo
from datetime import datetime

TIMEZONE = ZoneInfo("Europe/Budapest")

ALWAYS_COUNTS = {
    "research_frontier": 3,
    "art_of_the_day": 1,
    "what_if": 1,
    "vs": 1,
    "music_of_the_day": 1,
    "world_explorer": 1,
    "language_of_the_day": 1,
    "cisa_daily_challenge": 1,
}
AGORA_COUNTS = {"agora_hungary": 1, "agora_world": 1}
EVEN_COUNTS = {
    "the_thinker": 1,
    "unsolved": 1,
    "captain_bridge": 1,
    "closing_comic": 1,
}
ODD_COUNTS = {
    "fundamentals": 1,
    "battlefield": 1,
    "monster_hunt": 1,
    "closing_joke": 1,
}

WORLD_EXPLORER_ROTATION = ("destination", "life", "exoplanet")
LANGUAGE_ROTATION = ("egyptian", "quenya", "klingon")
LANGUAGE_LABELS = {
    "egyptian": "Óegyiptomi / hieroglifák",
    "quenya": "Quenya (Tolkien)",
    "klingon": "Klingon",
}
CISA_DOMAIN_WEIGHTS = {
    "1": 18, "2": 18, "3": 12, "4": 26, "5": 26,
}
CISA_DOMAIN_NAMES = {
    "1": "Information Systems Auditing Process",
    "2": "Governance and Management of IT",
    "3": "Information Systems Acquisition, Development and Implementation",
    "4": "Information Systems Operations and Business Resilience",
    "5": "Protection of Information Assets",
}


def normalize_edition_date(value=None):
    if value is None:
        return datetime.now(TIMEZONE).date()
    if isinstance(value, datetime):
        return value.astimezone(TIMEZONE).date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def edition_manifest(edition_date=None):
    day = normalize_edition_date(edition_date)
    parity = "even" if day.day % 2 == 0 else "odd"
    counts = dict(ALWAYS_COUNTS)
    counts.update(AGORA_COUNTS)
    counts.update(EVEN_COUNTS if parity == "even" else ODD_COUNTS)
    counts["closing"] = 1
    # closing_comic and closing_joke are logical manifest keys backed by the
    # legacy closing database code; only the selected subtype is active.
    counts.pop("closing_comic", None)
    counts.pop("closing_joke", None)
    total = sum(counts.values())
    return {
        "edition_date": day.isoformat(),
        "parity": parity,
        "counts": counts,
        "planned_item_count": total,
        "world_explorer_type": WORLD_EXPLORER_ROTATION[day.toordinal() % 3],
        "language": LANGUAGE_ROTATION[day.toordinal() % 3],
        "language_label": LANGUAGE_LABELS[LANGUAGE_ROTATION[day.toordinal() % 3]],
        "closing_type": "comic" if parity == "even" else "joke",
    }


def active_section_codes(edition_date=None):
    manifest = edition_manifest(edition_date)
    return tuple(manifest["counts"])


def expected_counts(edition_date=None):
    manifest = edition_manifest(edition_date)
    result = dict(manifest["counts"])
    result["research_frontier"] += 2  # the two AGORA items share this DB code
    return result


def expected_item_count(edition_date=None):
    return edition_manifest(edition_date)["planned_item_count"]
