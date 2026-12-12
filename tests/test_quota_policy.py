import os
import unittest
from unittest.mock import patch

from world_shards.quota_policy import configured_budget, provider_budget_status


class QuotaPolicyTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_unconfigured_budget_defers_to_vendor_native_limits(self):
        state=provider_budget_status("gemini")
        self.assertFalse(state["configured"])
        self.assertTrue(state["allowed"])
        self.assertIsNone(state["remaining"])

    @patch.dict(os.environ, {"WS_GEMINI_DAILY_TOKEN_BUDGET":"500"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage", return_value=420)
    def test_configured_budget_reports_remaining_tokens(self, usage):
        state=provider_budget_status("gemini")
        self.assertTrue(state["configured"])
        self.assertEqual(state["remaining"],80)
        self.assertTrue(state["allowed"])

    @patch.dict(os.environ, {"WS_GROQ_DAILY_TOKEN_BUDGET":"200"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage", return_value=200)
    def test_exhausted_budget_blocks_provider(self, usage):
        state=provider_budget_status("groq")
        self.assertFalse(state["allowed"])
        self.assertEqual(state["remaining"],0)

    @patch.dict(os.environ, {"WS_CLOUDFLARE_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage", side_effect=RuntimeError("telemetry unavailable"))
    def test_budget_guard_fails_closed_when_usage_cannot_be_checked(self, usage):
        state=provider_budget_status("cloudflare")
        self.assertFalse(state["allowed"])
        self.assertIsNone(state["used"])

    @patch.dict(os.environ, {"WS_GEMINI_DAILY_TOKEN_BUDGET":"not-a-number"}, clear=True)
    def test_invalid_budget_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            configured_budget("gemini")


if __name__ == "__main__":
    unittest.main()
