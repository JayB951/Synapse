import unittest
from unittest.mock import patch

from agora_world_shards_adapter import build_content_items


def _brief(scope, suffix):
    return {
        "figure_id": f"{scope}_{suffix}",
        "figure_name": f"Történelmi személy {scope} {suffix}",
        "figure_role": "államférfi",
        "figure_lifespan": "1800–1870",
        "figure_nationality": "European",
        "position": (
            "A döntés intézményi következményeit a felelősség és az ellenőrizhetőség "
            "szempontjából kell megítélni. A közérdek nem választható el a döntés "
            "hosszú távú hatásaitól. A hatalom gyakorlásának módja legalább olyan "
            "fontos, mint a kitűzött cél. A közösség érdeke megköveteli a következmények "
            "őszinte mérlegelését."
        ),
        "provocative_question": "Ki vállalja a felelősséget a döntés következményeiért?",
        "evidence_notes": ["Dokumentált történelmi alap."],
        "historical_source_urls": ["https://history.example/person"],
        "news_source_urls": ["https://publisher-a.example/story"],
    }


def _event(scope, event_id):
    articles = [
        {
            "source_code": "publisher_a",
            "source_name": "Publisher A",
            "title": "Elsődleges hír címe",
            "summary": "Az elsődleges hír egyetlen összefoglalója.",
            "url": "https://publisher-a.example/story",
            "published_at": "2026-12-08T05:00:00Z",
        },
        {
            "source_code": "publisher_b",
            "source_name": "Publisher B",
            "title": "Második hírforrás címe",
            "summary": "Második hírforrás külön összefoglalója.",
            "url": "https://publisher-b.example/story",
            "published_at": "2026-12-08T04:59:00Z",
        },
    ]
    event = {
        "event_id": event_id,
        "scope": scope,
        "representative_title": "A kiválasztott esemény",
        "articles": articles,
    }
    if scope == "international":
        event["hungarian_translation"] = {
            "language": "hu",
            "event_title": "A kiválasztott nemzetközi esemény",
            "articles": [
                {"title": "Elsődleges hír magyar címe", "summary": "Az elsődleges hír magyar összefoglalója."},
                {"title": "Második hír magyar címe", "summary": "A második hír magyar összefoglalója."},
            ],
        }
    return event


class AgoraSingleSourceAdapterTests(unittest.TestCase):
    def test_only_one_source_is_exported_even_when_event_has_multiple_rss_candidates(self):
        """RSS clustering may collect many candidates; publication must use one."""
        groups = [_event("hungary", "hu-event"), _event("international", "world-event")]
        daily = {}
        for scope, event_id in (("hungary", "hu-event"), ("international", "world-event")):
            daily[scope] = {
                "historical_selection": {"event_id": event_id},
                "commentary_package": {
                    "figure_count": 2,
                    "briefs": [_brief(scope, "one"), _brief(scope, "two")],
                    "verdict": (
                        "Az első álláspont a felelősségre összpontosít, a második a döntés "
                        "következményeit vizsgálja. A két nézőpont közötti különbség a "
                        "nyilvános ellenőrzés és a gyors végrehajtás viszonyában áll."
                    ),
                },
            }
        with patch("agora_world_shards_adapter._portrait_url", return_value=None):
            records = build_content_items(
                {"generated_at": "2026-12-08T05:00:00Z", "groups": groups},
                {"daily_editorial": daily},
                {"approved": True, "status": "approved", "qa_engine": "test", "summary": {}},
                "2026-12-08",
            )

        self.assertEqual(len(records), 2)
        for record in records:
            metadata = record["metadata"]
            self.assertEqual(len(metadata["source_references"]), 1)
            self.assertEqual(len(metadata["news_items"][0]["sources"]), 1)
            self.assertEqual(metadata["news_items"][0]["source_count"], 1)
            self.assertNotIn("verified_sources", metadata)
            self.assertNotIn("verified_sources", metadata["news_items"][0])
            self.assertEqual(record["source_url"], metadata["source_references"][0]["url"])
            self.assertEqual(len(metadata["news_items"][0]["article_summaries"]), 1)
            self.assertNotIn("Második hírforrás", record["body"])


if __name__ == "__main__":
    unittest.main()
