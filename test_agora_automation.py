import unittest

from unittest.mock import patch
from types import SimpleNamespace

from agora_automation import (
    _long_form_ok,
    automated_quality_gate,
    get_recent_agora_events,
    get_recent_agora_figures,
    retry_stage,
    source_preserving_translation_fallback,
    _load_frozen_agora_events,
)




class FakeQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filters = {}

    def select(self, *args, **kwargs):
        return self

    def eq(self, field, value):
        self.filters[field] = value
        return self

    def contains(self, field, value):
        self.filters[field] = value
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)


class FakeSupabase:
    def __init__(self, rows):
        self.rows = rows
        self.last_query = None

    def table(self, name):
        self.last_query = FakeQuery(self.rows)
        return self.last_query




class FrozenAcceptedNewsTests(unittest.TestCase):
    def test_existing_two_agora_stories_are_reused_without_rss_reselection(self):
        rows = [
            {"metadata": {
                "content_type": "agora_hungary",
                "news_items": [{
                    "scope": "hungary", "event_id": "hu-fixed",
                    "title": "Korábban elfogadott magyar hír",
                    "sources": [{"publisher": "Konfront", "source_code": "konfront",
                                 "url": "https://konfront.hu/story", "published_at": "2026-12-04"}],
                    "article_summaries": [{"title": "Eredeti magyar cím", "summary": "Tényalapú magyar összefoglaló"}],
                }],
                "historical_figures": [{
                    "scope": "hungary", "figure_id": "machiavelli",
                    "name": "Niccolò Machiavelli", "role": "politikai gondolkodó",
                    "lifespan": "1469–1527", "position": "A korábban elfogadott vélemény.",
                    "provocative_question": "Ki viseli a döntés következményét?",
                    "nationality": "olasz",
                }],
            }},
            {"metadata": {
                "content_type": "agora_world",
                "news_items": [{
                    "scope": "international", "event_id": "world-fixed",
                    "title": "Korábban elfogadott nemzetközi hír",
                    "sources": [{"publisher": "Al Jazeera", "source_code": "aljazeera",
                                 "url": "https://aljazeera.com/story", "published_at": "2026-12-04"}],
                    "article_summaries": [{"title": "Magyar cím", "summary": "Magyar összefoglaló"}],
                }],
            }},
        ]
        frozen = _load_frozen_agora_events(FakeSupabase(rows), "2026-12-04")
        self.assertEqual({event["event_id"] for event in frozen}, {"hu-fixed", "world-fixed"})
        self.assertTrue(all(event["frozen_from_accepted_edition"] for event in frozen))
        world = next(event for event in frozen if event["scope"] == "international")
        self.assertEqual(world["hungarian_translation"]["language"], "hu")
        self.assertEqual(world["articles"][0]["summary"], "Magyar összefoglaló")
        hungary = next(event for event in frozen if event["scope"] == "hungary")
        self.assertEqual(
            hungary["frozen_positions"]["machiavelli"]["figure_lifespan"],
            "1469–1527",
        )

    def test_missing_one_accepted_story_falls_back_to_first_rss_selection(self):
        rows = [{"metadata": {
            "content_type": "agora_hungary",
            "news_items": [{
                "scope": "hungary", "event_id": "hu-fixed", "title": "Elfogadott hír",
                "sources": [{"url": "https://example.org/a", "publisher": "Example"}],
                "article_summaries": [{"title": "Elfogadott hír", "summary": "Összefoglaló"}],
            }],
        }}]
        self.assertIsNone(_load_frozen_agora_events(FakeSupabase(rows), "2026-12-04"))

class TranslationFailureFallbackTests(unittest.TestCase):
    def test_translation_outage_preserves_original_articles_and_discloses_fallback(self):
        event = {"articles": [
            {"title": "Global climate agreement", "summary": "Countries agreed to new targets."},
            {"title": "Central bank decision", "summary": "The bank held its benchmark rate."},
        ]}
        result = source_preserving_translation_fallback(
            event, RuntimeError("Cloudflare HTTP 429")
        )
        self.assertEqual(result["language"], "hu")
        self.assertEqual(result["translation_mode"], "source_preserving_fallback")
        self.assertIn("fordítás átmenetileg nem érhető el", result["event_title"])
        self.assertEqual(len(result["articles"]), 2)
        self.assertEqual(result["articles"][0]["title"], "Eredeti cím: Global climate agreement")
        self.assertIn("Countries agreed to new targets.", result["articles"][0]["summary"])
        self.assertIn("Cloudflare HTTP 429", result["translation_error"])


