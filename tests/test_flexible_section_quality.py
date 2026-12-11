import json
import unittest
from unittest.mock import patch

import edition_processor
from world_shards.quality_policy import (
    QualityGateError, SectionFormatError,
    editorial_quality_passes, editorial_quality_severity,
)
from world_shards.section_handlers import what_if, vs, monster_hunt


class FlexibleSeverityPolicyTests(unittest.TestCase):
    def test_non_minor_and_mid_are_publishable(self):
        for severity in ("NON", "MINOR", "MID"):
            with self.subTest(severity=severity):
                self.assertEqual(editorial_quality_severity({"severity": severity}), severity)
                self.assertTrue(editorial_quality_passes({"severity": severity}))

    def test_high_and_critical_are_blocking(self):
        for severity in ("HIGH", "CRITICAL"):
            with self.subTest(severity=severity):
                self.assertFalse(editorial_quality_passes({"severity": severity}))

    def test_legacy_major_remains_blocking(self):
        self.assertEqual(editorial_quality_severity({"severity": "MAJOR"}), "HIGH")
        self.assertFalse(editorial_quality_passes({"severity": "MAJOR"}))

    def test_non_with_contradictory_false_criterion_is_not_silently_accepted(self):
        verdict = {"severity": "NON", "criterion": False}
        self.assertEqual(editorial_quality_severity(verdict), "HIGH")
        self.assertFalse(editorial_quality_passes(verdict))


class FlexibleFirstPassFormatTests(unittest.TestCase):
    def test_what_if_short_story_is_recoverable_only_on_relaxed_pass(self):
        source = {
            "title": "The Matrix – Mi lett volna, ha?",
            "summary": "A fordulat.",
            "body": "MI VÁLTOZIK MEG?\nA fordulat.\n\nMI LETT VOLNA, HA…?\n" + "történet " * 120,
            "metadata": {"what_if_film_title": "The Matrix", "what_if_film_year": 1999},
        }
        with self.assertRaises(SectionFormatError):
            what_if.validate(source, source)
        self.assertTrue(what_if.validate(source, source, allow_editorial_rewrite=True))

    def test_vs_requires_four_beats_only_on_first_pass(self):
        body = (
            "AZ ÖSSZECSAPÁS\nElső taktikai lépés.\n\nMásodik taktikai lépés."
            "\n\nHarmadik taktikai lépés.\n\nNYITOTT KÉRDÉS\nKi nyerne?"
        )
        source = {
            "title": "VS.",
            "summary": "Nyitott párosítás.",
            "body": body,
            "metadata": {"fighter_a": "A", "fighter_b": "B", "arena": "Aréna"},
        }
        with self.assertRaises(SectionFormatError):
            vs.validate(source, source)
        self.assertTrue(vs.validate(source, source, allow_editorial_rewrite=True))

    def test_monster_story_word_range_is_recoverable(self):
        body = "A lény a ködben él. " * 15
        source = {
            "title": "Napi szörnyvadászat: Ködlény",
            "summary": "Egy különös lény.",
            "body": body,
            "metadata": {"content_type": "monster_hunt"},
        }
        with self.assertRaises(SectionFormatError):
            monster_hunt.validate(source, source)
        self.assertTrue(monster_hunt.validate(source, source, allow_editorial_rewrite=True))


class FlexibleReviewPromptTests(unittest.TestCase):
    def test_review_prompt_never_rejects_length_or_paragraph_variance(self):
        source = {
            "title": "The Matrix",
            "summary": "A film.",
            "body": "Forrás.",
            "metadata": {"what_if_film_title": "The Matrix", "what_if_film_year": 1999},
        }
        generated = {"title": "Rövid cím", "summary": "Rövid összefoglaló", "body": "Rövid, de koherens történet."}
        response = {
            **{field: True for field in edition_processor.editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS["what_if"]},
            "severity": "MID",
            "reason": "A történet tömör, de koherens.",
        }
        with patch.object(edition_processor.editorial_quality, "call_gemini", return_value=json.dumps(response)) as reviewer:
            verdict = edition_processor.editorial_quality.review_flexible_section("what_if", source, generated)
        prompt = reviewer.call_args.args[0]
        self.assertIn("szószám", prompt)
        self.assertIn("SOHA", prompt)
        self.assertEqual(verdict["severity"], "MID")


    def test_groq_fallback_receives_explicit_complete_json_contract(self):
        fields = edition_processor.editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS["vs"]
        verdict = {
            **{field: True for field in fields},
            "severity": "MID",
            "reason": "Mindkét félnek van érdemi taktikai lehetősége.",
        }
        with (
            patch.object(
                edition_processor.editorial_quality, "call_gemini",
                side_effect=RuntimeError("primary reviewer unavailable"),
            ),
            patch("groq_text.configured", return_value=True),
            patch("groq_text.quota_exhausted", return_value=False),
            patch("groq_text.generate_json", return_value=verdict) as groq,
        ):
            result = edition_processor.editorial_quality.review_flexible_section(
                "vs",
                {"metadata": {"fighter_a": "A", "fighter_b": "B", "arena": "Tesztaréna"}},
                {"title": "A kontra B", "summary": "Nyitott párharc.", "body": "A két fél taktikát vált."},
            )
        self.assertEqual(result["severity"], "MID")
        prompt = groq.call_args.kwargs["system_prompt"] + groq.call_args.args[0]
        for field in fields:
            self.assertIn(field, prompt)
        self.assertIn('"required"', prompt)
        self.assertIn('"severity"', prompt)
        self.assertIn('"additionalProperties":false', prompt)

