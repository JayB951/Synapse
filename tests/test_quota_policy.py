import os
import unittest
from unittest.mock import patch

from world_shards.quota_policy import configured_budget, provider_budget_status


class QuotaPolicyTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_unconfigured_budget_defers_to_vendor_native_limits(self):
        state=provider_budget_status("gemini","agora_hungary")
        self.assertFalse(state["configured"])
        self.assertTrue(state["allowed"])
        self.assertIsNone(state["remaining"])

    @patch.dict(os.environ, {
        "WS_GEMINI_DAILY_TOKEN_BUDGET":"1000",
        "WS_AGORA_DAILY_TOKEN_SHARE":"0.5",
        "WS_RESEARCH_DAILY_TOKEN_SHARE":"0.25",
    }, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"agora_hungary":420,"agora_world":0})
    def test_agora_has_a_reserved_daily_share(self, usage):
        state=provider_budget_status("gemini","agora_hungary")
        self.assertTrue(state["configured"])
        self.assertEqual(state["section_budget"],500)
        self.assertEqual(state["remaining"],80)
        self.assertTrue(state["allowed"])

    @patch.dict(os.environ, {
        "WS_GEMINI_DAILY_TOKEN_BUDGET":"1000",
        "WS_AGORA_DAILY_TOKEN_SHARE":"0.5",
        "WS_RESEARCH_DAILY_TOKEN_SHARE":"0.25",
    }, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"agora_hungary":450})
    def test_budget_guard_requires_full_estimated_request_headroom(self, usage):
        state=provider_budget_status("gemini","agora_hungary",minimum_required=100)
        self.assertFalse(state["allowed"])
        self.assertEqual(state["remaining"],50)

    @patch.dict(os.environ, {"WS_GROQ_DAILY_TOKEN_BUDGET":"200"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"research_frontier":200})
    def test_exhausted_research_share_blocks_provider(self, usage):
        state=provider_budget_status("groq","research_frontier")
        self.assertFalse(state["allowed"])
        self.assertEqual(state["remaining"],0)

    @patch.dict(os.environ, {"WS_CLOUDFLARE_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", side_effect=RuntimeError("telemetry unavailable"))
    def test_budget_guard_fails_closed_when_usage_cannot_be_checked(self, usage):
        state=provider_budget_status("cloudflare","fundamentals")
        self.assertFalse(state["allowed"])
        self.assertIsNone(state["used"])

    @patch.dict(os.environ, {"WS_GEMINI_DAILY_TOKEN_BUDGET":"-1"}, clear=True)
    def test_negative_budget_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            configured_budget("gemini")

    @patch.dict(os.environ, {"WS_GEMINI_DAILY_TOKEN_BUDGET":"not-a-number"}, clear=True)
    def test_invalid_budget_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            configured_budget("gemini")


if __name__ == "__main__":
    unittest.main()
