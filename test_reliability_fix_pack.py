import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import edition_builder
from agora_gemini_engine import GeminiClient, GeminiError
from world_shards.ai_gateway import generate_cloudflare_text
from world_shards.provider_errors import is_cloudflare_daily_quota_exhausted


class FakeResponse:
    status_code = 200
    text = ""
    headers = {}

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload

    def raise_for_status(self):
        return None


class CloudflareQuotaClassificationTests(unittest.TestCase):
    def test_cloudflare_4006_is_daily_quota_even_with_http_200(self):
        payload = {"success": False, "errors": [{"code": 4006, "message": "daily free allocation exhausted"}]}
        self.assertTrue(is_cloudflare_daily_quota_exhausted(payload=payload))

    def test_cloudflare_daily_neuron_message_is_daily_quota(self):
        self.assertTrue(is_cloudflare_daily_quota_exhausted(detail="you have used up your daily free allocation of 10,000 neurons"))

    def test_transient_rate_limit_is_not_daily_quota(self):
        self.assertFalse(is_cloudflare_daily_quota_exhausted(detail="HTTP 429: rate limit exceeded; retry after 30 seconds"))

    @patch.dict(os.environ, {"CLOUDFLARE_ACCOUNT_ID": "account", "CLOUDFLARE_API_TOKEN": "token"})
    def test_shared_gateway_marks_http_200_4006_as_exhausted(self):
        response = FakeResponse({"success": False, "errors": [{"code": 4006, "message": "daily free allocation exhausted"}]})
        marker = Mock()
        with patch("world_shards.ai_gateway.requests.post", return_value=response), patch("world_shards.ai_gateway.record_usage"):
            with self.assertRaisesRegex(RuntimeError, "Cloudflare Workers AI fallback hiba"):
                generate_cloudflare_text("prompt", quota_marker=marker)
        marker.assert_called_once()

    @patch.dict(os.environ, {"CLOUDFLARE_ACCOUNT_ID": "account", "CLOUDFLARE_API_TOKEN": "token"})
    def test_shared_gateway_reads_4006_from_http_error_json(self):
        response = FakeResponse({"success": False, "errors": [{"code": 4006, "message": "allocation unavailable"}]})
        response.status_code = 400
        marker = Mock()
        with patch("world_shards.ai_gateway.requests.post", return_value=response), patch("world_shards.ai_gateway.record_usage"):
            with self.assertRaisesRegex(RuntimeError, "HTTP 400"):
                generate_cloudflare_text("prompt", quota_marker=marker)
        marker.assert_called_once()

    @patch.dict(os.environ, {
        "GEMINI_API_KEY": "gemini-test",
        "GROQ_API_KEY": "groq-test",
        "CLOUDFLARE_ACCOUNT_ID": "account-test",
        "CLOUDFLARE_API_TOKEN": "token-test",
    })
    def test_agora_marks_http_200_4006_as_exhausted(self):
        response = FakeResponse({"success": False, "errors": [{"code": 4006, "message": "daily free allocation exhausted"}]})
        client = GeminiClient(api_key="gemini-test", session=type("Session", (), {"post": lambda self, *args, **kwargs: response})())
        with patch("agora_gemini_engine.record_usage"), patch("agora_gemini_engine.mark_cloudflare_quota_exhausted") as marker:
            with self.assertRaises(GeminiError):
                client._generate_cloudflare_json("system", {"input": "test"})
        marker.assert_called_once()

    @patch.dict(os.environ, {
        "GEMINI_API_KEY": "",
        "GROQ_API_KEY": "groq-test",
        "CLOUDFLARE_ACCOUNT_ID": "account-test",
        "CLOUDFLARE_API_TOKEN": "token-test",
    })
    def test_agora_skips_cloudflare_after_daily_quota_marker(self):
        client = GeminiClient(api_key="")
        with patch("agora_gemini_engine.gemini_quota_exhausted", return_value=True):
            with patch("agora_gemini_engine.cloudflare_quota_exhausted", return_value=True):
                with patch.object(client, "_generate_cloudflare_json", side_effect=AssertionError("exhausted Cloudflare must be skipped")):
                    with patch.object(client, "_generate_groq_json", return_value={"provider": "groq"}) as groq:
                        result = client.generate_json("system", {"input": "test"}, {"type": "OBJECT"})
        self.assertEqual(result["provider"], "groq")
        groq.assert_called_once()


class PublishedEditionOutputTests(unittest.TestCase):
    def test_already_published_output_uses_a_real_line_ending(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-output.txt"
            with patch.dict(os.environ, {
                "EDITION_DATE": "2026-12-08",
                "GITHUB_OUTPUT": str(output),
            }), patch.object(edition_builder, "get_supabase_client", return_value=object()), patch.object(
                edition_builder, "get_existing_edition", return_value={"id": "edition-1", "status": "published"}
            ):
                edition_builder.main()
            self.assertEqual(
                output.read_text(encoding="utf-8").splitlines(),
                ["already_published=false", "already_published=true"],
            )


if __name__ == "__main__":
    unittest.main()

