import unittest

from agora_gemini_engine import GeminiError
from agora_news_selection import select_hungarian_news_event, select_international_news_event


class FakeClient:
    def __init__(self, result):
        self.result = result
    def generate_json(self, system, payload, schema):
        return self.result


HUNGARIAN = {
    "event_id": "hu-event-1",
    "scope": "hungary",
    "representative_title": "Országos jelentőségű intézményi döntés",
    "independent_source_count": 3,
    "articles": [{"source_name": "Hírforrás", "url": "https://example.com/news"}],
}
INTERNATIONAL = {
    "event_id": "world-event-1",
    "scope": "international",
    "representative_title": "Nemzetközi jelentőségű tudományos eredmény",
    "independent_source_count": 2,
    "articles": [{"source_name": "Science source", "url": "https://example.com/science"}],
}


class AgoraNewsSelectionRecoveryTests(unittest.TestCase):
    def test_hungarian_selection_survives_non_list_exclusions(self):
        result = {
            "selected_event_id": "hu-event-1",
            "internal_rationale": "Országos közérdekű és több forrás által megerősített fejlemény.",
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
