import unittest
from unittest.mock import patch

from editorial_oracle_collector import fetch_taurus_horoscope, make_record
from edition_schedule import edition_manifest


class EditorialOracleCollectorTests(unittest.TestCase):
    def test_fetch_uses_free_daily_taurus_endpoint_and_referer(self):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"items": [{"category": "work", "text": "A calm day."}]}

        calls = []

        def fake_get(url, **kwargs):
            calls.append((url, kwargs))
            return Response()

        with patch.dict("os.environ", {"SIGASTRA_REFERER": "https://example.test/"}):
            payload = fetch_taurus_horoscope(http_get=fake_get)

        self.assertIn("items", payload)
        self.assertEqual(calls[0][1]["params"], {"lang": "en", "sign": "taurus", "full": "1"})
        self.assertEqual(calls[0][1]["headers"]["Referer"], "https://example.test/")

    def test_default_referer_uses_world_shards_pages_origin(self):
        class Response:
            def raise_for_status(self):
                return None
            def json(self):
                return {"items": [{"text": "Daily forecast"}]}
        calls = []
        def fake_get(url, **kwargs):
            calls.append(kwargs)
            return Response()
        with patch.dict("os.environ", {}, clear=True):
            fetch_taurus_horoscope(http_get=fake_get)
        self.assertEqual(calls[0]["headers"]["Referer"], "https://jayb951.github.io/Synapse/")

    def test_record_is_date_scoped_and_uses_dedicated_section(self):
        manifest = edition_manifest("2026-12-09")
        record = make_record(manifest, {"items": [{"text": "Daily forecast"}]})
        self.assertEqual(record["section_code"], "editorial_oracle")
        self.assertEqual(record["metadata"]["edition_date"], "2026-12-09")
        self.assertEqual(record["metadata"]["zodiac_sign"], "taurus")
        self.assertEqual(record["source_language"], "en")


if __name__ == "__main__":
    unittest.main()
