import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import publish_edition
import edition_builder


class PublishEditionSafetyTests(unittest.TestCase):
    def test_expected_edition_uses_seventeen_date_specific_items(self):
        counts = publish_edition.expected_counts_for_date("2026-12-08")
        self.assertEqual(sum(counts.values()), 17)
        self.assertEqual(counts["research_frontier"], 5)
        self.assertEqual(counts["editorial_oracle"], 1)
        self.assertEqual(counts["world_explorer"], 1)
        self.assertEqual(counts["what_if"], 1)
        self.assertEqual(counts["vs"], 1)
        self.assertEqual(counts["team_up"], 1)
        self.assertNotIn("captain_bridge", counts)
        self.assertIn("language_of_the_day", counts)
        self.assertIn("cisa_daily_challenge", counts)
        self.assertNotIn("agora", counts)

    def _full_edition_items(self, edition_date="2026-12-08"):
        items = []
        counts = publish_edition.expected_counts_for_date(edition_date)
        for section, count in counts.items():
            for index in range(count):
                note = "Automatikusan kiválasztva."
                if section == "research_frontier" and index == 0:
                    note = "MAGYAR AGORA"
                elif section == "research_frontier" and index == 1:
                    note = "WORLD AGORA"
                metadata = {}
                if section == "research_frontier" and index == 0:
                    metadata["content_type"] = "agora_hungary"
                elif section == "research_frontier" and index == 1:
                    metadata["content_type"] = "agora_world"
                items.append({"section_code": section, "editor_note": note, "metadata": metadata})
        return items

    def test_full_publication_gate_accepts_exact_seventeen_items_and_both_agora_blocks(self):
        items = self._full_edition_items()
        self.assertEqual(len(items), 17)
        publish_edition.validate_full_edition(items, "2026-12-08")

    def test_publication_gate_allows_one_failed_section(self):
        items = [
            item for item in self._full_edition_items("2026-12-09")
            if item["section_code"] != "battlefield"
        ]
        self.assertIn("battlefield", publish_edition.missing_logical_sections(items, "2026-12-09"))
        publish_edition.validate_full_edition(items, "2026-12-09")

    def test_publication_gate_allows_exactly_three_failed_sections(self):
        failed = {"unsolved", "art_of_the_day", "music_of_the_day"}
        items = [
            item for item in self._full_edition_items()
            if item["section_code"] not in failed
        ]
        self.assertEqual(len(publish_edition.missing_logical_sections(items, "2026-12-08")), 3)
        publish_edition.validate_full_edition(items, "2026-12-08")

    def test_multiple_missing_items_in_one_section_count_as_one_failure(self):
        items = [
            item for item in self._full_edition_items()
            if item["section_code"] != "world_explorer"
        ]
        missing = publish_edition.missing_logical_sections(items, "2026-12-08")
        self.assertEqual(missing, {"world_explorer": 1})
        publish_edition.validate_full_edition(items, "2026-12-08")

    def test_publication_gate_blocks_four_failed_sections(self):
        failed = {"unsolved", "art_of_the_day", "music_of_the_day", "the_thinker"}
        items = [
            item for item in self._full_edition_items()
            if item["section_code"] not in failed
        ]
        with self.assertRaisesRegex(RuntimeError, "4 hibás rovat"):
            publish_edition.validate_full_edition(items, "2026-12-08")

    def test_publication_gate_blocks_when_world_agora_is_missing_even_within_partial_allowance(self):
        items = [
            {**item, "editor_note": "Automatikusan kiválasztva."}
            if item["editor_note"] == "WORLD AGORA" else item
            for item in self._full_edition_items()
        ]
        missing = publish_edition.missing_logical_sections(items, "2026-12-08")
        self.assertEqual(missing, {"agora": 1})
        with self.assertRaisesRegex(RuntimeError, "kötelező AGORA-tartalom hiányzik"):
            publish_edition.validate_full_edition(items, "2026-12-08")

    def test_publication_gate_blocks_when_both_agora_blocks_are_missing(self):
        items = [
            item for item in self._full_edition_items()
            if item["editor_note"] not in {"MAGYAR AGORA", "WORLD AGORA"}
        ]
        missing = publish_edition.missing_logical_sections(items, "2026-12-08")
        self.assertEqual(missing, {"agora": 1})
        with self.assertRaisesRegex(RuntimeError, "kötelező AGORA-tartalom hiányzik"):
            publish_edition.validate_full_edition(items, "2026-12-08")

    def test_three_non_agora_failures_remain_publishable_when_both_agora_blocks_exist(self):
        failed = {"unsolved", "art_of_the_day", "music_of_the_day"}
        items = [
            item for item in self._full_edition_items()
            if item["section_code"] not in failed
        ]
        publish_edition.validate_full_edition(items, "2026-12-08")

    def test_builder_accepts_manifest_defined_seventeen_item_composition(self):
        items = []
        for section, count in edition_builder.expected_edition_section_counts("2026-12-08").items():
            for index in range(count):
                metadata = {}
                note = "Automatikusan kiválasztva."
                if section == "research_frontier" and index == 0:
                    metadata["content_type"] = "agora_hungary"
                    note = "MAGYAR AGORA"
                elif section == "research_frontier" and index == 1:
                    metadata["content_type"] = "agora_world"
                    note = "WORLD AGORA"
                items.append({"section_code": section, "editor_note": note, "metadata": metadata})
        edition_builder.validate_edition_selection(items, "2026-12-08")

    def test_builder_rejects_more_than_three_missing_sections(self):
        items = [
            item for item in self._full_edition_items("2026-12-09")
            if item["section_code"] not in {"fundamentals", "battlefield", "captain_bridge", "closing"}
        ]
        with self.assertRaisesRegex(RuntimeError, "legfeljebb 3"):
            edition_builder.validate_edition_selection(items, "2026-12-09")

    def test_target_date_uses_budapest_timezone(self):
        value = publish_edition.get_target_edition_date()
        self.assertRegex(value, r"^\d{4}-\d{2}-\d{2}$")

    def test_validated_edition_is_archived_before_status_update(self):
        supabase = MagicMock()
        (
            supabase.table.return_value
            .select.return_value
            .in_.return_value
            .execute.return_value.data
        ) = [{
            "id": "content-1",
            "source_name": "Example source",
            "source_url": "https://example.org/article",
            "image_url": None,
            "metadata": {"edition_date": "2026-11-28"},
        }]
        edition = {
            "id": "edition-1",
            "edition_date": "2026-11-28",
            "title": "WORLD SHARDS",
            "status": "draft",
        }
        items = [{
            "id": "item-1",
            "content_item_id": "content-1",
            "section_code": "research_frontier",
            "position": 1,
            "processing_status": "completed",
            "display_title": "Title",
            "display_summary": "Summary",
            "display_body": "Body",
        }]

        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"WORLD_SHARDS_ARCHIVE_DIR": directory}
        ):
            archive_path = publish_edition.save_local_archive(edition, items, supabase)
            with open(archive_path, encoding="utf-8") as archive_file:
                archive = json.load(archive_file)

        self.assertEqual(archive["schema_version"], 1)
        self.assertEqual(archive["archive_type"], "world_shards_edition")
        self.assertEqual(archive["edition"]["status"], "draft")
        self.assertEqual(len(archive["items"]), 1)
        self.assertEqual(
            archive["source_by_id"]["content-1"]["source_name"],
            "Example source",
        )

    def test_incomplete_items_are_hidden_from_publication_but_retained_for_recovery(self):
        supabase = MagicMock()
        (
            supabase.table.return_value
            .delete.return_value
            .in_.return_value
            .execute.return_value.data
        ) = []
        (
            supabase.table.return_value
            .select.return_value
            .in_.return_value
            .execute.return_value.data
        ) = []
        items = [
            {"id": "item-1", "content_item_id": "content-1", "section_code": "art_of_the_day",
             "position": 1, "processing_status": "completed", "display_title": "A",
             "display_summary": "A", "display_body": "A"},
            {"id": "item-2", "content_item_id": "content-2", "section_code": "unsolved",
             "position": 2, "processing_status": "failed", "display_title": None,
             "display_summary": None, "display_body": None},
            {"id": "item-3", "content_item_id": "content-3", "section_code": "music_of_the_day",
             "position": 3, "processing_status": "completed", "display_title": "C",
             "display_summary": "C", "display_body": "C"},
        ]

        remaining = publish_edition.discard_incomplete_edition_items(
            supabase, "edition-1", items
        )

        self.assertEqual([item["id"] for item in remaining], ["item-1", "item-3"])
        self.assertEqual([item["position"] for item in remaining], [1, 3])
        supabase.table.assert_not_called()

    def test_linked_source_records_are_marked_published_and_verified(self):
        supabase = MagicMock()
        content_ids = [f"content-{index}" for index in range(publish_edition.EXPECTED_TOTAL)]
        items = [{"content_item_id": content_id} for content_id in content_ids]
        (
            supabase.table.return_value
            .select.return_value
            .in_.return_value
            .execute.return_value.data
        ) = [{"id": content_id, "status": "published"} for content_id in content_ids]

        publish_edition.mark_linked_content_published(supabase, items)

        supabase.table.return_value.update.assert_called_once_with({"status": "published"})
        supabase.table.return_value.update.return_value.in_.assert_called_once_with("id", content_ids)

    def test_linked_source_status_sync_rejects_missing_content_ids(self):
        with self.assertRaisesRegex(RuntimeError, "17"):
            publish_edition.mark_linked_content_published(
                MagicMock(), [{"content_item_id": "only-one"}]
            )

    def test_no_draft_for_today_fails_closed_without_publishing(self):
        supabase = MagicMock()
        (
            supabase.table.return_value
            .select.return_value
            .eq.return_value
            .eq.return_value
            .order.return_value
            .limit.return_value
            .execute.return_value.data
        ) = []

        with patch.object(publish_edition, "get_client", return_value=supabase):
            with self.assertRaisesRegex(RuntimeError, "Nincs publikálásra váró draft"):
                publish_edition.main()

        supabase.table.return_value.update.assert_not_called()



