import unittest
from unittest.mock import MagicMock, patch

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

    def test_second_pass_relaxes_story_length_but_keeps_game_integrity(self):
        import monster_hunt_collector as collector

        short = {
            "title": "Ködjáró",
            "summary": "A ködben különös alak figyel.",
            "story": "A lény a hegygerincen él. Éjszaka fényeket gyújt a kövek között, és elhagyott ösvényeket őriz.",
            "image_prompt": "A solitary fantasy creature on a misty mountain ridge.",
        }
        with self.assertRaisesRegex(RuntimeError, "90–130 szó"):
            collector._validate_monster_story(dict(short), "erdei bestia", strict_length=True)
        self.assertEqual(
            collector._validate_monster_story(dict(short), "erdei bestia", strict_length=False)["monster_type"],
            "erdei bestia",
        )

    def test_monster_story_never_leaks_game_attack_names(self):
        import monster_hunt_collector as collector

        result = {
            "title": "Ködjáró",
            "summary": "A ködben különös alak figyel.",
            "story": "A lény a hegygerincen él, ahol az éjszakai köd lassan körbezárja a régi őrtornyot. A Néma tű legendája minden faluban ismert, de a történet valójában egy elfeledett vándorról szól, aki soha nem tért vissza a völgyből.",
            "image_prompt": "A solitary fantasy creature on a misty mountain ridge.",
        }
        with self.assertRaisesRegex(RuntimeError, "támadásnevet"):
            collector._validate_monster_story(result, "erdei bestia", strict_length=False)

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

    def test_image_failure_does_not_prevent_saving_daily_game(self):
        import monster_hunt_collector as collector

        client = MagicMock()
        inserted = {"data": [{"id": "monster-1"}]}
        client.table.return_value.insert.return_value.execute.return_value = type(
            "Response", (), inserted
        )()
        fake_datetime = MagicMock()
        fake_datetime.now.return_value.date.return_value.isoformat.return_value = "2026-12-04"

        with patch.object(collector, "datetime", fake_datetime), \
             patch.object(collector, "create_resilient_client", return_value=client), \
             patch.object(collector, "existing_daily_item", return_value=None), \
             patch.object(collector, "generate_monster_story", return_value={
                 "title": "Vörös Hold pikkelyőre",
                 "summary": "Egy űrbéli ragadozó figyeli az állomást.",
                 "story": "A lény a kráter peremén mozog.",
                 "image_prompt": "An alien reptile on a red moon.",
                 "monster_type": "űrbéli hüllő",
             }), \
             patch.object(collector, "generate_monster_image", side_effect=RuntimeError("image timeout")):
            collector.main()

        record = client.table.return_value.insert.call_args.args[0]
        self.assertIsNone(record["image_url"])
        self.assertEqual(record["metadata"]["image_provider"], "Kép nélkül – a történet és a játék elérhető")
        self.assertEqual(record["metadata"]["monster_hunt"]["monster_name"], "Vörös Hold pikkelyőre")

    def test_daily_mapping_changes_with_date_and_is_repeatable(self):
        first = build_daily_game("2026-12-02")
        second = build_daily_game("2026-12-03")
        self.assertEqual(first, build_daily_game("2026-12-02"))
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
