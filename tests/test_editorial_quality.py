import json
import unittest
from unittest.mock import patch

import edition_processor
from world_shards import editorial_quality
from world_shards.quality_policy import QualityGateError, validate_manual_recovery_content


class EditorialQualityModuleTests(unittest.TestCase):
    def test_json_parser_rejects_non_object_payload(self):
        with self.assertRaisesRegex(RuntimeError, "nem objektum"):
            editorial_quality.parse_ai_json_object('["not", "an", "object"]')

    def test_json_parser_keeps_safe_python_literal_compatibility(self):
        self.assertEqual(
            editorial_quality.parse_ai_json_object("{'title': 'Example'}"),
            {"title": "Example"},
        )

    def test_research_frontier_parser_keeps_all_required_editorial_fields(self):
        payload = {
            "title": "A substantial finding",
            "summary": "A meaningful explanation of the significance of this work.",
            "novelty": "A sufficiently detailed explanation of what changes compared with the prior view.",
            "challenge": "A critical question about the evidence and its limits.",
            "synthesis": "A concise synthesis of the result and its implications.",
        }
        parsed = editorial_quality.parse_generated_content(
            json.dumps(payload),
            section_code="research_frontier",
        )
        self.assertEqual(parsed, payload)

    def test_legacy_processor_ai_patch_is_seen_by_extracted_review_module(self):
        source = {
            "title": "A specific unresolved case",
            "source_name": "Test source",
            "source_url": "https://example.test/source",
            "body": "Documented source facts about a specific unresolved case.",
            "metadata": {"editorial_open_question": "What happened to the missing object?"},
        }
        generated = {
            "title": "The missing object",
            "summary": "A documented case with an unresolved central question.",
            "body": "The first documented clue is recorded in the source.\n\n"
                    "The second clue remains unexplained.\n\n"
                    "The central question is still unanswered.",
        }
        verdict = {
            "specific_case": True,
            "one_clear_open_question": True,
            "still_unresolved": True,
            "thought_provoking": True,
            "question": "What happened to the missing object?",
            "reason": "The case remains unresolved.",
        }
        with patch.object(edition_processor, "call_gemini", return_value=json.dumps(verdict)) as mocked:
            result = edition_processor.review_unsolved_content(source, generated)
        self.assertEqual(result, verdict)
        mocked.assert_called_once()

    def test_manual_recovery_accepts_shorter_content_without_style_requirements(self):
        self.assertTrue(validate_manual_recovery_content("battlefield", {
            "title": "A csata",
            "summary": "A forrás alapján rövid áttekintés.",
            "body": "A dokumentált események rövid, forráshű összefoglalása a rendelkezésre álló adatok alapján, lényegre törően.",
        }))

    def test_manual_recovery_accepts_research_frontier_structured_body(self):
        self.assertTrue(validate_manual_recovery_content("research_frontier", {
            "title": "A kutatás eredménye",
            "summary": "A tanulmány új összefüggést mutat be a vizsgált területen.",
            "novelty": "A korábbi megközelítéstől eltérő eredmény részletes bemutatása.",
            "challenge": "A bizonyíték korlátai és az értelmezés nyitott kérdései.",
            "synthesis": "A megállapítások rövid összegzése és következményei.",
        }))

    def test_manual_recovery_still_rejects_empty_or_placeholder_content(self):
        with self.assertRaises(QualityGateError):
            validate_manual_recovery_content("battlefield", {
                "title": "Cím nélkül",
                "summary": "Rövid összefoglaló.",
                "body": "Ez egy kellően hosszú szöveg, amely tartalmat ad.",
            })

    def test_sentence_helpers_preserve_abbreviations(self):
        self.assertEqual(
            editorial_quality.editorial_sentence_count("Dr. Smith arrived. Then he left."),
            2,
        )
        self.assertEqual(
            editorial_quality.split_editorial_sentences("Dr. Smith arrived. Then he left."),
            ["Dr. Smith arrived.", "Then he left."],
        )


if __name__ == "__main__":
    unittest.main()
