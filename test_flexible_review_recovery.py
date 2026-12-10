import json
import unittest
from unittest.mock import patch

from world_shards import editorial_quality


class FlexibleEditorialReviewRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.section = "what_if"
        self.fields = editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS[self.section]
        self.source = {
            "title": "Tesztfilm",
            "metadata": {"what_if_film_title": "Tesztfilm", "what_if_film_year": 2020},
        }
        self.generated = {
            "title": "Mi lett volna, ha?",
            "summary": "Egyetlen fordulópont következményei.",
            "body": "A történet részletes, magyar nyelvű ellenpontja. " * 20,
        }

    def complete_verdict(self):
        verdict = {field: True for field in self.fields}
        verdict.update({"severity": "NON", "reason": "A történet koherens és a feltételeknek megfelel."})
        return verdict

    @patch("world_shards.editorial_quality.call_gemini")
    @patch("groq_text.generate_json")
    @patch("groq_text.quota_exhausted", return_value=False)
    @patch("groq_text.configured", return_value=True)
    def test_incomplete_primary_review_retries_only_review_on_groq(
        self, _configured, _quota, groq_generate, primary_call
    ):
        primary_call.return_value = json.dumps({
            "severity": "NON",
            "reason": "A válasz hiányos.",
        })
        expected = self.complete_verdict()
        groq_generate.return_value = expected

        result = editorial_quality.review_flexible_section(
            self.section, self.source, self.generated
        )

        self.assertEqual(result, expected)
        primary_call.assert_called_once()
        groq_generate.assert_called_once()
        self.assertEqual(self.generated["title"], "Mi lett volna, ha?")

    @patch("world_shards.editorial_quality.call_gemini")
    @patch("groq_text.generate_json")
    def test_complete_primary_review_does_not_consume_groq_quota(
        self, groq_generate, primary_call
    ):
        expected = self.complete_verdict()
        primary_call.return_value = json.dumps(expected)

        result = editorial_quality.review_flexible_section(
            self.section, self.source, self.generated
        )

        self.assertEqual(result, expected)
        primary_call.assert_called_once()
        groq_generate.assert_not_called()

    @patch("world_shards.editorial_quality.call_gemini")
    @patch("groq_text.generate_json")
    @patch("groq_text.quota_exhausted", return_value=False)
    @patch("groq_text.configured", return_value=True)
    def test_incomplete_fallback_remains_a_closed_quality_gate(
        self, _configured, _quota, groq_generate, primary_call
    ):
        primary_call.return_value = '{"severity":"NON","reason":"incomplete"}'
        groq_generate.return_value = {"severity": "NON", "reason": "still incomplete"}

        with self.assertRaisesRegex(RuntimeError, "nem volt értékelhető"):
            editorial_quality.review_flexible_section(
                self.section, self.source, self.generated
            )

        primary_call.assert_called_once()
        groq_generate.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
