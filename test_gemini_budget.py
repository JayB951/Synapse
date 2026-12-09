import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import gemini_budget
from world_shards import ai_gateway


class GeminiBudgetTests(unittest.TestCase):
    def test_marker_is_active_for_current_budapest_date(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                gemini_budget.mark_quota_exhausted("HTTP 429")
                self.assertTrue(gemini_budget.quota_exhausted())
                payload = json.loads(marker.read_text(encoding="utf-8"))
                self.assertEqual(payload["date"], datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat())
                self.assertTrue(payload["exhausted"])

    def test_previous_day_marker_does_not_disable_gemini(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            marker.write_text(json.dumps({
                "date": "2000-01-01", "exhausted": True, "reason": "old quota"
            }), encoding="utf-8")
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                self.assertFalse(gemini_budget.quota_exhausted())

    def test_legacy_undated_marker_does_not_disable_gemini_forever(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.txt"
            marker.write_text("Gemini quota exhausted", encoding="utf-8")
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                self.assertFalse(gemini_budget.quota_exhausted())


class Gemini429FailoverTests(unittest.TestCase):
    @patch("world_shards.ai_gateway.record_usage")
    @patch("world_shards.ai_gateway.requests.post")
    def test_any_gemini_429_marks_daily_breaker_and_records_status(self, post, record_usage):
        response = post.return_value
        response.status_code = 429
        response.text = '{"error":{"message":"Too many requests"}}'
        marker = unittest.mock.Mock()

        with self.assertRaises(RuntimeError):
            ai_gateway.generate_gemini_text(
                "test prompt",
                api_key="test-key",
                model_name="gemini-test",
                quota_marker=marker,
            )

        marker.assert_called_once()
        self.assertIn("HTTP 429", marker.call_args.args[0])
        record_usage.assert_called_once()
        self.assertEqual(record_usage.call_args.kwargs["metadata"]["http_status"], 429)
        self.assertTrue(record_usage.call_args.kwargs["metadata"]["quota_or_rate_limit"])


if __name__ == "__main__":
    unittest.main()
