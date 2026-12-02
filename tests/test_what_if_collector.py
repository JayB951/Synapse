import unittest
from unittest.mock import MagicMock, patch

import what_if_collector


class WhatIfCollectorTests(unittest.TestCase):
    def test_film_pool_only_contains_requested_year_range(self):
        self.assertTrue(what_if_collector.FILMS)
        self.assertTrue(all(1990 <= year <= 2026 for _, year in what_if_collector.FILMS))

    def test_generated_story_is_limited_to_200_words(self):
        story = " ".join(["szó"] * 201)
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test"}), patch.object(
            what_if_collector.requests, "post"
        ) as post:
            post.return_value.status_code = 200
            post.return_value.raise_for_status.return_value = None
            post.return_value.json.return_value = {"candidates": [{"content": {"parts": [{
                "text": __import__("json").dumps({
                    "turning_point": "A hős másként dönt.",
                    "story": story,
                })
            }]}}]}
            with patch.object(what_if_collector.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "teljes szószám=205"):
                    what_if_collector.generate_story("The Matrix", 1999, "Neo másik döntése")

    def test_record_contains_film_year_image_and_story_metadata(self):
        with patch.object(
            what_if_collector, "generate_story",
            return_value=("A piros helyett a kék pirula.", "Alternatív történet " * 20),
        ):
            record = what_if_collector.build_record("2026-12-03", ("The Matrix", 1999), "https://img.example/poster.jpg")
        self.assertEqual(record["section_code"], "what_if")
        self.assertIn("(1999)", record["title"])
        self.assertEqual(record["image_url"], "https://img.example/poster.jpg")
        self.assertEqual(record["metadata"]["what_if_film_year"], 1999)
        self.assertIn("A piros helyett", record["body"])


if __name__ == "__main__":
    unittest.main()
