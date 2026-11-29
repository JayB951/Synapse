import unittest

from unittest.mock import patch
from types import SimpleNamespace

from agora_automation import (
    _long_form_ok,
    get_recent_agora_figures,
    retry_stage,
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


class RecentAgoraRotationTests(unittest.TestCase):
    def test_reissue_history_includes_replaced_current_edition_and_resolves_legacy_names(self):
        db = FakeSupabase([
            {
                "status": "candidate",
                "metadata": {
                    "edition_date": "2026-11-29",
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
                    "edition_date": "2026-11-28",
                    "historical_figures": [
                        {"name": "Niccolò Machiavelli", "figure_id": "machiavelli"},
                    ],
                },
            },
            {
                "status": "published",
                "metadata": {
                    "edition_date": "2026-11-27",
                    "historical_figures": [
                        {"name": "Marcus Tullius Cicero", "figure_id": None},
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

    def test_normal_daily_history_reads_published_records_only(self):
        db = FakeSupabase([])
        get_recent_agora_figures(db)
        self.assertEqual(db.last_query.filters.get("status"), "published")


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
            "A valódi kérdés az, ki ellenőrzi ezt a többlethatalmat a következő hónapokban, és milyen eszközökkel."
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
