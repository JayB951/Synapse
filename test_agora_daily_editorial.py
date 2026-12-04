import unittest

from agora_daily_editorial import _best_available_event, _has_source_url, _preferred_source_event, build_editorial_output
from agora_historical_figures_testdata import CATALOG


class IndependentCoverageTests(unittest.TestCase):
    def test_accepts_one_verified_article_url(self):
        event = {"articles": [
            {"source_code": "a", "url": "https://a.example/story"},
            {"source_code": "b", "url": "http://b.example/story"},
        ]}
        self.assertTrue(_has_source_url(event))

    def test_multiple_publishers_remain_a_valid_quality_signal(self):
        event = {"articles": [
            {"source_code": "a", "url": "https://wire.example/story"},
            {"source_code": "b", "url": "https://wire.example/story"},
        ]}
        self.assertTrue(_has_source_url(event))

    def test_one_publisher_with_one_url_is_accepted(self):
        event = {"articles": [
            {"source_code": "a", "url": "https://wire.example/story"},
        ]}
        self.assertTrue(_has_source_url(event))

    def test_missing_article_url_is_rejected(self):
        event = {"articles": [
            {"source_code": "a", "title": "Cikk URL nélkül"},
        ]}
        self.assertFalse(_has_source_url(event))


class PreferredSourceFallbackTests(unittest.TestCase):
    def test_selects_first_ot_rss_item_even_when_it_is_not_the_highest_ranked_event(self):
        groups = [
            {"event_id": "ot-second", "scope": "hungary", "articles": [
                {"source_code": "ot", "feed_position": 1, "url": "https://ot.hu/second"}]},
            {"event_id": "ot-first", "scope": "hungary", "articles": [
                {"source_code": "ot", "feed_position": 0, "url": "https://ot.hu/first"}]},
        ]
        selected = _preferred_source_event(groups, "hungary", "ot")
        self.assertEqual(selected["event_id"], "ot-first")

    def test_selects_first_bbc_world_rss_item(self):
        groups = [
            {"event_id": "bbc-later", "scope": "international", "articles": [
                {"source_code": "bbc_world", "feed_position": 4, "url": "https://bbc.com/later"}]},
            {"event_id": "bbc-first", "scope": "international", "articles": [
                {"source_code": "bbc_world", "feed_position": 0, "url": "https://bbc.com/first"}]},
        ]
        selected = _preferred_source_event(groups, "international", "bbc_world")
        self.assertEqual(selected["event_id"], "bbc-first")

    def test_best_available_fallback_prefers_broader_source_coverage(self):
        events = [
            {"event_id": "single", "scope": "international", "latest_published_at": "2026-12-04T08:00:00Z",
             "articles": [{"source_code": "one", "url": "https://one.example/story", "summary": "A short summary."}]},
            {"event_id": "multi", "scope": "international", "latest_published_at": "2026-12-04T07:00:00Z",
             "articles": [
                 {"source_code": "one", "url": "https://one.example/story", "summary": "A detailed report with important facts."},
                 {"source_code": "two", "url": "https://two.example/story", "summary": "Independent corroborating coverage."},
             ]},
        ]
        selected = _best_available_event(events, "international")
        self.assertEqual(selected["event_id"], "multi")

    def test_ignores_preferred_source_records_without_real_article_urls(self):
        groups = [{"event_id": "bad", "scope": "hungary", "articles": [
            {"source_code": "ot", "feed_position": 0, "url": "not-a-url"}]}]
        self.assertIsNone(_preferred_source_event(groups, "hungary", "ot"))


class DailyEditorialIntegrationTests(unittest.TestCase):
    def test_builds_two_scoped_outputs_and_commentary_briefs(self):
        pipeline = {
            "pipeline": "AGORA_PIPELINE_M2.4",
            "generated_at": "2026-11-26T12:00:00+00:00",
            "groups": [
                {"event_id": "hu1", "scope": "hungary",
                 "representative_title": "Vita az alkotmányos hatalommegosztásról",
                 "articles": [{"summary": "A jogállam és a hatalmi ágak ellenőrzése."}]},
                {"event_id": "int1", "scope": "international",
                 "representative_title": "Infláció és munkanélküliség nő",
                 "articles": [{"summary": "A gazdasági visszaesés és a költségvetési válasz."}]}
            ],
            "daily_selection": {
                "hungary": {"event_id": "hu1"},
                "international": {"event_id": "int1"}
            }
        }
        result = build_editorial_output(pipeline, CATALOG)
        self.assertIn("hungary", result["daily_editorial"])
        self.assertIn("international", result["daily_editorial"])
        self.assertGreater(result["daily_editorial"]["hungary"]["historical_selection"]["selected_count"], 0)
        self.assertGreater(result["daily_editorial"]["international"]["historical_selection"]["selected_count"], 0)
        self.assertFalse(result["quality_gates"]["publishing_performed"])

    def test_missing_event_does_not_invent_person_or_brief(self):
        pipeline = {"daily_selection": {"hungary": {"event_id": None},
                                        "international": {"event_id": None}}}
        result = build_editorial_output(pipeline, CATALOG)
        self.assertEqual(result["daily_editorial"]["hungary"]["status"], "no_event_selected")
        self.assertIsNone(result["daily_editorial"]["hungary"]["commentary_package"])


