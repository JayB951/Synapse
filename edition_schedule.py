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
    "editorial_oracle": 1,
}
AGORA_COUNTS = {"agora_hungary": 1, "agora_world": 1}
EVEN_COUNTS = {
    "the_thinker": 1,
    "unsolved": 1,
}
ODD_COUNTS = {
    "fundamentals": 1,
    "battlefield": 1,
}
# This rotation is independent of even/odd roster groups; exactly one runs each day.
THREE_DAY_ROTATION = ("captain_bridge", "monster_hunt", "team_up")

WORLD_EXPLORER_ROTATION = ("destination", "life", "exoplanet")
LANGUAGE_ROTATION = ("egyptian", "klingon", "elf")
LANGUAGE_LABELS = {
    "egyptian": "Óegyiptomi / hieroglifák",
    "klingon": "Klingon",
    "elf": "Elf (Tolkien)",
}
# Canonical logical roster: AGORA has two content blocks, Research Frontier has
# three articles, and the three Fantasy Challenge formats share one logical slot.
LOGICAL_SECTION_CODES = (
    "agora", "research_frontier", "art_of_the_day", "what_if", "vs",
    "world_explorer", "music_of_the_day", "language_of_the_day",
    "cisa_daily_challenge", "closing", "editorial_oracle",
    "fantasy_challenge", "battlefield", "fundamentals", "the_thinker",
    "unsolved",
)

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
    counts.update(EVEN_COUNTS if parity == "even" else ODD_COUNTS)
    rotation_index = day.toordinal() % len(THREE_DAY_ROTATION)
    three_day_section = THREE_DAY_ROTATION[rotation_index]
    counts[three_day_section] = 1
    counts["closing"] = 1
    total = sum(counts.values()) + sum(AGORA_COUNTS.values())
    return {
        "edition_date": day.isoformat(),
        "parity": parity,
        "counts": counts,
        "agora_counts": dict(AGORA_COUNTS),
        "planned_item_count": total,
        "logical_section_count": len(LOGICAL_SECTION_CODES),
        "active_logical_section_count": len(dict.fromkeys(logical_section_code(code) for code in tuple(counts) + tuple(AGORA_COUNTS))),
        "world_explorer_type": WORLD_EXPLORER_ROTATION[day.toordinal() % 3],
        "language": LANGUAGE_ROTATION[day.toordinal() % 3],
        "language_label": LANGUAGE_LABELS[LANGUAGE_ROTATION[day.toordinal() % 3]],
        "closing_type": "comic" if parity == "even" else "joke",
        "three_day_section": three_day_section,
        "three_day_rotation_index": rotation_index,
        "three_day_cycle_number": day.toordinal() // len(THREE_DAY_ROTATION),
    }


def active_section_codes(edition_date=None):
    manifest = edition_manifest(edition_date)
    return tuple(manifest["counts"])


def logical_section_code(section_code):
    if section_code in AGORA_COUNTS:
        return "agora"
    if section_code in THREE_DAY_ROTATION:
        return "fantasy_challenge"
    return section_code


def active_logical_section_codes(edition_date=None):
    manifest = edition_manifest(edition_date)
    physical_codes = tuple(manifest["counts"]) + tuple(AGORA_COUNTS)
    return tuple(dict.fromkeys(logical_section_code(code) for code in physical_codes))


def expected_counts(edition_date=None):
    manifest = edition_manifest(edition_date)
    result = dict(manifest["counts"])
    result["research_frontier"] += 2  # the two AGORA items share this DB code
    return result


def expected_item_count(edition_date=None):
    return edition_manifest(edition_date)["planned_item_count"]


def write_github_outputs(path):
    manifest = edition_manifest()
    values = {
        "edition_date": manifest["edition_date"],
        "edition_parity": manifest["parity"],
        "edition_planned_items": str(manifest["planned_item_count"]),
        "world_explorer_type": manifest["world_explorer_type"],
        "language_of_day": manifest["language"],
        "closing_type": manifest["closing_type"],
        "three_day_section": manifest["three_day_section"],
    }
    with open(path, "a", encoding="utf-8") as output:
        for key, value in values.items():
            output.write("%s=%s\n" % (key, value))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--github-output")
    parser.add_argument("--date")
    args = parser.parse_args()
    manifest = edition_manifest(args.date)
    if args.github_output:
        values = {
            "edition_date": manifest["edition_date"],
            "edition_parity": manifest["parity"],
            "edition_planned_items": str(manifest["planned_item_count"]),
            "world_explorer_type": manifest["world_explorer_type"],
            "language_of_day": manifest["language"],
            "closing_type": manifest["closing_type"],
            "three_day_section": manifest["three_day_section"],
        }
        with open(args.github_output, "a", encoding="utf-8") as output:
            for key, value in values.items():
                output.write("%s=%s\n" % (key, value))
    print(manifest)