class FlexibleSecondGenerationTests(unittest.TestCase):
    def _verdict(self, severity):
        fields = edition_processor.editorial_quality.FLEXIBLE_SECTION_REVIEW_FIELDS["what_if"]
        return {**{field: True for field in fields}, "severity": severity, "reason": "A történet koherens."}

    def _source(self):
        return {
            "title": "The Matrix – Mi lett volna, ha?",
            "summary": "A fordulat.",
            "body": "MI VÁLTOZIK MEG?\nA fordulat.\n\nMI LETT VOLNA, HA…?\nEredeti történet.",
            "metadata": {"what_if_film_title": "The Matrix", "what_if_film_year": 1999},
        }

    def test_format_failure_gets_one_relaxed_retry_and_mid_is_accepted(self):
        source = self._source()
        generated = {"title": source["title"], "summary": source["summary"], "body": source["body"]}
        replacement = {
            "title": "A modell által megváltoztatott, hibás filmcím",
            "summary": "A megváltozott döntés következménye.",
            "body": "Rövid, de koherens alternatív történet, világos ok-okozati lánccal.",
        }
        calls = []
        def validator(_source, _generated, allow_editorial_rewrite=False):
            calls.append(allow_editorial_rewrite)
            if not allow_editorial_rewrite:
                raise SectionFormatError("Túl rövid első generálás.")
            return True

        with (
            patch.object(edition_processor, "call_gemini", return_value=json.dumps(replacement)) as generation,
            patch.object(edition_processor.editorial_quality, "review_flexible_section", return_value=self._verdict("MID")),
        ):
            edition_processor._process_flexible_section_quality(
                "what_if", "WHAT IF teszt", validator, source, generated
            )
        self.assertEqual(calls, [False, True])
        generation.assert_called_once()
        self.assertEqual(generated["body"], replacement["body"])
        self.assertEqual(generated["title"], source["title"])

    def test_high_review_gets_one_repair_and_mid_after_repair_passes(self):
        source = self._source()
        generated = {"title": source["title"], "summary": "A fordulat.", "body": "Eredeti történet."}
        replacement = {
            "title": source["title"],
            "summary": "Javított fordulat.",
            "body": "A szereplő másként dönt, ezért a szövetség felbomlik, és új konfliktus kezdődik.",
        }
        with (
            patch.object(edition_processor, "call_gemini", return_value=json.dumps(replacement)) as generation,
            patch.object(
                edition_processor.editorial_quality, "review_flexible_section",
                side_effect=[self._verdict("HIGH"), self._verdict("MID")],
            ) as review,
        ):
            edition_processor._process_flexible_section_quality(
                "what_if", "WHAT IF teszt", lambda *_a, **_k: True, source, generated
            )
        self.assertEqual(generation.call_count, 1)
        self.assertEqual(review.call_count, 2)
        self.assertEqual(generated["body"], replacement["body"])

    def test_high_after_second_generation_still_blocks(self):
        source = self._source()
        generated = {"title": source["title"], "summary": "A fordulat.", "body": "Eredeti történet."}
        replacement = {
            "title": source["title"],
            "summary": "Javított fordulat.",
            "body": "A javított történet még mindig súlyos hibát tartalmaz.",
        }
        with (
            patch.object(edition_processor, "call_gemini", return_value=json.dumps(replacement)),
            patch.object(
                edition_processor.editorial_quality, "review_flexible_section",
                side_effect=[self._verdict("CRITICAL"), self._verdict("HIGH")],
            ),
        ):
            with self.assertRaises(QualityGateError):
                edition_processor._process_flexible_section_quality(
                    "what_if", "WHAT IF teszt", lambda *_a, **_k: True, source, generated
                )


if __name__ == "__main__":
    unittest.main()
