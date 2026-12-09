import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import gemini_budget
import record_ai_quota_status
from world_shards import ai_gateway


class GeminiBudgetTests(unittest.TestCase):
    def test_marker_is_active_for_current_budapest_date(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                gemini_budget.mark_http_429("429 quota exceeded per day limit")
                self.assertTrue(gemini_budget.quota_exhausted())
                payload = json.loads(marker.read_text(encoding="utf-8"))
                self.assertEqual(payload["date"], datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat())
                self.assertTrue(payload["exhausted"])

    def test_generic_429_blocks_gemini_without_claiming_daily_quota_exhaustion(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                gemini_budget.mark_http_429("HTTP 429: quota exceeded for requests per minute")
                self.assertTrue(gemini_budget.gemini_unavailable())
                self.assertFalse(gemini_budget.quota_exhausted())
                payload = json.loads(marker.read_text(encoding="utf-8"))
                self.assertEqual(payload["category"], "rate_limited")
                self.assertFalse(payload["exhausted"])

    def test_daily_quota_429_is_classified_as_exhausted(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                gemini_budget.mark_http_429("HTTP 429: free_tier_requests quota exceeded per day limit")
                self.assertTrue(gemini_budget.gemini_unavailable())
                self.assertTrue(gemini_budget.quota_exhausted())

    def test_previous_day_marker_does_not_disable_gemini(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            marker.write_text(json.dumps({
                "date": "2000-01-01", "exhausted": True, "reason": "old quota"
            }), encoding="utf-8")
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                self.assertFalse(gemini_budget.quota_exhausted())

    def test_quota_status_writer_does_not_mislabel_rate_limit_as_daily_quota(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.json"
            with patch.dict(os.environ, {"WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker)}):
                gemini_budget.mark_http_429("HTTP 429: quota exceeded for requests per minute")
                with patch.dict(os.environ, {
                    "SUPABASE_URL": "https://example.supabase.co",
                    "SUPABASE_SECRET_KEY": "test-key",
                }), patch("record_ai_quota_status.requests.get") as get, \
                     patch("record_ai_quota_status.requests.post") as post:
                    get.return_value.ok = True
                    get.return_value.json.return_value = []
                    post.return_value.ok = True
                    record_ai_quota_status.main()
            payload = post.call_args.kwargs["json"]
            self.assertFalse(payload["gemini_exhausted"])
            self.assertTrue(payload["details"]["gemini_blocked"])
            self.assertFalse(payload["details"]["gemini_exhausted"])
            self.assertIn("quota exceeded", payload["details"]["gemini"])

    def test_quota_status_writer_ignores_legacy_undated_gemini_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "quota.txt"
            marker.write_text("Gemini quota exhausted", encoding="utf-8")
            env = {
                "WORLD_SHARDS_GEMINI_QUOTA_FLAG": str(marker),
                "SUPABASE_URL": "https://example.supabase.co",
                "SUPABASE_SECRET_KEY": "test-key",
            }
            with patch.dict(os.environ, env), \
                 patch("record_ai_quota_status.requests.get") as get, \
                 patch("record_ai_quota_status.requests.post") as post:
                get.return_value.ok = True
                get.return_value.json.return_value = []
                post.return_value.ok = True
                record_ai_quota_status.main()
            self.assertFalse(post.call_args.kwargs["json"]["gemini_exhausted"])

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
        marker = Mock()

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