class PreferredSourceFallbackPriorityTests(unittest.TestCase):
    def test_normal_ai_editorial_selection_is_not_overridden_by_ot_or_bbc(self):
        from unittest.mock import patch

        pipeline = {
            "groups": [
                {"event_id": "ot-emergency", "scope": "hungary", "articles": [
                    {"source_code": "ot", "feed_position": 0, "url": "https://ot.hu/first"}]},
                {"event_id": "hu-editorial", "scope": "hungary", "articles": [
                    {"source_code": "other", "url": "https://example.com/hu"}]},
                {"event_id": "bbc-emergency", "scope": "international", "articles": [
                    {"source_code": "bbc_world", "feed_position": 0, "url": "https://bbc.com/first"}]},
                {"event_id": "world-editorial", "scope": "international", "articles": [
                    {"source_code": "other", "url": "https://example.com/world"}]},
            ],
            "daily_selection": {
                "hungary": {"event_id": "hu-editorial"},
                "international": {"event_id": "world-editorial"},
            },
            "shortlists": {
                "hungary": {"events": []},
                "international": {"events": []},
            },
        }
        client = object()
        figures_by_scope = [
            {"event_id": "hu-editorial", "figures": [{"figure_id": "hu-figure-one"}, {"figure_id": "hu-figure-two"}]},
            {"event_id": "world-editorial", "figures": [{"figure_id": "world-figure-one"}, {"figure_id": "world-figure-two"}]},
        ]
        package = {"status": "generated", "briefs": []}
        with patch("agora_daily_editorial.select_hungarian_news_event",
                   return_value={"selected_event_id": "hu-editorial", "status": "selected"}), \
             patch("agora_daily_editorial.select_international_news_event",
                   return_value={"selected_event_id": "world-editorial", "status": "selected"}), \
             patch("agora_daily_editorial.gemini_select_historical_figures",
                   side_effect=figures_by_scope), \
             patch("agora_daily_editorial.build_gemini_commentary_package",
                   return_value=package):
            result = build_editorial_output(pipeline, CATALOG, gemini_client=client)

        daily = result["daily_editorial"]
        self.assertEqual(daily["hungary"]["historical_selection"]["event_id"], "hu-editorial")
        self.assertEqual(daily["international"]["historical_selection"]["event_id"], "world-editorial")
        self.assertNotEqual(
            daily["hungary"]["news_selection"].get("selection_method"),
            "preferred_source_first_feed_item",
        )
        self.assertNotEqual(
            daily["international"]["news_selection"].get("selection_method"),
            "preferred_source_first_feed_item",
        )

    def test_ot_and_bbc_are_used_only_when_normal_selection_has_no_result(self):
        from unittest.mock import patch

        pipeline = {
            "groups": [
                {"event_id": "ot-emergency", "scope": "hungary", "articles": [
                    {"source_code": "ot", "feed_position": 0, "url": "https://ot.hu/first"}]},
                {"event_id": "bbc-emergency", "scope": "international", "articles": [
                    {"source_code": "bbc_world", "feed_position": 0, "url": "https://bbc.com/first"}]},
            ],
            "daily_selection": {
                "hungary": {"event_id": None},
                "international": {"event_id": None},
            },
            "shortlists": {
                "hungary": {"events": []},
                "international": {"events": []},
            },
        }
        figures_by_scope = [
            {"event_id": "ot-emergency", "figures": [{"figure_id": "hu-figure-one"}, {"figure_id": "hu-figure-two"}]},
            {"event_id": "bbc-emergency", "figures": [{"figure_id": "world-figure-one"}, {"figure_id": "world-figure-two"}]},
        ]
        with patch("agora_daily_editorial.select_hungarian_news_event",
                   return_value={"selected_event_id": "", "status": "no_selection"}), \
             patch("agora_daily_editorial.select_international_news_event",
                   return_value={"selected_event_id": "", "status": "no_selection"}), \
             patch("agora_daily_editorial.gemini_select_historical_figures",
                   side_effect=figures_by_scope), \
             patch("agora_daily_editorial.build_gemini_commentary_package",
                   return_value={"status": "generated", "briefs": []}):
            result = build_editorial_output(pipeline, CATALOG, gemini_client=object())

        daily = result["daily_editorial"]
        self.assertEqual(daily["hungary"]["news_selection"]["preferred_source"], "ot")
        self.assertEqual(daily["international"]["news_selection"]["preferred_source"], "bbc_world")
        self.assertEqual(
            daily["hungary"]["news_selection"]["selection_method"],
            "preferred_source_first_feed_item",
        )
        self.assertEqual(
            daily["international"]["news_selection"]["selection_method"],
            "preferred_source_first_feed_item",
        )



