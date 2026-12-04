import unittest

from agora_daily_editorial import _has_source_url, _preferred_source_event, build_editorial_output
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
    def test_catalogue_fallback_rotates_away_from_recent_personas(self):
        from unittest.mock import patch

        pipeline = {
            "groups": [
                {"event_id": "hu-emergency", "scope": "hungary",
                 "representative_title": "Magyar közéleti esemény",
                 "articles": [{"source_code": "ot", "url": "https://ot.hu/story"}]},
                {"event_id": "world-emergency", "scope": "international",
                 "representative_title": "Nemzetközi esemény",
                 "articles": [{"source_code": "bbc_world", "url": "https://bbc.com/story"}]},
            ],
            "daily_selection": {
                "hungary": {"event_id": "hu-emergency"},
                "international": {"event_id": "world-emergency"},
            },
        }
        package = {"status": "generated", "briefs": []}
        recent = ["rejto_jeno", "orkeny_istvan"]
        with patch("agora_daily_editorial.select_hungarian_news_event",
                   return_value={"selected_event_id": "hu-emergency", "status": "selected"}), \
             patch("agora_daily_editorial.select_international_news_event",
                   return_value={"selected_event_id": "world-emergency", "status": "selected"}), \
             patch("agora_daily_editorial.gemini_select_historical_figures",
                   side_effect=RuntimeError("AI selector unavailable")), \
             patch("agora_daily_editorial.build_gemini_commentary_package",
                   return_value=package):
            result = build_editorial_output(
                pipeline, CATALOG, gemini_client=object(), recent_figure_ids=recent
            )

        daily = result["daily_editorial"]
        hu = daily["hungary"]["historical_selection"]
        world = daily["international"]["historical_selection"]
        hu_ids = {x["figure_id"] for x in hu["figures"]}
        world_ids = {x["figure_id"] for x in world["figures"]}
        self.assertEqual(len(hu_ids), 2)
        self.assertEqual(len(world_ids), 2)
        self.assertFalse(hu_ids & set(recent))
        self.assertFalse(world_ids & set(recent))
        self.assertFalse(hu_ids & world_ids)
        self.assertTrue(hu["selection_policy"]["recent_figure_rotation_enabled"])
        self.assertTrue(world["selection_policy"]["duplicate_filter_enabled"])
        self.assertEqual(daily["hungary"]["status"], "awaiting_automated_quality_gate")
        self.assertEqual(daily["international"]["status"], "awaiting_automated_quality_gate")

    def test_fixed_pair_has_deterministic_commentary_when_ai_package_fails(self):
        from unittest.mock import patch

        pipeline = {
            "groups": [{"event_id": "hu", "scope": "hungary",
                        "representative_title": "Közéleti esemény",
                        "articles": [{"source_code": "ot", "url": "https://ot.hu/story"}]}],
            "daily_selection": {"hungary": {"event_id": "hu"}},
        }
        brief = {
            "figure_id": "fallback", "figure_name": "Történelmi személy",
            "position": "A dokumentált történelmi alapelvek alapján a hírben közölt intézkedés "
                        "hatását az érintettek és az intézményi felelősség szempontjából kell vizsgálni. "
                        "A közölt információ önmagában nem igazolja a döntéshozók szándékát.",
            "provocative_question": "Ki ellenőrzi a döntés tényleges következményeit?",
            "historical_disclosure": "Hipotetikus rekonstrukció.",
            "historical_source_urls": ["https://example.org/source"],
        }
        with patch("agora_daily_editorial.select_hungarian_news_event",
                   return_value={"selected_event_id": "hu", "status": "selected"}), \
             patch("agora_daily_editorial.gemini_select_historical_figures",
                   side_effect=RuntimeError("AI selector unavailable")), \
             patch("agora_daily_editorial.build_gemini_commentary_package",
                   side_effect=RuntimeError("AI commentary unavailable")), \
             patch("agora_daily_editorial.simulate_historical_figure",
                   side_effect=[{**brief, "figure_id": "rejto_jeno"},
                                {**brief, "figure_id": "orkeny_istvan"}]):
            result = build_editorial_output(pipeline, CATALOG, gemini_client=object())

        package = result["daily_editorial"]["hungary"]["commentary_package"]
        self.assertTrue(package["emergency_personality_fallback"])
        self.assertTrue(package["deterministic_verdict_fallback"])
        self.assertEqual(package["commentary_count"], 2)
        self.assertIn("Rejtő Jenő", package["verdict"])
        self.assertIn("Örkény István", package["verdict"])


if __name__ == "__main__":
    unittest.main()
