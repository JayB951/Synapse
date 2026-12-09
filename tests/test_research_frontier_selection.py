import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collector = load_module("research_frontier_collector", "shards_collector.py")
builder = load_module("research_frontier_builder", "edition_builder.py")


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, existing_doi):
        self.existing_doi = existing_doi
        self.filters = {}

    def select(self, value):
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def contains(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, value):
        return self

    def execute(self):
        requested = (self.filters.get("metadata") or {}).get("doi")
        return FakeResponse([{"id": "existing"}] if requested == self.existing_doi else [])


class FakeClient:
    def __init__(self, existing_doi):
        self.query = FakeQuery(existing_doi)

    def table(self, name):
        return self.query


class ResearchFrontierSelectionTests(unittest.TestCase):
    def test_research_collection_pages_past_existing_newest_records(self):
        publications = [
            {
                "id": f"paper-{index}",
                "title": f"Research paper {index}",
                "abstract": "A sufficiently detailed abstract. " * 8,
                "doi": f"10.1234/paper-{index}",
                "url": f"https://example.org/paper-{index}",
                "publication_date": f"2026-11-{28-index:02d}",
                "publication_year": 2026,
                "publication_type": "journal-article",
                "language": "en",
                "journal": "Example Journal",
                "publisher": "Example Publisher",
                "metadata": {"topics": ["Science"]},
            }
            for index in range(5)
        ]

        class PageQuery:
            def __init__(self):
                self.start = 0
                self.end = 0

            def select(self, fields):
                return self

            def order(self, field, desc=False):
                return self

            def range(self, start, end):
                self.start, self.end = start, end
                requested_ranges.append((start, end))
                return self

            def execute(self):
                return FakeResponse(publications[self.start:self.end + 1])

        class PageClient:
            def table(self, name):
                self.assert_table = name
                return PageQuery()

        requested_ranges = []
        client = PageClient()
        with (
            patch.object(collector, "SYNAPSE_LIMIT", 1),
            unittest.mock.patch.object(collector, "SYNAPSE_PAGE_SIZE", 2),
            unittest.mock.patch.object(collector, "SYNAPSE_MAX_SCAN", 6),
            unittest.mock.patch.object(
                collector,
                "research_publication_exists",
                side_effect=lambda _client, publication: publication["id"] != "paper-2",
            ),
            unittest.mock.patch.object(
                collector,
                "save_content",
                return_value="inserted",
            ),
        ):
            result = collector.collect_research(client)

        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["scanned"], 3)
        self.assertEqual(requested_ranges, [(0, 1), (2, 3)])

    def test_daily_edition_reserves_three_papers_and_manifest_driven_item_count(self):
        even_manifest = builder.edition_manifest("2026-12-08")
        odd_manifest = builder.edition_manifest("2026-12-09")
        even_counts = even_manifest["counts"]
        odd_counts = odd_manifest["counts"]
        self.assertEqual(even_counts["research_frontier"], 3)
        self.assertEqual(even_counts["world_explorer"], 1)
        self.assertEqual(even_counts["what_if"], 1)
        self.assertEqual(even_counts["vs"], 1)
        self.assertEqual(even_counts["captain_bridge"], 1)
        self.assertEqual(odd_counts["monster_hunt"], 1)
        self.assertEqual(odd_counts["battlefield"], 1)
        self.assertEqual(odd_counts["fundamentals"], 1)
        self.assertEqual(even_manifest["agora_counts"], {"agora_hungary": 1, "agora_world": 1})
        self.assertEqual(even_manifest["planned_item_count"], builder.expected_item_count("2026-12-08"))
        self.assertEqual(even_manifest["planned_item_count"], 17)
        self.assertEqual(builder.expected_edition_section_counts("2026-12-08")["research_frontier"], 5)

    def test_deduplication_uses_doi_even_when_landing_urls_differ(self):
        client = FakeClient("10.1234/same-paper")
        publication = {
            "id": "synapse-new-id",
            "doi": "10.1234/same-paper",
            "url": "https://publisher.example/article/updated-url",
        }
        self.assertTrue(
            collector.research_publication_exists(client, publication)
        )


    def test_closing_uses_two_distinct_jokes_when_no_unused_xkcd_exists(self):
        jokes = [
            {
                "id": "joke-1",
                "title": "First joke",
                "metadata": {"joke_id": 1, "category": "Programming"},
            },
            {
                "id": "joke-2",
                "title": "Second joke",
                "metadata": {"joke_id": 2, "category": "Misc"},
            },
        ]
        with (
            patch.object(builder, "get_candidates", return_value=jokes),
            patch.object(builder, "filter_recent_duplicates", return_value=(jokes, [])),
            patch.object(builder, "get_recent_joke_categories", return_value=[]),
        ):
            selected = builder.select_closing_items(object(), "2026-12-09", "joke", recent_history=[])

        self.assertEqual([item["id"] for item in selected], ["joke-1"])
        self.assertEqual(len({item["id"] for item in selected}), 1)

    def test_closing_still_prefers_one_new_xkcd_and_one_joke_when_available(self):
        candidates = [
            {
                "id": "comic-3331",
                "title": "New comic",
                "metadata": {"comic_number": 3331},
            },
            {
                "id": "joke-1",
                "title": "One joke",
                "metadata": {"joke_id": 1, "category": "Programming"},
            },
            {
                "id": "joke-2",
                "title": "Second joke",
                "metadata": {"joke_id": 2, "category": "Misc"},
            },
        ]
        with (
            patch.object(builder, "get_candidates", return_value=candidates),
            patch.object(builder, "filter_recent_duplicates", return_value=(candidates, [])),
            patch.object(builder, "get_recent_joke_categories", return_value=[]),
        ):
            selected = builder.select_closing_items(object(), "2026-12-08", "comic", recent_history=[])

        self.assertEqual([item["id"] for item in selected], ["comic-3331"])


    def test_research_selection_excludes_clearly_non_english_publication_titles(self):
        candidates = [
            {"id": "id-paper", "title": "Pengaruh Gaya Kepemimpinan dan Motivasi Kerja terhadap Kinerja Karyawan", "relevance_score": 99},
            {"id": "en-paper-1", "title": "The invisible insult: replication-independent neurotoxicity of viral and bacterial factors", "relevance_score": 60},
            {"id": "en-paper-2", "title": "The role of accretion physics and host galaxy morphology in regulating optical variability", "relevance_score": 58},
            {"id": "en-paper-3", "title": "The spatial structure of solar magnetoconvection at scales up to 60 Mm", "relevance_score": 55},
        ]
        selected = builder.choose_research_candidates(candidates, limit=3)
        self.assertEqual(
            {item["id"] for item in selected},
            {"en-paper-1", "en-paper-2", "en-paper-3"},
        )

    def test_candidate_score_rewards_editorial_readiness_not_empty_metadata(self):
        weak = {"title": "A paper", "abstract": "Short", "metadata": {}}
        strong = {
            "title": "A substantive paper",
            "abstract": "A" * 900,
            "doi": "10.1234/example",
            "journal": "Journal of Example Research",
            "publication_type": "journal-article",
            "metadata": {
                "author_source_ids": [{"name": "A. Author"}],
                "topics": [{"display_name": "Climate science"}],
                "subjects": ["Oceanography"],
            },
        }
        self.assertGreater(
            collector.score_research_publication(strong),
            collector.score_research_publication(weak),
        )

    def test_candidate_score_does_not_claim_to_measure_citation_impact(self):
        publication = {"abstract": "A" * 500, "cited_by_count": 100000}
        self.assertEqual(collector.score_research_publication(publication), 30)

    def test_research_selection_spreads_papers_across_topics(self):
        candidates = [
            {"id": "a", "relevance_score": 50, "metadata": {"synapse_metadata": {"topics": ["Physics"]}}},
            {"id": "b", "relevance_score": 48, "metadata": {"synapse_metadata": {"topics": ["Physics"]}}},
            {"id": "c", "relevance_score": 45, "metadata": {"synapse_metadata": {"topics": ["Biology"]}}},
            {"id": "d", "relevance_score": 43, "metadata": {"synapse_metadata": {"topics": ["History"]}}},
        ]
        chosen = builder.choose_research_candidates(candidates, limit=3)
        self.assertEqual([item["id"] for item in chosen], ["a", "c", "d"])

    def test_research_quality_score_prefers_normalized_impact_and_excludes_retractions(self):
        baseline = {
            "relevance_score": 50,
            "metadata": {"publication_year": 2026, "synapse_metadata": {}},
        }
        stronger = {
            "relevance_score": 45,
            "metadata": {
                "publication_year": 2026,
                "synapse_metadata": {
                    "fwci": 4.0,
                    "citation_normalized_percentile": {"value": 90},
                    "journal_quartile": "Q1",
                },
            },
        }
        retracted = {
            "relevance_score": 100,
            "metadata": {"synapse_metadata": {"is_retracted": True}},
        }
        self.assertGreater(
            builder.research_quality_score(stronger),
            builder.research_quality_score(baseline),
        )
        self.assertLess(builder.research_quality_score(retracted), 0)

    def test_research_topic_parser_accepts_openalex_topic_objects(self):
        item = {
            "metadata": {
                "synapse_metadata": {
                    "topics": [{"display_name": "Climate science"}],
                    "subjects": ["Oceanography"],
                }
            }
        }
        self.assertEqual(
            builder.research_topic_keys(item),
            ["climate science", "oceanography"],
        )


    def test_editorial_interest_rewards_discovery_and_broad_relevance(self):
        generic = {
            "title": "A study of measurement methods",
            "summary": "This paper describes a method and its application in a specific setting.",
            "relevance_score": 50,
            "metadata": {"synapse_metadata": {}},
        }
        compelling = {
            "title": "New evidence on climate change and human health",
            "summary": (
                "For the first time, we reveal previously unknown links. "
                "Our results show that the findings challenge the established view."
            ),
            "relevance_score": 50,
            "metadata": {"synapse_metadata": {}},
        }
        self.assertGreater(
            builder.research_quality_score(compelling),
            builder.research_quality_score(generic),
        )


if __name__ == "__main__":
    unittest.main()