import unittest

from monster_hunt_collector import CLASSES, MONSTER_ARCHETYPES, _offline_monster_story, build_daily_game, existing_daily_item


class MonsterHuntTests(unittest.TestCase):

    def test_existing_daily_item_checks_remote_supabase_not_local_cache(self):
        class Query:
            def __init__(self):
                self.calls = []

            def select(self, fields):
                self.calls.append(("select", fields))
                return self

            def eq(self, field, value):
                self.calls.append(("eq", field, value))
                return self

            def contains(self, field, value):
                self.calls.append(("contains", field, value))
                return self

            def limit(self, value):
                self.calls.append(("limit", value))
                return self

            def execute(self):
                return type("Response", (), {"data": []})()

        class Remote:
            def __init__(self):
                self.query = Query()

            def table(self, name):
                self.table_name = name
                return self.query

        class Client:
            def __init__(self):
                self.remote = Remote()

            def table(self, name):
                raise AssertionError("A local SQLite cache must not suppress a missing remote monster.")

        client = Client()
        result = existing_daily_item(client, "2026-12-02")
        self.assertIsNone(result)
        self.assertEqual(client.remote.table_name, "shard_content_items")

    def test_three_distinct_daily_winning_rolls(self):
        game = build_daily_game("2026-12-02")["monster_hunt"]
        rolls = [game["winners"][key]["roll"] for key in ("warrior", "mage", "thief")]
        self.assertEqual(len(set(rolls)), 3)
        self.assertTrue(all(1 <= roll <= 6 for roll in rolls))

    def test_each_class_keeps_six_attacks_and_full_roll_mapping(self):
        game = build_daily_game("2026-12-02")["monster_hunt"]
        for key in ("warrior", "mage", "thief"):
            self.assertEqual(len(CLASSES[key]["attacks"]), 6)
            mapping = game["roll_map"][key]
            self.assertEqual(sorted(entry["roll"] for entry in mapping), [1, 2, 3, 4, 5, 6])
            self.assertEqual({entry["attack_id"] for entry in mapping},
                             {attack["id"] for attack in CLASSES[key]["attacks"]})
            winner = game["winners"][key]
            self.assertIn({"roll": winner["roll"], "attack_id": winner["attack_id"]}, mapping)

    def test_offline_monsters_rotate_through_distinct_archetypes(self):
        from datetime import date, timedelta

        start = date(2026, 12, 1)
        stories = [
            _offline_monster_story((start + timedelta(days=index)).isoformat())
            for index in range(len(MONSTER_ARCHETYPES))
        ]
        types = [story["monster_type"] for story in stories]
        self.assertEqual(len(types), len(set(types)))
        self.assertGreaterEqual(len(types), 10)
        self.assertTrue(all(story["image_prompt"] for story in stories))
        self.assertNotEqual(
            _offline_monster_story("2026-12-01")["monster_type"],
            _offline_monster_story("2026-12-02")["monster_type"],
        )

    def test_daily_mapping_changes_with_date_and_is_repeatable(self):
        first = build_daily_game("2026-12-02")
        second = build_daily_game("2026-12-03")
        self.assertEqual(first, build_daily_game("2026-12-02"))
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