class EditionBuilderCandidateFallbackTests(unittest.TestCase):
    def test_agora_candidate_query_fetches_a_reserve_before_deduplication(self):
        supabase = MagicMock()
        query = MagicMock()
        supabase.table.return_value.select.return_value.eq.return_value.eq.return_value = query
        query.contains.return_value = query
        query.order.return_value = query
        query.limit.return_value = query
        query.execute.return_value.data = []

        edition_builder.get_candidates(
            supabase,
            "research_frontier",
            limit=1,
            edition_date="2026-12-05",
            content_type="agora_hungary",
        )

        query.limit.assert_called_once_with(100)

    def test_monster_hunt_candidate_query_fetches_a_reserve(self):
        supabase = MagicMock()
        query = MagicMock()
        supabase.table.return_value.select.return_value.eq.return_value.eq.return_value = query
        query.contains.return_value = query
        query.order.return_value = query
        query.limit.return_value = query
        query.execute.return_value.data = []

        edition_builder.get_candidates(
            supabase,
            "monster_hunt",
            limit=1,
            edition_date="2026-12-05",
            content_type="monster_hunt",
        )

        query.limit.assert_called_once_with(100)

    def test_music_candidate_query_remains_limited_to_its_daily_shortlist(self):
        supabase = MagicMock()
        query = MagicMock()
        supabase.table.return_value.select.return_value.eq.return_value.eq.return_value = query
        query.contains.return_value = query
        query.order.return_value = query
        query.limit.return_value = query
        query.execute.return_value.data = []

        edition_builder.get_candidates(
            supabase,
            "music_of_the_day",
            limit=1,
            edition_date="2026-12-05",
        )

        query.limit.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
