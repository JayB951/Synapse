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

    @patch.dict(os.environ, {"WS_GEMINI_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"agora_hungary":200})
    def test_agora_can_use_the_shared_pool(self, usage):
        state=provider_budget_status("gemini","agora_hungary")
        self.assertEqual(state["remaining"],800)
        self.assertEqual(state["bucket_used"],200)

    @patch.dict(os.environ, {"WS_GROQ_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={})
    def test_general_can_borrow_unused_pool_except_priority_floors(self, usage):
        state=provider_budget_status("groq","fundamentals")
        self.assertEqual(state["remaining"],770)
        self.assertEqual(state["protected_reserve_remaining"],230)

    @patch.dict(os.environ, {"WS_GROQ_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"fundamentals":600})
    def test_general_can_borrow_after_its_base_share_is_used(self, usage):
        state=provider_budget_status("groq","fundamentals")
        self.assertEqual(state["remaining"],170)
        self.assertEqual(state["used"],600)

    @patch.dict(os.environ, {"WS_GROQ_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"fundamentals":770})
    def test_general_cannot_consume_protected_priority_floors(self, usage):
        state=provider_budget_status("groq","fundamentals")
        self.assertEqual(state["remaining"],0)
        self.assertFalse(state["allowed"])

    @patch.dict(os.environ, {"WS_GEMINI_DAILY_TOKEN_BUDGET":"1000"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"agora_hungary":850})
    def test_agora_can_use_its_protected_reserve(self, usage):
        state=provider_budget_status("gemini","agora_world")
        self.assertEqual(state["remaining"],150)
        self.assertTrue(state["allowed"])

    @patch.dict(os.environ, {"WS_GROQ_DAILY_TOKEN_BUDGET":"200"}, clear=True)
    @patch("world_shards.quota_policy.daily_usage_by_section", return_value={"research_frontier":200})
    def test_exhausted_total_provider_budget_blocks_provider(self, usage):
        state=provider_budget_status("groq","research_frontier")
        self.assertEqual(state["remaining"],0)
        self.assertFalse(state["allowed"])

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
