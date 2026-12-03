import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import groq_text


class FakeResponse:
    status_code = 200
    text = ""
    headers = {}

    def json(self):
        return {
            "choices": [{"message": {"content": '{"title": "Teszt", "body": "Működik."}'}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        }


class GroqTextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.marker = groq_text.QUOTA_MARKER
        groq_text.QUOTA_MARKER = Path(self.temp.name) / "quota.json"

    def tearDown(self):
        groq_text.QUOTA_MARKER = self.marker
        self.temp.cleanup()

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key", "GROQ_MODEL": "openai/gpt-oss-120b"})
    @patch("groq_text.requests.post", return_value=FakeResponse())
    def test_generate_json_uses_openai_compatible_chat_api(self, post):
        result = groq_text.generate_json("Írj JSON-t.")
        self.assertEqual(result["title"], "Teszt")
        args, kwargs = post.call_args
        self.assertEqual(args[0], groq_text.API_URL)
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(kwargs["json"]["model"], "openai/gpt-oss-120b")
        self.assertEqual(kwargs["json"]["response_format"], {"type": "json_object"})

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key", "GROQ_MODEL": "gpt-oss-120b"})
    @patch("groq_text.requests.post", return_value=FakeResponse())
    def test_unqualified_gpt_oss_model_is_normalized(self, post):
        groq_text.generate_text("hello")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "openai/gpt-oss-120b")

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("groq_text.requests.post")
    def test_daily_quota_429_is_persisted(self, post):
        class RateLimited(FakeResponse):
            status_code = 429
            text = "Rate limit reached: tokens per day quota exceeded"

        post.return_value = RateLimited()
        with self.assertRaisesRegex(RuntimeError, "Groq napi kvótakorlát"):
            groq_text.generate_text("hello")
        self.assertTrue(groq_text.quota_exhausted())

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("groq_text.time.sleep")
    @patch("groq_text.requests.post")
    def test_tpm_429_waits_and_retries_without_daily_marker(self, post, sleep):
        class RateLimited(FakeResponse):
            status_code = 429
            text = "Rate limit reached on tokens per minute (TPM). Try again in 2.0s."

        post.side_effect = [RateLimited(), FakeResponse()]
        result = groq_text.generate_text("hello")
        self.assertIn("Teszt", result)
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(2.5)
        self.assertFalse(groq_text.quota_exhausted())

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("groq_text.requests.post", return_value=FakeResponse())
    def test_groq_completion_limit_is_capped(self, post):
        groq_text.generate_text("hello", max_tokens=4096)
        self.assertEqual(
            post.call_args.kwargs["json"]["max_completion_tokens"],
            groq_text.GROQ_MAX_COMPLETION_TOKENS,
        )
        self.assertEqual(
            post.call_args.kwargs["json"]["reasoning_effort"],
            "low",
        )

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("groq_text.requests.post")
    def test_empty_completion_reports_finish_reason(self, post):
        class EmptyResponse(FakeResponse):
            def json(self):
                return {
                    "choices": [{
                        "message": {"content": None},
                        "finish_reason": "length",
                    }],
                    "usage": {"completion_tokens": 1800},
                }

        post.return_value = EmptyResponse()
        with self.assertRaisesRegex(RuntimeError, "finish_reason=length"):
            groq_text.generate_text("Írj rövid JSON-t.")

    def test_legacy_false_tpm_marker_does_not_block_today(self):
        groq_text.QUOTA_MARKER.write_text(
            json.dumps({
                "date": groq_text.datetime.now(groq_text.TZ).date().isoformat(),
                "detail": "Rate limit reached on tokens per minute (TPM)",
            }),
            encoding="utf-8",
        )
        self.assertFalse(groq_text.quota_exhausted())

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_key_fails_without_network_call(self):
        with self.assertRaisesRegex(RuntimeError, "GROQ_API_KEY"):
            groq_text.generate_text("hello")


if __name__ == "__main__":
    unittest.main()
