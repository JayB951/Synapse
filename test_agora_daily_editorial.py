import unittest
from unittest.mock import patch

from agora_daily_editorial import (
    _deterministic_event_allowed, _deterministic_news_event,
    build_editorial_output,
)
from agora_historical_figures_testdata import CATALOG


class DeterministicRSSSelectionTests(unittest.TestCase):
    def test_prefers_source_coverage_and_preferred_hungarian_sources(self):
        events = [
            {"event_id": "weak", "scope": "hungary", "latest_published_at": "2026-12-04T09:00:00Z",
             "articles": [{"source_code": "other", "url": "https://one.example/a", "summary": "brief"}]},
            {"event_id": "strong", "scope": "hungary", "latest_published_at": "2026-12-04T08:00:00Z",
             "articles": [
                 {"source_code": "ot", "url": "https://ot.hu/a", "summary": "A detailed report with context."},
                 {"source_code": "hirtv", "url": "https://hirtv.hu/a", "summary": "Independent reporting and context."},
             ]},
        ]
        self.assertEqual(_deterministic_news_event(events, "hungary")["event_id"], "strong")

    def test_international_excludes_sport_and_hungary_only_topics(self):
        sport = {"event_id": "sport", "scope": "international", "articles": [
            {"source_code": "wire", "url": "https://wire.example/a", "title": "Football match result"}]}
        world = {"event_id": "world", "scope": "international", "articles": [
            {"source_code": "wire", "url": "https://wire.example/b", "title": "Global energy policy"}]}
        self.assertFalse(_deterministic_event_allowed(sport, "international"))
        self.assertTrue(_deterministic_event_allowed(world, "international"))

    def test_hungarian_agora_excludes_routine_local_transport_notices(self):
        event = {"event_id": "tram", "scope": "hungary",
                 "representative_title": "Keddtől ismét teljes vonalon jár a 6-os villamos",
                 "articles": [{"source_code": "telex", "url": "https://telex.hu/belfold/2026/12/07/bk-6-os-villamos-felujitas"}]}
        self.assertFalse(_deterministic_event_allowed(event, "hungary"))

    def test_recent_event_is_excluded(self):
        event = {"event_id": "old", "scope": "hungary", "articles": [
            {"source_code": "ot", "url": "https://ot.hu/a"}]}
        self.assertFalse(_deterministic_event_allowed(event, "hungary", [{"event_id": "old"}]))

    def test_build_uses_deterministic_news_and_person_selection(self):
        pipeline = {"groups": [
            {"event_id": "hu", "scope": "hungary", "representative_title": "Magyar intézményi döntés",
             "articles": [{"source_code": "ot", "url": "https://ot.hu/hu", "summary": "Közérdekű döntés."}]},
            {"event_id": "world", "scope": "international", "representative_title": "Global climate agreement",
             "articles": [{"source_code": "wire", "url": "https://wire.example/world", "summary": "Global agreement."}]},
        ]}
        pairs = [
            {"event_id": "hu", "selected_count": 2, "figures": [
                {"figure_id": "hu1", "name": "Első"}, {"figure_id": "hu2", "name": "Második"}]},
            {"event_id": "world", "selected_count": 2, "figures": [
                {"figure_id": "w1", "name": "Harmadik"}, {"figure_id": "w2", "name": "Negyedik"}]},
        ]
        package = {"status": "generated", "figure_count": 2, "commentary_count": 2,
                   "debate_count": 1, "briefs": [
                       {"figure_id": "hu1", "position": "Első vélemény"},
                       {"figure_id": "hu2", "position": "Második vélemény"}], "verdict": "Vita"}
        with patch("agora_daily_editorial.gemini_select_historical_figures", side_effect=pairs), \
             patch("agora_daily_editorial.build_gemini_commentary_package", return_value=package):
            result = build_editorial_output(pipeline, CATALOG, gemini_client=object())
        daily = result["daily_editorial"]
        self.assertEqual(daily["hungary"]["news_selection"]["selection_method"],
                         "deterministic_rss_source_freshness_and_relevance")
        self.assertEqual(daily["international"]["historical_selection"]["event_id"], "world")
        self.assertEqual(result["quality_gates"]["ai_relevance_gate"], False)


if __name__ == "__main__":
    unittest.main()
