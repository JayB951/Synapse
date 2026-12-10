"""Manifest logical-section accounting tests for the edition builder."""
import unittest

from edition_builder import validate_edition_selection, is_usable_unsolved_candidate
from edition_schedule import edition_manifest


EDITION_DATE = "2026-12-09"


def complete_items():
    manifest = edition_manifest(EDITION_DATE)
    items = []
    for section_code, count in manifest["counts"].items():
        for index in range(count):
            metadata = {"edition_date": EDITION_DATE}
            if section_code == "research_frontier":
                metadata["research_slot"] = index + 1
            items.append({"section_code": section_code, "metadata": metadata})
    for agora_code, count in manifest["agora_counts"].items():
        for _ in range(count):
            items.append({
                "section_code": "research_frontier",
                "metadata": {"edition_date": EDITION_DATE, "content_type": agora_code},
            })
    return items


class EditionBuilderManifestTests(unittest.TestCase):
    def test_unsolved_selection_accepts_inconclusive_named_case_evidence(self):
        item = {
            "title": "Mary Celeste",
            "summary": "The evidence remains inconclusive about why the crew left the vessel.",
            "body": (
                "The Mary Celeste was discovered abandoned in the Atlantic Ocean. "
                "The crew was missing, and the evidence remains inconclusive. "
                "Several explanations have been proposed, but no definitive answer exists."
            ),
            "metadata": {"search_query": "historical named case"},
        }
        self.assertTrue(is_usable_unsolved_candidate(item))

    def test_complete_manifest_with_three_research_and_two_agora_items_passes(self):
        manifest = validate_edition_selection(complete_items(), EDITION_DATE)
        self.assertEqual(manifest["planned_item_count"], 17)
        self.assertEqual(manifest["logical_section_count"], 16)
        self.assertEqual(manifest["active_logical_section_count"], 14)

    def test_missing_both_agora_blocks_counts_as_one_logical_section(self):
        items = [
            item for item in complete_items()
            if (item.get("metadata") or {}).get("content_type") not in {"agora_hungary", "agora_world"}
            and item.get("section_code") != "art_of_the_day"
            and item.get("section_code") != "what_if"
        ]
        # Three missing logical sections: AGORA, Art of the Day, and WHAT IF.
        validate_edition_selection(items, EDITION_DATE)

    def test_four_missing_logical_sections_cannot_be_hidden_by_shared_database_code(self):
        items = []
        removed_research = False
        for item in complete_items():
            section = item.get("section_code")
            metadata = item.get("metadata") or {}
            content_type = metadata.get("content_type")
            if section == "research_frontier" and content_type in {"agora_hungary", "agora_world"}:
                continue
            if section == "research_frontier" and not removed_research:
                removed_research = True
                continue
            if section in {"art_of_the_day", "what_if"}:
                continue
            items.append(item)

        # Missing Research Frontier, AGORA, Art of the Day, and WHAT IF = four.
        with self.assertRaisesRegex(RuntimeError, "4 hibás/hiányzó rovat"):
            validate_edition_selection(items, EDITION_DATE)


if __name__ == "__main__":
    unittest.main()
