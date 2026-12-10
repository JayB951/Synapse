# Critical reliability regression: CISA reference URLs are not unique question identities.
import unittest
from datetime import datetime, timezone

from content_deduplication import (
    canonical_url,
    filter_recent_duplicates,
    is_duplicate,
    load_recently_published,
)


class ContentDeduplicationTests(unittest.TestCase):
    def test_url_normalization_removes_tracking_and_trailing_slash(self):
        self.assertEqual(
            canonical_url("https://Example.org/story/?utm_source=x#top"),
            canonical_url("https://example.org/story"),
        )

    def test_duplicate_url_is_excluded_across_sections(self):
        history = [{
            "id": "old",
            "section_code": "research_frontier",
            "title": "Original title",
            "source_url": "https://example.org/story",
        }]
        candidate = {
            "id": "new",
            "section_code": "world_explorer",
            "title": "Different title",
            "source_url": "https://example.org/story/",
        }
        self.assertTrue(is_duplicate(candidate, history))
        fresh, duplicates = filter_recent_duplicates([candidate], history)
        self.assertEqual(fresh, [])
        self.assertEqual(duplicates, [candidate])

    def test_language_of_day_shared_wikimedia_attribution_is_not_a_global_duplicate(self):
        history = [{
            "id": "old-language",
            "section_code": "language_of_the_day",
            "title": "Qapla’ – siker és győzelem klingonul",
            "source_url": "https://commons.wikimedia.org/wiki/File:KLI_pIqaD.svg",
            "metadata": {
                "preedited_record": True,
                "language_of_day": "klingon",
                "language_variant_index": 0,
            },
        }]
        candidate = {
            "id": "new-language",
            "section_code": "language_of_the_day",
            "title": "jup – „barát” klingonul",
            "source_url": "https://commons.wikimedia.org/wiki/File:KLI_pIqaD.svg",
            "metadata": {
                "preedited_record": True,
                "language_of_day": "klingon",
                "language_variant_index": 1,
            },
        }
        self.assertFalse(is_duplicate(candidate, history))
        fresh, duplicates = filter_recent_duplicates([candidate], history)
        self.assertEqual(fresh, [candidate])
        self.assertEqual(duplicates, [])

    def test_distinct_cisa_questions_can_share_the_isaca_reference_url(self):
        shared_url = "https://www.isaca.org/credentialing/cisa/cisa-exam-content-outline"
        history = [{
            "id": "old-cisa",
            "section_code": "cisa_daily_challenge",
            "title": "Auditing a cloud migration",
            "source_url": shared_url,
            "metadata": {"question_fingerprint": "fingerprint-old"},
        }]
        candidate = {
            "id": "new-cisa",
            "section_code": "cisa_daily_challenge",
            "title": "Security requirements in agile sprints",
            "source_url": shared_url,
            "metadata": {"question_fingerprint": "fingerprint-new"},
        }
        self.assertFalse(is_duplicate(candidate, history))
        fresh, duplicates = filter_recent_duplicates([candidate], history)
        self.assertEqual(fresh, [candidate])
        self.assertEqual(duplicates, [])

    def test_same_cisa_question_fingerprint_is_still_a_duplicate(self):
        shared_url = "https://www.isaca.org/credentialing/cisa/cisa-exam-content-outline"
        history = [{
            "id": "old-cisa",
            "section_code": "cisa_daily_challenge",
            "title": "Original title",
            "source_url": shared_url,
            "metadata": {"question_fingerprint": "same-question"},
        }]
        candidate = {
            "id": "new-cisa",
            "section_code": "cisa_daily_challenge",
            "title": "Different wording",
            "source_url": shared_url,
            "metadata": {"question_fingerprint": "same-question"},
        }
        self.assertTrue(is_duplicate(candidate, history))

    def test_doi_is_cross_source_identity(self):
        history = [{
            "id": "old",
            "section_code": "research_frontier",
            "title": "Study",
            "source_url": "https://publisher.org/a",
            "metadata": {"doi": "10.1234/ABC"},
        }]
        candidate = {
            "id": "new",
            "section_code": "research_frontier",
            "title": "Study elsewhere",
            "source_url": "https://repository.org/b",
            "metadata": {"synapse_metadata": {"doi": "10.1234/abc"}},
        }
        self.assertTrue(is_duplicate(candidate, history))

    def test_joke_api_id_is_cross_record_identity(self):
        history = [{
            "id": "old",
            "section_code": "closing",
            "title": "Old wording",
            "metadata": {"source_provider": "JokeAPI", "joke_id": 172},
        }]
        candidate = {
            "id": "new",
            "section_code": "closing",
            "title": "Different wording",
            "metadata": {"source_provider": "JokeAPI", "joke_id": 172},
        }
        self.assertTrue(is_duplicate(candidate, history))

    def test_wikipedia_page_id_is_cross_section_identity(self):
        history = [{
            "id": "old",
            "section_code": "the_thinker",
            "title": "A different title",
            "metadata": {"source_provider": "Wikipedia", "wikipedia_page_id": 16369},
        }]
        candidate = {
            "id": "new",
            "section_code": "battlefield",
            "title": "Another title",
            "metadata": {"source_provider": "Wikipedia", "wikipedia_page_id": 16369},
        }
        self.assertTrue(is_duplicate(candidate, history))

    def test_generic_short_title_does_not_trigger_global_duplicate(self):
        history = [{
            "id": "old",
            "section_code": "research_frontier",
            "title": "Justice",
            "source_url": "https://example.org/old",
        }]
        candidate = {
            "id": "new",
            "section_code": "the_thinker",
            "title": "Justice",
            "source_url": "https://example.org/new",
        }
        self.assertFalse(is_duplicate(candidate, history))

    def test_same_section_long_title_remains_duplicate(self):
        history = [{
            "id": "old",
            "section_code": "battlefield",
            "title": "Assyrian siege of Jerusalem and the campaign of Sennacherib",
            "source_url": "https://example.org/old",
        }]
        candidate = {
            "id": "new",
            "section_code": "battlefield",
            "title": "Assyrian siege of Jerusalem and the campaign of Sennacherib",
            "source_url": "https://example.org/new",
        }
        self.assertTrue(is_duplicate(candidate, history))

    def test_different_titles_and_sources_remain_fresh(self):
        history = [{
            "id": "old",
            "section_code": "research_frontier",
            "title": "A study of ocean circulation",
            "source_url": "https://example.org/a",
        }]
        candidate = {
            "id": "new",
            "section_code": "research_frontier",
            "title": "A new study of urban transport",
            "source_url": "https://example.org/b",
        }
        self.assertFalse(is_duplicate(candidate, history))

    def test_history_uses_only_items_linked_to_published_editions(self):
        class FakeQuery:
            def __init__(self, rows):
                self.rows = rows
                self.filters = []
                self.start = 0
                self.end = None

            def select(self, *args):
                return self

            def eq(self, *args):
                self.filters.append(("eq", args[0], args[1]))
                return self

            def gte(self, *args):
                self.filters.append(("gte", args[0], args[1]))
                return self

            def order(self, *args, **kwargs):
                return self

            def range(self, start, end):
                self.start, self.end = start, end
                return self

            def in_(self, field, values):
                self.filters.append(("in", field, values))
                return self

            def execute(self):
                rows = list(self.rows)
                for operation, field, expected in self.filters:
                    if operation == "eq":
                        rows = [r for r in rows if r.get(field) == expected]
                    elif operation == "gte":
                        rows = [r for r in rows if r.get(field) is not None and r[field] >= expected]
                    elif operation == "in":
                        rows = [r for r in rows if r.get(field) in expected]
                if self.end is not None:
                    rows = rows[self.start:self.end + 1]
                return type("Response", (), {"data": rows})()

        class FakeRemote:
            def table(self, name):
                datasets = {
                    "shard_editions": [
                        {"id": "published-edition", "edition_date": "2026-12-02", "status": "published"},
                        {"id": "draft-edition", "edition_date": "2026-12-03", "status": "draft"},
                    ],
                    "shard_edition_items": [
                        {"edition_id": "published-edition", "content_item_id": "actually-published"},
                        {"edition_id": "published-edition", "content_item_id": "linked-but-still-candidate"},
                        {"edition_id": "draft-edition", "content_item_id": "draft-only"},
                    ],
                    "shard_content_items": [
                        {"id": "actually-published", "section_code": "battlefield",
                         "title": "Published content", "status": "published",
                         "source_url": "https://example.org/published", "metadata": {}},
                        {"id": "linked-but-still-candidate", "section_code": "battlefield",
                         "title": "Never delivered", "status": "candidate",
                         "source_url": "https://example.org/candidate", "metadata": {}},
                        {"id": "draft-only", "section_code": "battlefield",
                         "title": "Draft only", "status": "candidate",
                         "source_url": "https://example.org/draft", "metadata": {}},
                    ],
                }
                return FakeQuery(datasets[name])

        class FakeResilientClient:
            remote = FakeRemote()

        history = load_recently_published(
            FakeResilientClient(),
            now=datetime(2026, 12, 3, tzinfo=timezone.utc),
        )
        self.assertEqual([item["id"] for item in history], ["actually-published"])
        # Both signals are required: a candidate linked to a published edition
        # item is still not proof that the content was delivered.
        self.assertEqual(history[0]["status"], "published")


if __name__ == "__main__":
    unittest.main(verbosity=2)
