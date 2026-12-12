import unittest
from pathlib import Path

from edition_schedule import expected_item_count
from publish_partial_edition import validate_ready_positions, validate_mandatory_agora


class PartialPublicationManifestTests(unittest.TestCase):
    def test_manifest_is_authoritative_for_daily_item_count(self):
        self.assertEqual(expected_item_count("2026-12-08"), 17)
        self.assertEqual(expected_item_count("2026-12-09"), 17)

    def test_accepts_unique_positions_within_manifest(self):
        ready = [{"position": 1}, {"position": 7}, {"position": 17}]
        self.assertEqual(validate_ready_positions(ready, 17), [1, 7, 17])

    def test_rejects_position_outside_manifest(self):
        with self.assertRaisesRegex(RuntimeError, "napi manifesten"):
            validate_ready_positions([{"position": 18}], 17)

    def test_rejects_duplicate_positions(self):
        with self.assertRaisesRegex(RuntimeError, "ismétlődő kiadási pozíció"):
            validate_ready_positions([{"position": 4}, {"position": 4}], 17)

    def test_manual_partial_publication_requires_both_agora_blocks(self):
        ready = [
            {"editor_note": "MAGYAR AGORA"},
            {"editor_note": "WORLD AGORA"},
            {"editor_note": "Automatikusan kiválasztva."},
        ]
        self.assertIsNone(validate_mandatory_agora(ready))

    def test_manual_partial_publication_blocks_if_either_agora_block_is_missing(self):
        ready = [{"editor_note": "MAGYAR AGORA"}]
        with self.assertRaisesRegex(RuntimeError, "kötelező AGORA-kapu"):
            validate_mandatory_agora(ready)

    def test_manual_partial_publication_blocks_duplicate_agora_blocks(self):
        ready = [
            {"editor_note": "MAGYAR AGORA"},
            {"editor_note": "MAGYAR AGORA"},
            {"editor_note": "WORLD AGORA"},
        ]
        with self.assertRaisesRegex(RuntimeError, "kötelező AGORA-kapu"):
            validate_mandatory_agora(ready)

    def test_daily_edition_contract_is_archived_not_current(self):
        root = Path(__file__).resolve().parents[1]
        current_spec = (root / "WORLD_SHARDS_CURRENT_SPEC.md").read_text(encoding="utf-8")
        archive = (root / "WORLD_SHARDS_DAILY_EDITION_ARCHIVE.md").read_text(encoding="utf-8")

        self.assertIn("fully manual", current_spec.lower())
        self.assertNotIn("metadata.edition_manifest", current_spec)
        self.assertIn("metadata.edition_manifest", archive)
        self.assertIn("planned_item_count", archive)

    def test_legacy_edge_functions_consume_manifest_snapshot_not_hardcoded_daily_counts(self):
        root = Path(__file__).resolve().parents[1]
        partial = (root / "supabase/functions/manual-partial-publish/index.ts").read_text(encoding="utf-8")
        recovery = (root / "supabase/functions/manual-section-recovery/index.ts").read_text(encoding="utf-8")
        builder = (root / "edition_builder.py").read_text(encoding="utf-8")
        frontend = (root / "frontend/app.js").read_text(encoding="utf-8")

        self.assertIn("items.length", frontend)
        self.assertNotRegex(frontend, r"planned_item_count\\s*\\|\\|\\s*\\d+")
        self.assertIn('Number(edition?.metadata?.planned_item_count || 0)', partial)
        self.assertNotRegex(partial, r"\\b19\\b")
        self.assertIn("edition.metadata?.edition_manifest", recovery)
        self.assertNotIn("expectedCountsForDate", recovery)
        self.assertNotRegex(recovery, r"\\b19\\b")
        self.assertIn('"edition_manifest": manifest', builder)
        self.assertNotIn("EXPECTED_ITEMS = 17", builder)
        processor = (root / "edition_processor.py").read_text(encoding="utf-8")
        self.assertIn("EXPECTED_ITEMS = expected_item_count()", processor)
        self.assertNotIn("SECTION_LIMITS = {", builder)

    def test_manual_dispatch_edge_function_is_versioned_in_repository_config(self):
        root = Path(__file__).resolve().parents[1]
        dispatch = root / "supabase/functions/manual-edition-dispatch/index.ts"
        partial = root / "supabase/functions/manual-partial-publish/index.ts"
        config = (root / "supabase/config.toml").read_text(encoding="utf-8")

        self.assertTrue(dispatch.is_file())
        self.assertIn("[functions.manual-edition-dispatch]", config)
        self.assertIn("[functions.manual-section-recovery]", config)
        self.assertIn("[functions.manual-partial-publish]", config)
        self.assertIn("verify_jwt = false", config)
        self.assertIn("shard_manual_dispatches", dispatch.read_text(encoding="utf-8"))
        self.assertIn("missingAgora.length === 0", partial.read_text(encoding="utf-8"))
        self.assertIn("missingAgora", partial.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
