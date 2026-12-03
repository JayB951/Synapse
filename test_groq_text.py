import json
import os
import tempfile
import unittest
from unittest.mock import patch

import groq_text


class FakeResponse:
    status_code = 200
    text = ""

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [{"message": {"content": '{"title": "Teszt", "body": "Működik."}'}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        }


class GroqTextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.marker = groq_text.QUOTA_MARKER
        groq_text.QUOTA_MARKER = __import__("pathlib").Path(self.temp.name) / "quota.json"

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
        with self.assertRaisesRegex(RuntimeError, "Groq HTTP 429"):
            groq_text.generate_text("hello")
        self.assertTrue(groq_text.quota_exhausted())

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_key_fails_without_network_call(self):
        with self.assertRaisesRegex(RuntimeError, "GROQ_API_KEY"):
            groq_text.generate_text("hello")


if __name__ == "__main__":
    unittest.main()
