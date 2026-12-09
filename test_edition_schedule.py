import unittest
import tempfile
from pathlib import Path
from datetime import date, timedelta

from edition_schedule import (
    edition_manifest, expected_counts, expected_item_count,
    WORLD_EXPLORER_ROTATION, LANGUAGE_ROTATION, THREE_DAY_ROTATION,
    ALWAYS_COUNTS, EVEN_COUNTS, ODD_COUNTS, LOGICAL_SECTION_CODES,
    active_logical_section_codes,
)


class EditionScheduleTests(unittest.TestCase):
    def test_even_and_odd_rosters_keep_their_parity_sections(self):
        even = edition_manifest(date(2026, 12, 8))
        odd = edition_manifest(date(2026, 12, 9))
        self.assertEqual(even["parity"], "even")
        self.assertEqual(odd["parity"], "odd")
        for code in ("the_thinker", "unsolved"):
            self.assertIn(code, even["counts"])
            self.assertNotIn(code, odd["counts"])
        for code in ("fundamentals", "battlefield"):
            self.assertIn(code, odd["counts"])
            self.assertNotIn(code, even["counts"])
        self.assertEqual(even["closing_type"], "comic")
        self.assertEqual(odd["closing_type"], "joke")

    def test_three_day_rotation_uses_captain_monster_and_team_up(self):
        start = date(2026, 12, 9)
        active = [
            edition_manifest(start + timedelta(days=offset))["three_day_section"]
            for offset in range(3)
        ]
        self.assertEqual(active, list(THREE_DAY_ROTATION))
        for offset, code in enumerate(active):
            manifest = edition_manifest(start + timedelta(days=offset))
            self.assertEqual(manifest["counts"].get(code), 1)
            for other in set(THREE_DAY_ROTATION) - {code}:
                self.assertNotIn(other, manifest["counts"])

    def test_full_manifest_contains_sixteen_distinct_logical_sections(self):
        self.assertEqual(len(LOGICAL_SECTION_CODES), 16)
        self.assertEqual(len(set(LOGICAL_SECTION_CODES)), 16)
        self.assertEqual(len(active_logical_section_codes(date(2026, 12, 9))), 14)
        self.assertEqual(len(active_logical_section_codes(date(2026, 12, 8))), 14)

    def test_daily_item_count_is_seventeen_and_agora_is_two(self):
        for offset in range(12):
            day = date(2026, 12, 8) + timedelta(days=offset)
            manifest = edition_manifest(day)
            self.assertEqual(expected_item_count(day), 17)
            self.assertEqual(manifest["logical_section_count"], 16)
            self.assertEqual(manifest["active_logical_section_count"], 14)
            counts = expected_counts(day)
            self.assertEqual(counts["research_frontier"], 5)
            self.assertEqual(counts["editorial_oracle"], 1)
            self.assertEqual(counts["closing"], 1)
            self.assertEqual(sum(counts.values()), 17)
            self.assertEqual(len(counts) + 1, 14)
            self.assertIn(edition_manifest(day)["three_day_section"], counts)

    def test_rotations_are_date_anchored_and_repeat_on_rerun(self):
        day = date(2026, 12, 8)
        first = edition_manifest(day)
        second = edition_manifest(day.isoformat())
        self.assertEqual(first, second)
        self.assertEqual(first["world_explorer_type"], WORLD_EXPLORER_ROTATION[day.toordinal() % 3])
        self.assertEqual(first["language"], LANGUAGE_ROTATION[day.toordinal() % 3])
        self.assertEqual(set(LANGUAGE_ROTATION), {"egyptian", "klingon", "elf"})
        self.assertEqual(first["three_day_section"], THREE_DAY_ROTATION[day.toordinal() % 3])

    def test_github_output_uses_one_key_per_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "outputs.txt"
            from edition_schedule import write_github_outputs
            write_github_outputs(str(path))
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 7)
            self.assertTrue(all("=" in line and "\\n" not in line for line in lines))
            self.assertTrue(any(line.startswith("three_day_section=") for line in lines))

    def test_daily_world_and_language_rotations_advance_one_step(self):
        day = date(2026, 12, 8)
        a = edition_manifest(day)
        b = edition_manifest(day + timedelta(days=1))
        self.assertNotEqual(a["world_explorer_type"], b["world_explorer_type"])
        self.assertNotEqual(a["language"], b["language"])


if __name__ == "__main__":
    unittest.main()
