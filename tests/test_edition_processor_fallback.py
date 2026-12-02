import unittest
from unittest.mock import patch

import edition_processor


class FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class EditionProcessorCloudflareFallbackTests(unittest.TestCase):
    def test_gemini_503_uses_cloudflare_json_text_fallback(self):
        gemini_error = FakeResponse(503, text="temporarily unavailable")
        cloudflare_ok = FakeResponse(
            200,
            {
                "success": True,
                "result": {
                    "response": '{"title":"Teszt","summary":"Rövid összefoglaló","body":"Magyar szöveg."}'
                },
            },
        )
        with (
            patch.object(edition_processor, "GEMINI_API_KEY", "test-gemini-key"),
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-fallback"),
            patch.dict("os.environ", {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
            }),
            patch.object(
                edition_processor.requests,
                "post",
                side_effect=[gemini_error, gemini_error, cloudflare_ok],
            ) as post,
        ):
            result = edition_processor.call_gemini("Készíts JSON szerkesztett tartalmat.")

        self.assertIn('"title":"Teszt"', result)
        self.assertEqual(post.call_count, 3)
        self.assertIn("@cf/zai-org/glm-4.7-flash", post.call_args.args[0])

    def test_gemini_429_uses_cloudflare_json_text_fallback(self):
        gemini_quota_error = FakeResponse(429, text="RESOURCE_EXHAUSTED")
        cloudflare_ok = FakeResponse(
            200,
            {
                "success": True,
                "result": {
                    "response": '{"title":"Kvótateszt","summary":"Rövid összefoglaló","body":"Magyar tartalom."}'
                },
            },
        )
        with (
            patch.object(edition_processor, "GEMINI_API_KEY", "test-gemini-key"),
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-fallback"),
            patch.dict("os.environ", {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
            }),
            patch.object(
                edition_processor.requests,
                "post",
                side_effect=[gemini_quota_error, gemini_quota_error, cloudflare_ok],
            ) as post,
        ):
            result = edition_processor.call_gemini("Készíts JSON szerkesztett tartalmat.")

        self.assertIn('"title":"Kvótateszt"', result)
        self.assertEqual(post.call_count, 3)
        self.assertIn("@cf/zai-org/glm-4.7-flash", post.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
