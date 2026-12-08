import unittest
from unittest.mock import patch

import ai_usage_telemetry as telemetry


class AIUsageTelemetryTests(unittest.TestCase):
    def setUp(self):
        telemetry.set_usage_context(
            section_code="research_frontier",
            edition_date="2026-12-08",
            operation="unit_test",
        )

    def test_gemini_usage_metadata_is_recorded_as_measured(self):
        with patch.object(telemetry, "_database_insert", return_value="event-1") as insert:
            event_id = telemetry.record_usage(
                "gemini", "gemini-3.8-flash",
                usage={
                    "promptTokenCount": 120,
                    "candidatesTokenCount": 35,
                    "totalTokenCount": 155,
                },
                prompt="prompt", output="answer",
            )
        self.assertEqual(event_id, "event-1")
        row = insert.call_args.args[0]
        self.assertEqual(row["input_tokens"], 120)
        self.assertEqual(row["output_tokens"], 35)
        self.assertEqual(row["total_tokens"], 155)
        self.assertFalse(row["tokens_estimated"])
        self.assertEqual(row["section_code"], "research_frontier")

    def test_cloudflare_missing_usage_is_explicitly_estimated(self):
        with patch.object(telemetry, "_database_insert", return_value="event-2") as insert:
            telemetry.record_usage(
                "cloudflare", "llama-model",
                usage={}, prompt="x" * 400, output="y" * 80,
            )
        row = insert.call_args.args[0]
        self.assertEqual(row["input_tokens"], 100)
        self.assertEqual(row["output_tokens"], 20)
        self.assertEqual(row["total_tokens"], 120)
        self.assertTrue(row["tokens_estimated"])

    def test_unknown_usage_is_not_fabricated(self):
        with patch.object(telemetry, "_database_insert", return_value="event-3") as insert:
            telemetry.record_usage("gemini", "model", status="provider_error")
        row = insert.call_args.args[0]
        self.assertIsNone(row["input_tokens"])
        self.assertIsNone(row["output_tokens"])
        self.assertIsNone(row["total_tokens"])
        self.assertFalse(row["tokens_estimated"])


if __name__ == "__main__":
    unittest.main()
