import unittest
from world_shards.roster import SECTIONS, SECTION_BY_CODE, get_section


class ManualRosterTests(unittest.TestCase):
    def test_section_codes_are_unique(self):
        codes = [item["code"] for item in SECTIONS]
        self.assertEqual(len(codes), len(set(codes)))

    def test_agora_tracks_are_independent(self):
        self.assertNotEqual(get_section("agora_hungary"), get_section("agora_world"))
        self.assertEqual(get_section("agora_hungary")["quality_policy"], "agora")
        self.assertEqual(get_section("agora_world")["quality_policy"], "agora")

    def test_world_explorer_has_four_independent_categories(self):
        codes = set(SECTION_BY_CODE)
        self.assertTrue({
            "world_explorer_places", "world_explorer_life",
            "world_explorer_exoplanets", "world_explorer_dinosaurs",
        }.issubset(codes))

    def test_old_daily_rotation_is_not_part_of_catalogue(self):
        codes = set(SECTION_BY_CODE)
        self.assertNotIn("world_explorer", codes)
        self.assertNotIn("fantasy_challenge", codes)

    def test_unknown_section_is_rejected(self):
        with self.assertRaises(ValueError):
            get_section("not_a_section")


if __name__ == "__main__":
    unittest.main()