class RecentAgoraRotationTests(unittest.TestCase):
    def test_reissue_history_includes_replaced_current_edition_and_resolves_legacy_names(self):
        db = FakeSupabase([
            {
                "status": "candidate",
                "metadata": {
                    "edition_date": "2026-11-29",
                    "content_type": "agora_hungary",
                    "historical_figures": [
                        {"name": "John Snow", "figure_id": None},
                        {"name": "Ignaz Semmelweis", "figure_id": None},
                        {"name": "Florence Nightingale", "figure_id": None},
                    ],
                },
            },
            {
                "status": "published",
                "metadata": {
                    "edition_date": "2026-11-27",
                    "content_type": "agora_hungary",
                    "historical_figures": [
                        {"name": "Marcus Tullius Cicero", "figure_id": None},
                    ],
                },
            },
            {
                "status": "published",
                "metadata": {
                    "edition_date": "2026-11-26",
                    "content_type": "agora_world",
                    "historical_figures": [
                        {"name": "Szun-ce", "figure_id": "sun_tzu"},
                    ],
                },
            },
            {
                "status": "published",
                "metadata": {
                    "edition_date": "2026-11-28",
                    "content_type": "agora_world",
                    "historical_figures": [
                        {"name": "Niccolò Machiavelli", "figure_id": "machiavelli"},
                    ],
                },
            },
        ])
        result = get_recent_agora_figures(
            db, edition_limit=3, include_candidate_history=True
        )
        self.assertEqual(result["edition_dates"], [
            "2026-11-29", "2026-11-28", "2026-11-27"
        ])
        self.assertTrue({
            "john_snow", "ignaz_semmelweis", "florence_nightingale",
            "machiavelli", "cicero",
        }.issubset(set(result["figure_ids"])))
        self.assertNotIn("status", db.last_query.filters)
        self.assertNotIn("sun_tzu", result["figure_ids"])


    def test_event_history_reads_three_actual_agora_editions_not_only_latest_rows(self):
        db = FakeSupabase([
            {
                "metadata": {
                    "edition_date": "2026-11-29",
                    "content_type": "agora_hungary",
                    "news_items": [{"scope": "hungary", "event_id": "event-29"}],
                },
            },
            {
                "metadata": {
                    "edition_date": "2026-11-29",
                    "content_type": "agora_world",
                    "news_items": [{"scope": "international", "event_id": "event-world-29"}],
                },
            },
            {
                "metadata": {
                    "edition_date": "2026-11-27",
                    "content_type": "agora_world",
                    "news_items": [{"scope": "international", "event_id": "event-world-27"}],
                },
            },
            {
                "metadata": {
                    "edition_date": "2026-11-26",
                    "content_type": "agora_hungary",
                    "news_items": [{"scope": "hungary", "event_id": "event-26"}],
                },
            },
            {
                "metadata": {
                    "edition_date": "2026-11-28",
                    "content_type": "agora_hungary",
                    "news_items": [{"scope": "hungary", "event_id": "event-28"}],
                },
            },
            {
                "metadata": {
                    "edition_date": "2026-11-29",
                    "content_type": "synapse_publication",
                    "news_items": [{"scope": "hungary", "event_id": "not-agora"}],
                },
            },
        ])
        result = get_recent_agora_events(db, limit=1000, edition_limit=3)
        self.assertEqual(
            {item["event_id"] for item in result},
            {"event-29", "event-world-29", "event-28", "event-world-27"},
        )

    def test_normal_daily_history_reads_published_records_only(self):
        db = FakeSupabase([])
        get_recent_agora_figures(db)
        self.assertEqual(db.last_query.filters.get("status"), "published")



