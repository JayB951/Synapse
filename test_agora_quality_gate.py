import unittest
from unittest.mock import patch

from agora_quality_gate import enforce_editorial_quality


class FailedSemanticClient:
    def generate_json(self, *args, **kwargs):
        raise RuntimeError("daily quota exhausted")


class AgoraSemanticFallbackTests(unittest.TestCase):
    def test_provider_failure_is_unknown_and_does_not_block_deterministic_qa(self):
        deterministic_report = {
            "qa_engine": "AGORA_TWO_VOICE_QA_M2",
            "approved": True,
            "checks": [],
            "errors": [],
            "summary": {"check_count": 12, "error_count": 0},
        }
        with patch("agora_quality_gate.evaluate_quality", return_value=deterministic_report), \
             patch("agora_quality_gate.record_quality_gate") as record_gate:
            result = enforce_editorial_quality(
                {}, {}, {"status": "approved", "approved": True},
                client=FailedSemanticClient(),
            )

        self.assertTrue(result["approved"])
        self.assertEqual(result["status"], "approved")
        self.assertFalse(result["semantic_review_required"])
        self.assertTrue(result["semantic_review_expected"])
        self.assertFalse(result["semantic_review_available"])
        self.assertEqual(result["semantic_review_status"], "unknown")
        self.assertIn("daily quota exhausted", result["semantic_review_error"])
        self.assertIsNone(result["summary"]["semantic_review_approved"])
        self.assertEqual(record_gate.call_count, 2)

    def test_missing_semantic_client_is_unknown_not_a_publication_block(self):
        deterministic_report = {
            "qa_engine": "AGORA_TWO_VOICE_QA_M2",
            "approved": True,
            "checks": [],
            "errors": [],
            "summary": {"check_count": 12, "error_count": 0},
        }
        with patch("agora_quality_gate.evaluate_quality", return_value=deterministic_report), \
             patch("agora_quality_gate.record_quality_gate"):
            result = enforce_editorial_quality({}, {}, {"status": "approved", "approved": True}, client=None)
        self.assertTrue(result["approved"])
        self.assertEqual(result["semantic_review_status"], "unknown")
        self.assertFalse(result["semantic_review_available"])

    def test_explicit_semantic_rejection_still_blocks_publication(self):
        deterministic_report = {
            "qa_engine": "AGORA_TWO_VOICE_QA_M2",
            "approved": True,
            "checks": [],
            "errors": [],
            "summary": {"check_count": 12, "error_count": 0},
        }
        class RejectingClient:
            def generate_json(self, *args, **kwargs):
                return {
                    "approved": False,
                    "opinions_coherent": False,
                    "historical_persona_consistent": True,
                    "debate_responsive": True,
                    "factually_grounded": True,
                    "natural_hungarian": True,
                    "issues": ["Az egyik vélemény általános és nem hírspecifikus."],
                    "reason": "Súlyos tartalmi hiba",
                }
        with patch("agora_quality_gate.evaluate_quality", return_value=deterministic_report), \
             patch("agora_quality_gate.record_quality_gate"):
            with self.assertRaises(RuntimeError):
                enforce_editorial_quality({}, {}, {"status": "approved", "approved": True}, client=RejectingClient())


if __name__ == "__main__":
    unittest.main()
