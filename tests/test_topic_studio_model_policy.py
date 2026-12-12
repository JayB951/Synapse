import unittest
from unittest.mock import patch

from world_shards.model_policy import provider_order_for_section


class ModelPolicyTests(unittest.TestCase):
    def test_agora_prioritizes_stronger_groq_before_cloudflare_after_gemini(self):
        self.assertEqual(
            provider_order_for_section("agora_hungary"),
            ("gemini_primary", "gemini_secondary", "groq", "cloudflare"),
        )

    def test_other_sections_keep_gemini_then_cloudflare_then_groq(self):
        self.assertEqual(
            provider_order_for_section("research_frontier"),
            ("gemini_primary", "gemini_secondary", "cloudflare", "groq"),
        )

    def test_environment_can_override_order_but_not_add_unknown_or_paid_provider(self):
        with patch.dict("os.environ", {"WS_AGORA_PROVIDER_ORDER": "groq,gemini_primary"}):
            self.assertEqual(
                provider_order_for_section("agora_world"),
                ("groq", "gemini_primary", "gemini_secondary", "cloudflare"),
            )
        with patch.dict("os.environ", {"WS_AGORA_PROVIDER_ORDER": "paid-model"}):
            with self.assertRaises(ValueError):
                provider_order_for_section("agora_world")


if __name__ == "__main__":
    unittest.main()
