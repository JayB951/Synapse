import unittest

from agora_gemini_engine import GeminiError
from agora_news_selection import select_hungarian_news_event, select_international_news_event


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.last_payload = None
    def generate_json(self, system, payload, schema):
        self.last_payload = payload
        return self.result


HUNGARIAN = {
    "event_id": "hu-event-1",
    "scope": "hungary",
    "representative_title": "Országos jelentőségű intézményi döntés",
    "articles": [{"source_name": "Hírforrás", "url": "https://example.com/news"}],
}
INTERNATIONAL = {
    "event_id": "world-event-1",
    "scope": "international",
    "representative_title": "Nemzetközi jelentőségű tudományos eredmény",
    "articles": [{"source_name": "Science source", "url": "https://example.com/science"}],
}


class AgoraNewsSelectionRecoveryTests(unittest.TestCase):
    def test_selector_receives_only_one_verified_source_article(self):
        result = {
            "selected_event_id": "hu-event-1",
            "internal_rationale": "A hír közérdekű és egy eredeti cikkforrással ellenőrizhető.",
            "excluded_candidates": [],
        }
        candidate = dict(HUNGARIAN)
        candidate["articles"] = [
            {"source_name": "Publisher A", "source_code": "publisher_a",
             "url": "https://publisher-a.example/story", "title": "Elsődleges hír",
             "published_at": "2026-12-08T05:00:00Z"},
            {"source_name": "Publisher B", "source_code": "publisher_b",
             "url": "https://publisher-b.example/story", "title": "Második hír",
             "published_at": "2026-12-08T04:00:00Z"},
        ]
        client = FakeClient(result)
        select_hungarian_news_event([candidate], client)
        articles = client.last_payload["candidates"][0]["articles"]
        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0]["url"], "https://publisher-a.example/story")

    def test_hungarian_selection_survives_non_list_exclusions(self):
        result = {
            "selected_event_id": "hu-event-1",
            "internal_rationale": "Országos közérdekű és egy eredeti cikkforrással ellenőrizhető fejlemény.",
            "excluded_candidates": "malformed model output",
        }
        selected = select_hungarian_news_event([HUNGARIAN], FakeClient(result))
        self.assertEqual(selected["selected_event_id"], "hu-event-1")
        self.assertEqual(selected["excluded_candidates"], [])
        self.assertEqual(selected["status"], "selected")

    def test_international_selection_filters_invalid_exclusion_entries(self):
        result = {
            "selected_event_id": "world-event-1",
            "internal_rationale": "Jelentős, ellenőrizhető nemzetközi fejlemény.",
            "excluded_candidates": [
                None,
                {"event_id": "unknown-event", "reason": "not in candidate list"},
                {"event_id": "world-event-1", "reason": "duplicate"},
                {"event_id": "world-event-1", "reason": ""},
            ],
        }
        selected = select_international_news_event([INTERNATIONAL], FakeClient(result))
        self.assertEqual(selected["selected_event_id"], "world-event-1")
        self.assertEqual(selected["excluded_candidates"], [{"event_id": "world-event-1", "reason": "duplicate"}])

    def test_invalid_selected_event_id_is_still_rejected(self):
        result = {
            "selected_event_id": "not-in-list",
            "internal_rationale": "Invalid selection.",
            "excluded_candidates": [],
        }
        with self.assertRaises(GeminiError):
            select_hungarian_news_event([HUNGARIAN], FakeClient(result))


if __name__ == "__main__":
    unittest.main()
