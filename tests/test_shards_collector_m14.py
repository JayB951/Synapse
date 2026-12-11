import unittest

from shards_collector_m14 import (
    CURATED_UNSOLVED_CASES,
    UNSOLVED_DIRECT_CASE_TITLES,
    UNSOLVED_QUERIES,
    is_unsolved_candidate,
    unsolved_candidate_rejection_reason,
    collect_unsolved_with_fallback,
)


class UnsolvedCollectorTests(unittest.TestCase):
    def test_curated_external_isdal_case_is_specific_and_unresolved(self):
        case = CURATED_UNSOLVED_CASES[0]
        self.assertEqual(case["title"], "The Isdal Woman")
        self.assertEqual(case["source_name"], "The Norwegian American")
        self.assertIn("identity", case["open_question"].casefold())
        self.assertTrue(is_unsolved_candidate({
            "title": case["title"],
            "extract": case["extract"],
        }))

    def test_direct_seed_cases_include_named_open_mysteries(self):
        for case in ("D. B. Cooper", "Mary Celeste", "Isdal Woman", "Roanoke Colony"):
            with self.subTest(case=case):
                self.assertIn(case, UNSOLVED_DIRECT_CASE_TITLES)

    def test_primary_queries_prioritize_named_documented_cases(self):
        queries = " ".join(UNSOLVED_QUERIES).casefold()
        for case in ("d. b. cooper", "mary celeste", "roanoke colony", "isdal woman"):
            with self.subTest(case=case):
                self.assertIn(case, queries)

    def test_named_case_with_explicit_unresolved_evidence_is_accepted(self):
        self.assertTrue(is_unsolved_candidate({
            "title": "D. B. Cooper",
            "extract": (
                "D. B. Cooper was the alias used by an unidentified man who hijacked "
                "a passenger aircraft in 1971 and disappeared after parachuting from it. "
                "His identity remains unknown, and the case has never been solved. "
                "Investigators have examined the flight, the ransom, and later "
                "evidence, but no conclusion has been accepted."
            ),
        }))
        self.assertTrue(is_unsolved_candidate({
            "title": "Mary Celeste",
            "extract": (
                "The Mary Celeste was found abandoned at sea with its crew missing. "
                "The cause of the crew's disappearance remains a mystery, and no "
                "definitive explanation has been accepted. The missing crew and "
                "the circumstances of the abandonment continue to be debated."
            ),
        }))

    def test_named_case_with_inconclusive_evidence_is_not_rejected_for_missing_second_phrase(self):
        page = {
            "title": "Mary Celeste",
            "extract": (
                "The Mary Celeste was discovered abandoned in the Atlantic Ocean in 1872. "
                "The crew was missing, and investigators examined the ship, its cargo, and "
                "the weather conditions. The evidence remains inconclusive about why the crew "
                "left the vessel. Several explanations have been proposed, but none has been "
                "established as definitive by the historical record. The ship itself was found "
                "seaworthy, with provisions and personal belongings still aboard."
            ),
        }
        self.assertIsNone(unsolved_candidate_rejection_reason(page))
        self.assertTrue(is_unsolved_candidate(page))

    def test_unsolved_rejection_reason_identifies_missing_evidence(self):
        page = {
            "title": "Mary Celeste",
            "extract": "A historical sailing ship discovered in the Atlantic Ocean. " * 8,
        }
        self.assertEqual(
            unsolved_candidate_rejection_reason(page),
            "no_explicit_unresolved_evidence",
        )

    def test_broad_history_overviews_are_not_unsolved_cases(self):
        self.assertFalse(is_unsolved_candidate({
            "title": "History of Israel",
            "extract": (
                "The origin of ancient Israel remains unknown to some scholars, "
                "but this article is a broad historical overview rather than one "
                "specific unresolved case. " * 4
            ),
        }))

    def test_discovery_expands_scopes_until_candidate_reserve_is_filled(self):
        from unittest.mock import patch
        calls = []

        def fake_collect(_supabase, scope_level=0):
            calls.append(scope_level)
            return {
                "section": "unsolved",
                "saved": 2 if scope_level == 0 else 3,
                "skipped": 0, "fetched": 2, "queries_checked": 8, "queries_failed": 0,
            }

        with patch("shards_collector_m14.collect_unsolved", side_effect=fake_collect):
            result = collect_unsolved_with_fallback(object())

        self.assertEqual(calls, [0, 1])
        self.assertEqual(result["saved"], 5)
        self.assertEqual(result["scopes_attempted"], [0, 1])

    def test_generic_unsolved_media_titles_are_rejected(self):
        self.assertFalse(is_unsolved_candidate({
            "title": "The Unexplained Files",
            "extract": "A television series investigating paranormal and unexplained phenomena. " * 8,
        }))



    def test_edition_selection_uses_the_same_collector_evidence_contract(self):
        import edition_builder
        accepted = {
            "title": "Mary Celeste",
            "summary": "The Mary Celeste was discovered abandoned at sea.",
            "body": (
                "The crew was missing, and the cause of the disappearance remains a mystery. "
                "Investigators examined the vessel and its cargo, but the evidence remains "
                "inconclusive about why the crew left. Several explanations have been proposed, "
                "but none has been established as definitive in the historical record. "
                "The ship was seaworthy and provisions remained aboard."
            ),
            "metadata": {},
        }
        rejected = {
            "title": "History of Israel",
            "summary": "A broad historical overview.",
            "body": (
                "The origin of ancient Israel remains unknown to some scholars, but this article "
                "is a broad historical overview rather than one specific unresolved case. "
            ) * 4,
            "metadata": {},
        }
        self.assertTrue(edition_builder.is_usable_unsolved_candidate(accepted))
        self.assertFalse(edition_builder.is_usable_unsolved_candidate(rejected))

    def test_editorial_gate_rejects_source_without_explicit_unsolved_evidence(self):
        from world_shards.section_handlers import unsolved
        from world_shards.quality_policy import QualityGateError

        source = {
            "title": "Mary Celeste",
            "summary": "A historical sailing ship discovered in the Atlantic Ocean.",
            "body": "The vessel was found in 1872 with cargo and provisions aboard. " * 8,
        }
        generated = {
            "title": "The Mary Celeste mystery",
            "summary": "A ship was found abandoned.",
            "body": "The Mary Celeste was discovered abandoned. What happened to the crew?",
        }
        with self.assertRaises(QualityGateError):
            unsolved.validate(source, generated, logger=__import__("logging").getLogger("test"), allow_format_deviation=True)

if __name__ == "__main__":
    unittest.main()