class EmergencyPersonaFallbackTests(unittest.TestCase):
    def test_failed_relevance_gate_skips_scope_instead_of_forcing_a_persona_pair(self):
        from unittest.mock import patch
        from agora_gemini_engine import NoRelevantHistoricalPair

        pipeline = {
            "groups": [{"event_id": "hu", "scope": "hungary",
                        "representative_title": "Magyar közéleti esemény",
                        "articles": [{"source_code": "ot", "url": "https://ot.hu/story"}]}],
            "daily_selection": {"hungary": {"event_id": "hu"}},
        }
        with patch("agora_daily_editorial.select_hungarian_news_event",
                   return_value={"selected_event_id": "hu", "status": "selected"}), \
             patch("agora_daily_editorial.gemini_select_historical_figures",
                   side_effect=NoRelevantHistoricalPair("Nincs két megfelelő személy")):
            result = build_editorial_output(pipeline, CATALOG, gemini_client=object())

        daily = result["daily_editorial"]["hungary"]
        self.assertEqual(daily["status"], "no_relevant_historical_pair")
        self.assertIsNone(daily["commentary_package"])
        self.assertIsNone(daily["historical_selection"])

    def test_emergency_opinions_reuse_only_the_already_vetted_pair(self):
        from unittest.mock import patch

        pipeline = {
            "groups": [{"event_id": "hu", "scope": "hungary",
                        "representative_title": "Közéleti esemény",
                        "articles": [{"source_code": "ot", "url": "https://ot.hu/story"}]}],
            "daily_selection": {"hungary": {"event_id": "hu"}},
        }
        historical = {"event_id": "hu", "figures": [
            {
                "figure_id": "machiavelli", "name": "Niccolò Machiavelli",
                "role": "politikai gondolkodó", "core_ideas": ["A politikai cselekvést a hatalom és az intézmények összefüggésében vizsgálta."],
                "works": [{"title": "A fejedelem", "url": "https://example.org/source"}],
                "relevance_check": {
                    "news_connection": "A konkrét döntés az állami beavatkozás és a piaci szereplők ösztönzőinek viszonyát érinti.",
                    "opinion_angle": "A döntést a politikai hatalom és az intézményi ösztönzők tényleges következményei alapján bírálná el."
                },
            },
            {
                "figure_id": "montesquieu", "name": "Montesquieu",
                "role": "jogfilozófus", "core_ideas": ["A politikai szabadság feltétele a hatalmi ágak elválasztása."],
                "works": [{"title": "A törvények szelleméről", "url": "https://example.org/source2"}],
                "relevance_check": {
                    "news_connection": "A hírben szereplő szabályozási döntés felveti a végrehajtó hatalom ellenőrzésének kérdését.",
                    "opinion_angle": "A döntés hitelességét a jogi korlátok és az ellenőrizhető intézményi felelősség alapján mérné."
                },
            },
        ]}
        with patch("agora_daily_editorial.select_hungarian_news_event",
                   return_value={"selected_event_id": "hu", "status": "selected"}), \
             patch("agora_daily_editorial.gemini_select_historical_figures",
                   return_value=historical), \
             patch("agora_daily_editorial.build_gemini_commentary_package",
                   side_effect=RuntimeError("AI commentary unavailable")):
            result = build_editorial_output(pipeline, CATALOG, gemini_client=object())

        package = result["daily_editorial"]["hungary"]["commentary_package"]
        self.assertTrue(package["emergency_personality_fallback"])
        self.assertTrue(package["deterministic_verdict_fallback"])
        self.assertEqual(package["commentary_count"], 2)
        self.assertIn("politikai hatalom és az intézményi ösztönzők", package["briefs"][0]["position"])
        self.assertIn("Montesquieu", package["verdict"])


if __name__ == "__main__":
    unittest.main()
