import unittest

from content_deduplication import canonical_url, filter_recent_duplicates, is_duplicate, load_recently_published


class ContentDeduplicationTests(unittest.TestCase):
    def test_url_normalization_removes_tracking_and_trailing_slash(self):
        self.assertEqual(
            canonical_url("https://Example.org/story/?utm_source=x#top"),
            canonical_url("https://example.org/story"),
        )

    def test_duplicate_url_is_excluded_across_sections(self):
        history = [{"id": "old", "section_code": "research_frontier",
                    "title": "Original title", "source_url": "https://example.org/story"}]
        candidate = {"id": "new", "section_code": "world_explorer",
                     "title": "Different title", "source_url": "https://example.org/story/"}
        self.assertTrue(is_duplicate(candidate, history))
        fresh, duplicates = filter_recent_duplicates([candidate], history)
        self.assertEqual(fresh, [])
        self.assertEqual(duplicates, [candidate])

    def test_doi_is_cross_source_identity(self):
        history = [{"id": "old", "title": "Study", "source_url": "https://publisher.org/a",
                    "metadata": {"doi": "10.1234/ABC"}}]
        candidate = {"id": "new", "title": "Study elsewhere",
                     "source_url": "https://repository.org/b",
                     "metadata": {"synapse_metadata": {"doi": "10.1234/abc"}}}
        self.assertTrue(is_duplicate(candidate, history))

    def test_different_titles_and_sources_remain_fresh(self):
        history = [{"id": "old", "title": "A study of ocean circulation",
                    "source_url": "https://example.org/a"}]
        candidate = {"id": "new", "title": "A new study of urban transport",
                     "source_url": "https://example.org/b"}
        self.assertFalse(is_duplicate(candidate, history))


    def test_publication_history_uses_only_actually_published_records(self):
        class FakeQuery:
            def __init__(self):
                self.calls = []

            def select(self, *args):
                self.calls.append(("select",) + args)
                return self

            def eq(self, *args):
                self.calls.append(("eq",) + args)
                return self

            def gte(self, *args):
                self.calls.append(("gte",) + args)
                return self

            def order(self, *args, **kwargs):
                self.calls.append(("order",) + args)
                return self

            def range(self, *args):
                self.calls.append(("range",) + args)
                return self

            def execute(self):
                return type("Response", (), {"data": []})()

        class FakeSupabase:
            def __init__(self):
                self.query = FakeQuery()

            def table(self, name):
                self.table_name = name
                return self.query

        client = FakeSupabase()
        self.assertEqual(load_recently_published(client), [])
        self.assertIn(("eq", "status", "published"), client.query.calls)
        self.assertNotIn(("eq", "status", "selected"), client.query.calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
