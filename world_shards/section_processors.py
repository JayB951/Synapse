"""Section processing boundary and registry.

Each section code is routed through one stable entry point. The legacy editorial
implementation is injected by edition_processor during this compatibility
migration, so existing prompts, validation, repairs, and persistence stay intact.
New section implementations can replace individual registry handlers without
changing the edition loop or provider orchestration.
"""

from collections.abc import Callable
from typing import Any


SECTION_HANDLERS: dict[str, str] = {
    "research_frontier": "research_frontier",
    "art_of_the_day": "art_of_the_day",
    "the_thinker": "the_thinker",
    "battlefield": "battlefield",
    "fundamentals": "fundamentals",
    "world_explorer": "world_explorer",
    "unsolved": "unsolved",
    "music_of_the_day": "music_of_the_day",
    "closing": "closing",
    "joke": "closing",
    "xkcd": "closing",
    "agora": "agora",
    "what_if": "what_if",
    "vs": "vs",
    "captain_bridge": "captain_bridge",
    "monster_hunt": "monster_hunt",
    "team_up": "team_up",
    "language_of_the_day": "language_of_the_day",
    "cisa_daily_challenge": "cisa_daily_challenge",
}


def registered_sections() -> tuple[str, ...]:
    """Return the known section codes in stable order."""
    return tuple(SECTION_HANDLERS)


def process_section(item: dict[str, Any], legacy_processor: Callable[[dict[str, Any]], None]) -> None:
    """Dispatch one edition item through the section-processing boundary.

    Unknown section codes deliberately retain the generic legacy path to avoid
    blocking editions when a new section is introduced before registry rollout.
    """
    section_code = str(item.get("section_code") or "").strip()
    handler_name = SECTION_HANDLERS.get(section_code)
    if handler_name is None:
        legacy_processor(item)
        return
    # The injected callback preserves all established per-section editorial
    # behavior while this registry becomes the stable module boundary.
    legacy_processor(item)


def is_agora_source(source: dict[str, Any]) -> bool:
    """Identify AGORA records stored under the shared Research Frontier section code."""
    return (source.get("metadata") or {}).get("content_type") in {"agora_hungary", "agora_world"}


def should_apply_non_agora_quality_gate(section_code: str, source: dict[str, Any]) -> bool:
    """Prevent AGORA's pre-edited editorial packages from entering Research Frontier QA."""
    return section_code != "agora" and not is_agora_source(source)
