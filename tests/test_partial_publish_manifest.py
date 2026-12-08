import unittest

from edition_schedule import expected_item_count
from publish_partial_edition import validate_ready_positions


class PartialPublicationManifestTests(unittest.TestCase):
    def test_manifest_is_authoritative_for_daily_item_count(self):
        self.assertEqual(expected_item_count("2026-12-08"), 19)
        self.assertEqual(expected_item_count("2026-12-09"), 19)

    def test_accepts_unique_positions_within_manifest(self):
        ready = [{"position": 1}, {"position": 7}, {"position": 19}]
        self.assertEqual(validate_ready_positions(ready, 19), [1, 7, 19])

    def test_rejects_position_outside_manifest(self):
        with self.assertRaisesRegex(RuntimeError, "napi manifesten"):
            validate_ready_positions([{"position": 20}], 19)

    def test_rejects_duplicate_positions(self):
        with self.assertRaisesRegex(RuntimeError, "ismétlődő kiadási pozíció"):
            validate_ready_positions([{"position": 4}, {"position": 4}], 19)


if __name__ == "__main__":
    unittest.main()
