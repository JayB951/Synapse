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
        now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
        position = ("A szabályozás tényleges hatása attól függ, melyik piaci szereplő viseli a költséget, "
            "és melyik képes az új feltételeket az árakban érvényesíteni. A kiskereskedelmi lánc, "
            "a beszállító és a fogyasztó érdeke nem azonos, ezért az intézkedés célját és a kivezetés "
            "következményét külön kell vizsgálni. A hírben nem szereplő szándékot nem lehet tényként kezelni.")
        verdict = ("Az első álláspont helyesen nevezi meg a közvetlen piaci mechanizmust, de túl messzire megy, "
            "ha bizonyíték nélkül szándékot tulajdonít a döntéshozóknak. A második érvelés erősebb, "
            "mert a fogyasztói hatást tényleges árakon és versenyen kéri számon.")
        daily = {}
        groups = []
        for scope, event_id, prefix in (("hungary", "hu", "hu"), ("international", "world", "world")):
            articles = [
                {"source_code": prefix + "_a", "source_name": "Forrás A", "url": "https://a.example/news",
                 "summary": "Ellenőrzött hírösszefoglaló.", "published_at": now.isoformat()},
                {"source_code": prefix + "_b", "source_name": "Forrás B", "url": "https://b.example/news",
                 "summary": "Megerősítő hírösszefoglaló.", "published_at": now.isoformat()},
            ]
            event = {"event_id": event_id, "scope": scope, "representative_title": "Napi esemény",
                "latest_published_at": now.isoformat(), "articles": articles}
            if scope == "international":
                event["hungarian_translation"] = {"language": "hu", "event_title": "Magyar cím",
                    "articles": [{"title": "Cím A", "summary": "Összefoglaló A"},
                                 {"title": "Cím B", "summary": "Összefoglaló B"}]}
            groups.append(event)
            figures = [{"figure_id": prefix + "_one"}, {"figure_id": prefix + "_two"}]
            briefs = [{"figure_id": prefix + "_one", "figure_name": "Első személy",
                "position": position, "provocative_question": "Ki viseli a költséget, ha a döntés után sem változnak az árak?",
                "evidence_notes": ["A hír közli az intézkedés célját."],
                "historical_source_urls": ["https://history.example/person"],
                "news_source_urls": ["https://a.example/news"]},
                {"figure_id": prefix + "_two", "figure_name": "Második személy",
                "position": position, "provocative_question": "Milyen bizonyíték igazolja, hogy a fogyasztók járnak jobban?",
                "evidence_notes": ["A hír közli a kivezetés indokát."],
                "historical_source_urls": ["https://history.example/other"],
                "news_source_urls": ["https://b.example/news"]}]
            daily[scope] = {"news_selection": {"status": "selected", "selected_event_id": event_id},
                "historical_selection": {"event_id": event_id, "figures": figures},
                "commentary_package": {"figure_count": 2, "commentary_count": 2, "debate_count": 1,
                    "briefs": briefs, "verdict": verdict}}
        return {"groups": groups}, {"daily_editorial": daily}, now

    def test_approves_two_distinct_positions_per_scope_and_short_verdict(self):
        pipeline, editorial, now = self._fixture()
        result = automated_quality_gate(pipeline, editorial, now=now)
        self.assertTrue(result["approved"])
        self.assertEqual(result["summary"]["hungary"]["historical_figure_count"], 2)
        self.assertEqual(result["summary"]["international"]["commentary_count"], 2)

    def test_rejects_three_person_legacy_package(self):
        pipeline, editorial, now = self._fixture()
        item = editorial["daily_editorial"]["hungary"]
        item["historical_selection"]["figures"].append({"figure_id": "hu_three"})
        item["commentary_package"]["briefs"].append(dict(item["commentary_package"]["briefs"][0], figure_id="hu_three"))
        item["commentary_package"].update({"figure_count": 3, "commentary_count": 3})
        with self.assertRaises(RuntimeError):
            automated_quality_gate(pipeline, editorial, now=now)


class AutomatedAgoraQualityTests(unittest.TestCase):
    def test_four_compound_sentences_and_minimum_length_pass(self):
        text = (
            "A politikai intézmények működését a hatalmi viszonyok felől értelmezi, mert a válságok idején "
            "különösen láthatóvá válik, hogy a szabályok mennyire korlátozzák a vezetőket. "
            "A közösség biztonsága nem pusztán a döntéshozók szándékától függ, hanem attól is, "
            "hogy az intézmények képesek-e ellenőrizni egymást. "
            "Amikor a felelősségi körök világosak, a hibák feltárása gyorsabbá válik, "
            "és a közbizalom is könnyebben helyreáll. "
            "Ezért a történelmi tanulság az, hogy a rend tartósságát nem az erő, "
            "hanem az elszámoltatható intézményrendszer biztosítja."
        )
        self.assertTrue(_long_form_ok(text))

    def test_short_commentary_is_rejected(self):
        self.assertFalse(_long_form_ok("A történelmi tanulság fontos."))

    def test_concise_multi_sentence_commentary_is_accepted(self):
        self.assertTrue(_long_form_ok(
            "A döntés a hatalmi egyensúlyt érinti, mert új mozgásteret ad a végrehajtó szereplőknek. "
            "A valódi kérdés az, ki ellenőrzi ezt a többlethatalmat a következő hónapokban, milyen eszközökkel, és milyen következménnyel jár, ha az ellenőrzés elmarad."
        ))

    def test_retry_stage_recovers_after_transient_failure(self):
        attempts = []

        def unstable_operation():
            attempts.append(len(attempts) + 1)
            if len(attempts) == 1:
                raise TimeoutError("temporary API timeout")
            return "recovered"

        with patch("agora_automation.time.sleep"):
            result = retry_stage("teszt rovat", unstable_operation, attempts=3)

        self.assertEqual(result, "recovered")
        self.assertEqual(len(attempts), 2)


if __name__ == "__main__":
    unittest.main()
