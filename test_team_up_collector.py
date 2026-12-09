import unittest
from datetime import date, timedelta

import team_up_collector as team_up
from edition_schedule import edition_manifest


class TeamUpCollectorTests(unittest.TestCase):
    def test_all_initial_universes_have_fifteen_characters_and_three_per_tier(self):
        self.assertEqual(len(team_up.UNIVERSES), 12)
        for universe in team_up.UNIVERSES:
            with self.subTest(universe=universe["id"]):
                payload = {
                    "universe": {
                        "id": universe["id"], "franchise": universe["franchise"],
                        "label": universe["label"], "continuity": universe["continuity"],
                    },
                    "threat": {**universe["threats"][0], "universe_id": universe["id"]},
                    "variant": dict(team_up.CHALLENGE_VARIANTS[0]),
                    "challenge_id": f"test:{universe['id']}",
                    "characters": [
                        {**character, "universe_id": universe["id"]}
                        for character in universe["characters"]
                    ],
                    "token_budget": 10, "team_size": 5, "no_solution": True,
                }
                self.assertTrue(team_up.validate_payload(payload))
                self.assertEqual(len(universe["characters"]), 15)

    def test_three_day_roster_activates_team_up_only_on_its_slot(self):
        base = date(2026, 12, 9)
        days = [base + timedelta(days=i) for i in range(3)]
        active = [edition_manifest(day)["three_day_section"] for day in days]
        self.assertEqual(active, ["captain_bridge", "monster_hunt", "team_up"])
        team_up_day = days[2]
        payload = team_up.choose_daily_challenge(team_up_day)
        self.assertEqual(payload["universe"]["id"], "pokemon-kanto-151")
        self.assertEqual(payload["threat"]["id"], "team-rocket")
        self.assertTrue(team_up.validate_payload(payload))

    def test_daily_challenge_is_deterministic_and_universe_consistent(self):
        day = next(
            date(2026, 12, 8) + timedelta(days=i)
            for i in range(3)
            if edition_manifest(date(2026, 12, 8) + timedelta(days=i))["three_day_section"] == "team_up"
        )
        first = team_up.choose_daily_challenge(day)
        second = team_up.choose_daily_challenge(day.isoformat())
        self.assertEqual(first, second)
        self.assertEqual(first["threat"]["universe_id"], first["universe"]["id"])
        self.assertTrue(all(x["universe_id"] == first["universe"]["id"] for x in first["characters"]))
        self.assertEqual(len(first["characters"]), 15)
        self.assertEqual(first["token_budget"], 10)
        self.assertEqual(first["team_size"], 5)
        self.assertNotIn("solution", first)

    def test_144_distinct_challenges_prevent_a_repeat_within_365_days(self):
        start = date(2026, 12, 11)
        titles = [
            team_up.build_record(start + timedelta(days=3 * index))["title"]
            for index in range(144)
        ]
        self.assertEqual(len(set(titles)), 144)
        # A challenge repeats only after 144 Team UP editions (432 calendar days).
        self.assertEqual(
            team_up.build_record(start)["title"],
            team_up.build_record(start + timedelta(days=432))["title"],
        )

    def test_rejects_mixed_universes_duplicate_characters_and_wrong_budget(self):
        day = next(
            date(2026, 12, 8) + timedelta(days=i)
            for i in range(3)
            if edition_manifest(date(2026, 12, 8) + timedelta(days=i))["three_day_section"] == "team_up"
        )
        payload = team_up.choose_daily_challenge(day)
        mixed = dict(payload)
        mixed["characters"] = [dict(x) for x in payload["characters"]]
        mixed["characters"][0]["universe_id"] = "another-universe"
        with self.assertRaises(ValueError):
            team_up.validate_payload(mixed)
        duplicate = dict(payload)
        duplicate["characters"] = [dict(x) for x in payload["characters"]]
        duplicate["characters"][1]["name"] = duplicate["characters"][0]["name"]
        with self.assertRaises(ValueError):
            team_up.validate_payload(duplicate)
        wrong_budget = dict(payload, token_budget=11)
        with self.assertRaises(ValueError):
            team_up.validate_payload(wrong_budget)
        wrong_threat = dict(payload, threat=dict(payload["threat"], name="Másik univerzum fenyegetése"))
        with self.assertRaises(ValueError):
            team_up.validate_payload(wrong_threat)

    def test_build_record_is_open_ended_and_has_no_solution(self):
        with self.assertRaises(ValueError):
            team_up.build_record(date(2026, 12, 9))
        day = next(
            date(2026, 12, 8) + timedelta(days=i)
            for i in range(3)
            if edition_manifest(date(2026, 12, 8) + timedelta(days=i))["three_day_section"] == "team_up"
        )
        record = team_up.build_record(day)
        self.assertEqual(record["section_code"], "team_up")
        self.assertEqual(record["metadata"]["content_type"], "team_up")
        self.assertTrue(record["metadata"]["preedited_record"])
        self.assertNotIn("solution", record["metadata"]["team_up"])
        self.assertIn("Nincs előre megadott vagy ajánlott megoldás", record["body"])
        for character in record["metadata"]["team_up"]["characters"]:
            self.assertIn(character["name"], record["body"])
        self.assertIn("5 ZSETON", record["body"])
        self.assertIn("1 ZSETON", record["body"])
        invalid_open_rule = dict(record["metadata"]["team_up"], no_solution=False)
        with self.assertRaises(ValueError):
            team_up.validate_payload(invalid_open_rule)


if __name__ == "__main__":
    unittest.main()
