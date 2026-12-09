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

    def test_fundamentals_incomplete_cloudflare_review_uses_structured_groq_review(self):
        source = {"title": "Access control", "body": "Documented source facts about access control."}
        generated = {
            "title": "Access control",
            "summary": "A hozzáférés-vezérlés lényege.",
            "body": "A hozzáférés-vezérlés definíciója a jogosultságok szabályozása. "
                    "A működés lépésekből áll. Például egy felhasználó csak jóváhagyott adatot érhet el. "
                    "Gyakori tévhit, hogy minden belső felhasználó mindent láthat. "
                    "A gyakorlatban a korlátokat is figyelembe kell venni.",
        }
        verdict = {
            "one_specific_concept": True, "definition_accurate": True,
            "mechanism_explained": True, "worked_example_present": True,
            "misconception_addressed": True, "limits_and_applications_explained": True,
            "no_unsupported_specifics": True, "severity": "NONE",
            "reason": "A fogalom, a működés és a példa is megfelelő.",
        }
        with patch.object(editorial_quality, "call_gemini", return_value="{}"), \
             patch("groq_text.configured", return_value=True), \
             patch("groq_text.quota_exhausted", return_value=False), \
             patch("groq_text.generate_json", return_value=verdict) as groq:
            result = editorial_quality.review_fundamentals_content(source, generated)
        self.assertEqual(result, verdict)
        groq.assert_called_once()

    def test_battlefield_incomplete_cloudflare_review_uses_groq_with_each_diagnostic(self):
        source = {"title": "Pedestal hadművelet", "body": "Documented source facts about the operation."}
        generated = {
            "title": "A Pedestal hadművelet",
            "summary": "A máltai konvoj hadműveletének elemzése.",
            "body": "A cikk a konkrét hadműveletet, a feleket, a célokat és a fordulópontot elemzi.",
        }
        fields = (
            "specific_historical_event", "date_and_location_grounded",
            "belligerents_and_objectives_clear", "military_analysis_substantive",
            "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
            "uncertainty_and_source_limits_respected", "no_invented_facts",
            "substantive_hungarian_article",
        )
        verdict = {field: True for field in fields}
        verdict.update({
            "severity": "NONE",
            "reason": "A cikk mind a kilenc hadtörténeti szempontnak megfelel.",
            "criterion_diagnostics": {field: "A cikk konkrét, ellenőrizhető részletekkel alátámasztja ezt a feltételt." for field in fields},
        })
        with patch.object(editorial_quality, "call_gemini", return_value="{}"), \
             patch("groq_text.configured", return_value=True), \
             patch("groq_text.quota_exhausted", return_value=False), \
             patch("groq_text.generate_json", return_value=verdict) as groq:
            result = editorial_quality.review_battlefield_content(source, generated)
        self.assertEqual(result, verdict)
        self.assertEqual(set(result["criterion_diagnostics"]), set(fields))
        groq.assert_called_once()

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


    def test_quality_severity_accepts_non_minor_mid_and_blocks_high_critical(self):
        from world_shards.quality_policy import editorial_quality_passes, editorial_quality_severity

        for severity in ("NON", "NONE", "MINOR", "MID"):
            self.assertTrue(editorial_quality_passes({"severity": severity}))
        for severity in ("HIGH", "MAJOR", "CRITICAL"):
            self.assertFalse(editorial_quality_passes({"severity": severity}))
        self.assertEqual(editorial_quality_severity({"severity": "MAJOR"}), "HIGH")

    def test_mid_may_contain_non_blocking_false_criterion(self):
        from world_shards.quality_policy import editorial_quality_passes

        self.assertTrue(editorial_quality_passes({
            "severity": "MID",
            "formatting_ok": False,
            "substantive_accuracy": True,
        }))

    def test_non_with_failed_criterion_is_treated_as_contradictory_high(self):
        from world_shards.quality_policy import editorial_quality_passes, editorial_quality_severity

        verdict = {"severity": "NON", "factual_accuracy": False}
        self.assertEqual(editorial_quality_severity(verdict), "HIGH")
        self.assertFalse(editorial_quality_passes(verdict))


    def test_flexible_what_if_reviewer_accepts_mid_and_ignores_format(self):
        fields = editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS["what_if"]
        verdict = {field: True for field in fields}
        verdict.update({"severity": "MID", "reason": "A történet rövidebb, de koherens és filmhű."})
        source = {"title": "The Matrix (1999)", "summary": "A film", "body": "Eredeti történet."}
        generated = {"title": "The Matrix – Mi lett volna, ha?", "summary": "Fordulat", "body": "Rövid, de teljes alternatív történet."}
        with patch.object(editorial_quality, "call_gemini", return_value=json.dumps(verdict)) as call:
            result = editorial_quality.review_what_if_content(source, generated)
        self.assertEqual(result["severity"], "MID")
        call.assert_called_once()
        self.assertIn("szószám", call.call_args.args[0])

    def test_flexible_preedited_reviewer_reports_unknown_when_gemini_and_groq_are_unavailable(self):
        source = {"title": "Film", "summary": "Summary", "body": "Story", "metadata": {}}
        generated = {"title": "Film", "summary": "Summary", "body": "Short but coherent story."}
        with patch.object(editorial_quality, "call_gemini", side_effect=RuntimeError("Gemini quota")), \\
             patch("groq_text.configured", return_value=False):
            verdict = editorial_quality.review_what_if_content(source, generated)
        self.assertEqual(verdict["severity"], "UNKNOWN")
        self.assertIn("review", verdict["reason"].lower())

    def test_flexible_preedited_processor_repairs_high_once_and_accepts_mid(self):
        fields = editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS["what_if"]
        rejected = {field: True for field in fields}
        rejected.update({"film_world_consistent": False, "severity": "HIGH", "reason": "A történet idegen technológiát hoz be."})
        accepted = {field: True for field in fields}
        accepted.update({"severity": "MID", "reason": "A rövidebb változat koherens."})
        source = {"title": "Film", "summary": "Filmösszefoglaló", "body": "Forrás történet.",
                  "metadata": {"what_if_film_title": "Film", "what_if_film_year": 2000}}
        initial = {"title": "Film", "summary": "Fordulat", "body": "Hibás történet."}
        repaired = {"title": "Film", "summary": "Fordulat", "body": "Javított, rövidebb történet."}
        with patch.object(editorial_processor := edition_processor, "call_gemini", return_value='{"title":"Film","summary":"Fordulat","body":"Javított történet."}') as generate, \
             patch.object(edition_processor, "parse_generated_content", return_value=repaired), \
             patch.object(edition_processor, "_record_review_quality"), \
             patch.object(editorial_quality, "review_what_if_content", side_effect=[rejected, accepted]):
            result = edition_processor._review_and_repair_flexible_preedited_section("what_if", source, initial)
        self.assertEqual(result, repaired)
        generate.assert_called_once()

    def test_flexible_preedited_processor_does_not_repair_mid(self):
        fields = editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS["vs"]
        accepted = {field: True for field in fields}
        accepted.update({"severity": "MID", "reason": "Kisebb hiányosság, de publikálható."})
        with patch.object(edition_processor, "_record_review_quality"), \
             patch.object(editorial_quality, "review_vs_content", return_value=accepted), \
             patch.object(edition_processor, "call_gemini") as generate:
            result = edition_processor._review_and_repair_flexible_preedited_section(
                "vs", {"title": "A", "summary": "B", "body": "C"},
                {"title": "A", "summary": "B", "body": "C"},
            )
        self.assertEqual(result["body"], "C")
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
