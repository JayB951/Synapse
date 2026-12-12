import unittest

from ai_usage_telemetry import _redact_sensitive_error


class AiUsageTelemetryRedactionTests(unittest.TestCase):
    def test_url_query_api_key_is_redacted(self):
        value = "503 for https://example.test/generateContent?key=secret-key-123&other=ok"
        cleaned = _redact_sensitive_error(value)
        self.assertNotIn("secret-key-123", cleaned)
        self.assertIn("key=[REDACTED]", cleaned)
        self.assertIn("&other=ok", cleaned)

    def test_google_api_key_header_is_redacted(self):
        value = "x-goog-api-key: secret-header-value"
        cleaned = _redact_sensitive_error(value)
        self.assertNotIn("secret-header-value", cleaned)
        self.assertEqual(cleaned, "x-goog-api-key: [REDACTED]")

    def test_google_api_key_literal_is_redacted(self):
        value = "failed request with AIza123456789012345678901234567890"
        cleaned = _redact_sensitive_error(value)
        self.assertNotIn("AIza123456789012345678901234567890", cleaned)
        self.assertIn("[REDACTED]", cleaned)


if __name__ == "__main__":
    unittest.main()