class AgoraReissuePersistenceTests(unittest.TestCase):
    def test_reissue_inserts_new_candidate_without_overwriting_published_history(self):
        class Query:
            def __init__(self, client):
                self.client = client
                self.filters = []
                self.inserted = None

            def select(self, *args, **kwargs):
                return self

            def eq(self, field, value):
                self.filters.append((field, value))
                return self

            def contains(self, field, value):
                self.filters.append((field, value))
                return self

            def limit(self, value):
                return self

            def insert(self, record):
                self.inserted = record
                return self

            def execute(self):
                if self.inserted is not None:
                    self.client.inserted_records.append(self.inserted)
                    return SimpleNamespace(data=[{"id": "new-agora-id"}])
                if ("status", "candidate") in self.filters:
                    return SimpleNamespace(data=[])
                return SimpleNamespace(data=[{"id": "old-agora-id", "status": "published"}])

        class Client:
            def __init__(self):
                self.inserted_records = []

            def table(self, name):
                return Query(self)

        client = Client()
        record = {
            "section_code": "research_frontier",
            "title": "MAGYAR AGORA – 2026-12-02",
            "status": "candidate",
            "metadata": {
                "edition_date": "2026-12-02",
                "content_type": "agora_hungary",
            },
        }
        with patch.dict("os.environ", {"AGORA_REISSUE_MODE": "true"}):
            from agora_automation import save_content_item
            saved_id = save_content_item(client, record)

        self.assertEqual(saved_id, "new-agora-id")
        self.assertEqual(len(client.inserted_records), 1)
        self.assertEqual(client.inserted_records[0]["status"], "candidate")

