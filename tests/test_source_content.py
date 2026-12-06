import unittest

from world_shards import source_content


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def select(self, fields):
        self.calls.append(("select", fields))
        return self

    def eq(self, field, value):
        self.calls.append(("eq", field, value))
        return self

    def limit(self, value):
        self.calls.append(("limit", value))
        return self

    def execute(self):
        return FakeResponse(self.data)


class FakeSupabase:
    def __init__(self, data):
        self.query = FakeQuery(data)
        self.table_name = None

    def table(self, name):
        self.table_name = name
        return self.query


class SourceContentTests(unittest.TestCase):
    def test_clean_source_text_removes_markup_and_decodes_entities(self):
        self.assertEqual(
            source_content.clean_source_text("<p>Tom &amp; Jerry</p>  today"),
            "Tom & Jerry today",
        )

    def test_multiline_cleanup_preserves_speaker_turns(self):
        value = "Host:  Hello\n\n\nGuest:  Welcome"
        self.assertEqual(
            source_content.clean_multiline_source_text(value),
            "Host: Hello\n\nGuest: Welcome",
        )

    def test_display_cleanup_preserves_paragraph_breaks(self):
        self.assertEqual(
            source_content.clean_display_text("<p>First</p><p>Second &amp; third</p>"),
            "First\n\nSecond & third",
        )

    def test_source_record_is_loaded_with_expected_projection(self):
        record = {"id": "candidate-1", "title": "Source title"}
        client = FakeSupabase([record])
        self.assertEqual(source_content.get_source_content(client, "candidate-1"), record)
        self.assertEqual(client.table_name, "shard_content_items")
        self.assertIn(("eq", "id", "candidate-1"), client.query.calls)
        self.assertIn(("limit", 1), client.query.calls)

    def test_missing_source_record_fails_explicitly(self):
        with self.assertRaisesRegex(RuntimeError, "candidate-missing"):
            source_content.get_source_content(FakeSupabase([]), "candidate-missing")

    def test_research_source_includes_ordered_authors_and_deduplicated_topics(self):
        source = {
            "section_code": "research_frontier",
            "title": "A study",
            "metadata": {
                "doi": "10.1000/example",
                "publication_year": 2026,
                "synapse_metadata": {
                    "author_source_ids": [
                        {"name": "Second Author", "position": 2},
                        {"name": "First Author", "position": 1},
                    ],
                    "topics": [{"display_name": "AI"}, {"display_name": "AI"}, "Robotics"],
                },
            },
        }
        text = source_content.build_source_text(source)
        self.assertIn("Szerzők: First Author; Second Author", text)
        self.assertIn("Tudományterületi témák: AI; Robotics", text)
        self.assertIn("DOI: 10.1000/example", text)
        self.assertIn("Megjelenés éve: 2026", text)

    def test_world_explorer_coordinates_are_included(self):
        source = {
            "section_code": "world_explorer",
            "title": "A place",
            "metadata": {"coordinates": {"latitude": 46.95, "longitude": 17.89}},
        }
        text = source_content.build_source_text(source)
        self.assertIn("szélesség 46.95, hosszúság 17.89", text)

    def test_source_text_is_bounded_and_empty_sources_are_rejected(self):
        self.assertEqual(
            len(source_content.build_source_text({"title": "x" * 50}, max_length=20)),
            20,
        )
        with self.assertRaisesRegex(RuntimeError, "üres"):
            source_content.build_source_text({"title": None, "body": "   "})


if __v not in []: pass