import unittest
from datetime import date, timedelta
from collections import Counter

from edition_schedule import edition_manifest
from daily_learning_collector import LANGUAGE_ENTRIES, LANGUAGE_MEDIA, choose_domain
from world_shards.section_handlers import language_of_the_day, cisa_daily_challenge


class DailyLearningTests(unittest.TestCase):
    def test_language_rotation_has_three_documented_entries_and_media(self):
        for language in ("egyptian", "quenya", "klingon"):
            self.assertTrue(LANGUAGE_ENTRIES[language]["body"])
            self.assertTrue(LANGUAGE_MEDIA[language].startswith("https://"))
        self.assertIn("fonogram", LANGUAGE_ENTRIES["egyptian"]["body"])
        self.assertIn("Tengwar", LANGUAGE_ENTRIES["quenya"]["body"])
        self.assertIn("pIqaD", LANGUAGE_ENTRIES["klingon"]["body"])

    def test_cisa_domain_distribution_uses_official_five_domain_weights(self):
        start = date(2026, 1, 1)
        observed = Counter(choose_domain((start + timedelta(days=offset)).isoformat()) for offset in range(100))
        self.assertEqual(observed, {"1": 18, "2": 18, "3": 12, "4": 26, "5": 26})

    def test_language_gate_rejects_modified_preedited_content(self):
        source = {
            "title": "word", "summary": "summary", "body": "body", "image_url": "https://example.test/a.png",
            "metadata": {"preedited_record": True, "language_of_day": "quenya"},
        }
        self.assertTrue(language_of_the_day.validate(source, dict(source)))
        with self.assertRaises(Exception):
            language_of_the_day.validate(source, dict(source, body="changed"))

    def test_cisa_gate_requires_independent_review_and_matching_key(self):
        source = {
            "title": "Question", "summary": "Scenario", "body": "HELYES VÁLASZ A) Alpha",
            "metadata": {
                "preedited_record": True, "cisa_answer": "A", "cisa_options": {
                    "A": "Alpha", "B": "Beta", "C": "Gamma", "D": "Delta",
                }, "cisa_independent_review": {"approved": True, "best_answer": "A"},
                "cisa_domain": "1", "cisa_topic": "Audit evidence",
            },
        }
        self.assertTrue(cisa_daily_challenge.validate(source, dict(source)))
        bad = dict(source, metadata=dict(source["metadata"], cisa_independent_review={"approved": False}))
        with self.assertRaises(Exception):
            cisa_daily_challenge.validate(bad, dict(bad))


if __name__ == "__main__":
    unittest.main()