class AutomatedAgoraPublicationGateTests(unittest.TestCase):
    def _fixture(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
        daily, groups = {}, []
        for scope, event_id, prefix in (("hungary", "hu", "hu"), ("international", "world", "world")):
            articles = [
                {"source_code": prefix + "_a", "url": "https://a.example/news", "summary": "Summary A"},
                {"source_code": prefix + "_b", "url": "https://b.example/news", "summary": "Summary B"},
            ]
            event = {"event_id": event_id, "scope": scope, "representative_title": "Napi esemény",
                     "latest_published_at": "2026-12-04T09:00:00+00:00",
                     "articles": articles}
            if scope == "international":
                event["hungarian_translation"] = {"language": "hu", "event_title": "Magyar cím",
                    "articles": [{"title": "Cím A", "summary": "Összefoglaló A"},
                                 {"title": "Cím B", "summary": "Összefoglaló B"}],
                    "translation_review": {"approved": True, "factual_fidelity": True,
                        "natural_hungarian": True, "complete_translation": True,
                        "reason": "A fordítás ellenőrzött."}}
            groups.append(event)
            figures = [{"figure_id": prefix + "_one"}, {"figure_id": prefix + "_two"}]
            position = (
                "A központosítás gyorsabb döntéshozatalt és egységes végrehajtást tehet lehetővé, "
                "ezért válsághelyzetben rövid távú stabilitást teremthet. A végrehajtás sebessége "
                "azonban csak akkor érték, ha a döntés célja és felelőse világosan azonosítható. "
                "A központosítás akkor válik veszélyessé, ha az ellenőrzés hiánya miatt a hibás "
                "intézkedés következményeit senki nem vállalja. A gyorsaság tehát nem helyettesíti "
                "a döntéshozó elszámoltathatóságát. A hatékonyság csak ellenőrizhető eredmény esetén igazolható."
            )
            second_position = (
                "A független ellenőrzés védi az érintettek jogait, és megakadályozza, hogy a végrehajtó "
                "hatalom saját maga minősítse sikeresnek az intézkedését. A jogvédelem nem puszta "
                "eljárási akadály, hanem annak biztosítéka, hogy a döntés következményei vitathatók "
                "és korrigálhatók maradjanak. A független felügyeletnek ezért a bizonyítékokat és az "
                "érintettek jogorvoslati lehetőségét is vizsgálnia kell. A túlzott kontroll ugyan lassíthatja "
                "a beavatkozást, de ellenőrzés nélkül a hibás döntés tartóssá válhat."
            )
            briefs = [
                {"figure_id": prefix + "_one", "event_id": event_id, "figure_name": "Történelmi személy A",
                 "position": position,
                 "provocative_question": (
                     "Milyen mérhető adat bizonyítaná, hogy a központosítás gyorsította a döntést?"
                     if prefix == "hu" else
                     "Milyen bizonyíték igazolja, hogy az egységes végrehajtás valóban eredményes?"
                 ),
                 "evidence_notes": "A személy dokumentált politikai nézetei alapján.",
                 "historical_source_urls": ["https://history.example/source"],
                 "news_source_urls": ["https://a.example/news"]},
                {"figure_id": prefix + "_two", "event_id": event_id, "figure_name": "Történelmi személy B",
                 "position": second_position,
                 "provocative_question": (
                     "Ki ellenőrzi a végrehajtó hatalmat, ha a jogorvoslat késik?"
                     if prefix == "hu" else
                     "Milyen garancia védi az érintetteket, ha a felügyelet túl lassú?"
                 ),
                 "evidence_notes": "A személy dokumentált politikai nézetei alapján.",
                 "historical_source_urls": ["https://history.example/source2"],
                 "news_source_urls": ["https://a.example/news"]},
            ]
            verdict = (
                "Az első álláspont a központosítás gyorsaságát és az egységes végrehajtást hangsúlyozza, "
                "de ezek önmagukban nem igazolják a döntés helyességét. A második a független ellenőrzést "
                "és a jogvédelmet követeli meg; ezzel szemben azt is mérlegelni kell, hogy a túl lassú kontroll "
                "milyen károkat okozhat."
            )
            daily[scope] = {
                "news_selection": {"status": "selected", "selected_event_id": event_id},
                "historical_selection": {"event_id": event_id, "figures": figures},
                "commentary_package": {"figure_count": 2, "commentary_count": 2,
                    "debate_count": 1, "briefs": briefs, "verdict": verdict},
            }
        return {"groups": groups}, {"daily_editorial": daily}, now

    def test_accepts_news_with_one_verified_source(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        pipeline["groups"][0]["articles"] = [{
            "source_code": "publisher_a",
            "source_name": "Publisher A",
            "url": "https://publisher-a.example/story",
            "title": "Ellenőrizhető hír",
            "summary": "A hír tényszerű összefoglalója.",
            "published_at": now.isoformat(),
        }]
        result = automated_quality_gate(pipeline, editorial, now=now)
        self.assertTrue(result["approved"], result["errors"])

    def test_offline_export_requires_one_source_and_one_displayed_link(self):
        from agora_offline_qa import evaluate_export_records
        record = {
            "title": "AGORA",
            "body": "Cikk",
            "source_url": "https://publisher-a.example/story",
            "metadata": {
                "content_type": "agora_hungary",
                "source_references": [{"publisher": "Publisher A", "source_code": "publisher_a", "url": "https://publisher-a.example/story"}],
                "news_items": [{
                    "event_id": "event-a",
                    "sources": [{"publisher": "Publisher A", "source_code": "publisher_a", "url": "https://publisher-a.example/story"}],
                }],
            },
        }
        report = evaluate_export_records([record])
        checks = {item["code"]: item["passed"] for item in report["checks"]}
        self.assertTrue(checks["hungary_exactly_one_displayed_source"])
        self.assertTrue(checks["hungary_news_item_exactly_one_source"])
        self.assertTrue(checks["hungary_single_source_consistency"])

    def test_offline_export_rejects_multiple_source_links(self):
        from agora_offline_qa import evaluate_export_records
        record = {
            "title": "AGORA",
            "body": "Cikk",
            "source_url": "https://publisher-a.example/story",
            "metadata": {
                "content_type": "agora_hungary",
                "source_references": [
                    {"publisher": "Publisher A", "source_code": "publisher_a", "url": "https://publisher-a.example/story"},
                    {"publisher": "Publisher B", "source_code": "publisher_b", "url": "https://publisher-b.example/story"},
                ],
                "news_items": [{
                    "event_id": "event-a",
                    "sources": [
                        {"publisher": "Publisher A", "source_code": "publisher_a", "url": "https://publisher-a.example/story"},
                        {"publisher": "Publisher B", "source_code": "publisher_b", "url": "https://publisher-b.example/story"},
                    ],
                }],
            },
        }
        report = evaluate_export_records([record])
        checks = {item["code"]: item["passed"] for item in report["checks"]}
        self.assertFalse(checks["hungary_exactly_one_displayed_source"])
        self.assertFalse(checks["hungary_news_item_exactly_one_source"])

    def test_approves_complete_editorial_quality_package(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        result = automated_quality_gate(pipeline, editorial, now=now)
        self.assertTrue(result["approved"])
        self.assertTrue(result["prose_quality_gates"])
        self.assertTrue(result["editorial_qa"]["approved"])
        self.assertGreater(result["summary"]["editorial_check_count"], 0)

    def test_rejects_local_deterministic_opinion_fallback(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        editorial["daily_editorial"]["hungary"]["commentary_package"]["briefs"][0]["deterministic_fallback"] = True
        with self.assertRaisesRegex(RuntimeError, "helyi sablonpótlás"):
            automated_quality_gate(pipeline, editorial, now=now)

    def test_rejects_local_deterministic_debate_fallback(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        editorial["daily_editorial"]["hungary"]["commentary_package"]["deterministic_verdict_fallback"] = True
        with self.assertRaisesRegex(RuntimeError, "automatikus helyettesítő"):
            automated_quality_gate(pipeline, editorial, now=now)

    def test_rejects_source_preserving_text_as_a_hungarian_translation(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        pipeline["groups"][1]["hungarian_translation"]["translation_mode"] = "source_preserving_fallback"
        with self.assertRaises(RuntimeError):
            automated_quality_gate(pipeline, editorial, now=now)

    def test_rejects_shallow_position_and_missing_historical_evidence(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        brief = editorial["daily_editorial"]["hungary"]["commentary_package"]["briefs"][0]
        brief["position"] = "Rövid, általános vélemény."
        brief["historical_source_urls"] = []
        with self.assertRaises(RuntimeError):
            automated_quality_gate(pipeline, editorial, now=now)

    def test_rejects_missing_hungarian_translation(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        editorial["daily_editorial"]["international"]["historical_selection"]["figures"][0]["figure_id"] = "world_one"
        pipeline["groups"][1]["hungarian_translation"]["language"] = "en"
        with self.assertRaises(RuntimeError):
            automated_quality_gate(pipeline, editorial, now=now)

    def test_rejects_duplicate_person_pair(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()
        editorial["daily_editorial"]["hungary"]["historical_selection"]["figures"][1]["figure_id"] = "hu_one"
        with self.assertRaises(RuntimeError):
            automated_quality_gate(pipeline, editorial, now=now)

    def test_requires_independent_semantic_review_in_daily_automation(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()

        class ApprovedReviewer:
            def generate_json(self, system, payload, schema):
                self.payload = payload
                return {
                    "approved": True, "opinions_coherent": True,
                    "historical_persona_consistent": True, "debate_responsive": True,
                    "factually_grounded": True, "natural_hungarian": True,
                    "issues": [], "reason": "Mindkét rovat következetes és tényalapú.",
                }

        reviewer = ApprovedReviewer()
        result = automated_quality_gate(pipeline, editorial, now=now, client=reviewer)
        self.assertTrue(result["semantic_review_required"])
        self.assertTrue(result["semantic_review_expected"])
        self.assertTrue(result["semantic_review_available"])
        self.assertEqual(result["semantic_review_status"], "approved")
        self.assertTrue(result["semantic_review"]["approved"])
        self.assertEqual(len(reviewer.payload["stories"]), 2)

    def test_blocks_semantically_inconsistent_agora_package(self):
        from agora_automation import automated_quality_gate
        pipeline, editorial, now = self._fixture()

        class RejectingReviewer:
            def generate_json(self, system, payload, schema):
                return {
                    "approved": False, "opinions_coherent": False,
                    "historical_persona_consistent": False, "debate_responsive": False,
                    "factually_grounded": True, "natural_hungarian": False,
                    "issues": ["Az egyik megszólaló érvelése ellentmond önmagának."],
                    "reason": "A vita nem következetes.",
                }

        with self.assertRaisesRegex(RuntimeError, "ellentmond önmagának"):
            automated_quality_gate(pipeline, editorial, now=now, client=RejectingReviewer())


if __name__ == "__main__":
    unittest.main()

