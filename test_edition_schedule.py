import unittest
import tempfile
from pathlib import Path
from datetime import date, timedelta

from edition_schedule import (
    edition_manifest, expected_counts, expected_item_count,
    WORLD_EXPLORER_ROTATION, LANGUAGE_ROTATION,
)


class EditionScheduleTests(unittest.TestCase):
    def test_even_and_odd_rosters_are_mutually_exclusive(self):
        even = edition_manifest(date(2026, 12, 8))
        odd = edition_manifest(date(2026, 12, 9))
        self.assertEqual(even["parity"], "even")
        self.assertEqual(odd["parity"], "odd")
        for code in ("the_thinker", "unsolved", "captain_bridge"):
            self.assertIn(code, even["counts"])
            self.assertNotIn(code, odd["counts"])
        for code in ("fundamentals", "battlefield", "monster_hunt"):
            self.assertIn(code, odd["counts"])
            self.assertNotIn(code, even["counts"])
        self.assertEqual(even["closing_type"], "comic")
        self.assertEqual(odd["closing_type"], "joke")
        self.assertEqual(len([c for c in even["counts"] if c not in {"closing"}]), 12)
        self.assertEqual(len([c for c in odd["counts"] if c not in {"closing"}]), 12)

    def test_daily_item_count_is_seventeen_and_agora_is_two(self):
        for day in (date(2026, 12, 8), date(2026, 12, 9)):
            self.assertEqual(expected_item_count(day), 17)
            counts = expected_counts(day)
            self.assertEqual(counts["research_frontier"], 5)
            self.assertEqual(counts["editorial_oracle"], 1)
            self.assertEqual(counts["closing"], 1)
            self.assertEqual(sum(counts.values()) + 2, 17)
            self.assertEqual(len(counts) + 1, 14)
            self.assertIn("editorial_oracle", counts)

    def test_rotations_are_date_anchored_and_repeat_on_rerun(self):
        day = date(2026, 12, 8)
        first = edition_manifest(day)
        second = edition_manifest(day.isoformat())
        self.assertEqual(first, second)
        self.assertEqual(first["world_explorer_type"], WORLD_EXPLORER_ROTATION[day.toordinal() % 3])
        self.assertEqual(first["language"], LANGUAGE_ROTATION[day.toordinal() % 3])

    def test_github_output_uses_one_key_per_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "outputs.txt"
            from edition_schedule import write_github_outputs
            write_github_outputs(str(path))
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 6)
            self.assertTrue(all("=" in line and "\\\\n" not in line for line in lines))

    def test_rotation_advances_one_step_per_calendar_day(self):
        day = date(2026, 12, 8)
        a = edition_manifest(day)
        b = edition_manifest(day + timedelta(days=1))
        self.assertNotEqual(a["world_explorer_type"], b["world_explorer_type"])
        self.assertNotEqual(a["language"], b["language"])


if __name__ == "__main__":
    unittest.main()
