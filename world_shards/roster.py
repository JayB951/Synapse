"""Canonical section catalogue shared by the Python worker and browser UI."""
import json
from pathlib import Path

CATALOGUE_PATH = Path(__file__).resolve().parents[1] / "frontend" / "sections.json"
with CATALOGUE_PATH.open("r", encoding="utf-8") as handle:
    SECTIONS = tuple(json.load(handle))

SECTION_BY_CODE = {section["code"]: section for section in SECTIONS}


def get_section(code):
    """Return one canonical section or raise ValueError for unknown codes."""
    try:
        return SECTION_BY_CODE[str(code)]
    except KeyError as exc:
        raise ValueError("Ismeretlen World Shards rovat: " + str(code)) from exc
