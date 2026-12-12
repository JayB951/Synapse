import unittest
from unittest.mock import patch, Mock

from world_shards.manual_topic_collectors import collect_section_topics, _topic, MANUAL_COLLECTOR_SECTIONS


class ManualTopicCollectorsTests(unittest.TestCase):

    def test_all_non_dinosaur_roster_sections_have_manual_collectors(self):
        from world_shards.roster import SECTIONS
        expected={section["code"] for section in SECTIONS}-{"world_explorer_dinosaurs"}
        self.assertEqual(MANUAL_COLLECTOR_SECTIONS,expected)

    def test_quantity_is_bounded(self):
        for value in (0, 11, -1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                collect_section_topics("team_up", value)

    def test_creative_sections_are_manual_and_zero_ai(self):
        sections = ("what_if", "vs", "monster_hunt", "captain_bridge",
                    "team_up", "closing_comic", "closing_joke", "cisa_daily_challenge")
        for section in sections:
            with self.subTest(section=section):
                rows = collect_section_topics(section, 2)
                self.assertEqual(len(rows), 2)
                self.assertTrue(all(row["section_code"] == section for row in rows))
                self.assertTrue(all(row["title"] and row["deduplication_key"] for row in rows))
                self.assertTrue(all(row["status"] == "candidate" for row in rows))
                if section == "team_up":
                    payload=rows[0]["source_payload"]["team_up"]
                    self.assertEqual(len(payload["characters"]),15)
                    self.assertEqual(payload["team_size"],5)
                    self.assertEqual(payload["token_budget"],10)
                if section == "monster_hunt":
                    self.assertEqual(set(rows[0]["topic_metadata"]["classes"]),{"Harcos","Mágus","Tolvaj"})

    @patch("world_shards.manual_topic_collectors._get")
    def test_wikipedia_sections_normalize_publisher_urls(self, get):
        get.return_value = {"query":{"search":[
            {"title":"A történelmi hely","pageid":101,"snippet":"Egy <b>fontos</b> hely."},
            {"title":"Egy másik téma","pageid":102,"snippet":"Leírás."},
        ]}}
        for section in ("world_explorer_places","the_thinker","fundamentals",
                        "battlefield","unsolved","language_of_the_day"):
            with self.subTest(section=section):
                rows = collect_section_topics(section, 2)
                self.assertEqual(len(rows), 2)
                self.assertTrue(rows[0]["source_url"].startswith("https://en.wikipedia.org/wiki/"))
                self.assertNotIn("<b>", rows[0]["summary"])

    @patch("world_shards.manual_topic_collectors._get")
    def test_openalex_normalization(self, get):
        get.return_value = {"results":[{
            "title":"New scientific result","doi":"https://doi.org/10.1000/example",
            "publication_year":2026,"type":"article","id":"W123",
            "primary_location":{"landing_page_url":"https://journal.example/article",
                "source":{"display_name":"Example Journal"}},
            "authorships":[{"author":{"display_name":"Ada Lovelace"}}],
            "abstract_inverted_index":{"Research":[0],"advances":[1]},
        }]}
        rows = collect_section_topics("research_frontier",1)
        self.assertEqual(rows[0]["source_url"],"https://doi.org/10.1000/example")
        self.assertEqual(rows[0]["topic_metadata"]["authors"],["Ada Lovelace"])

    @patch("world_shards.manual_topic_collectors._get")
    def test_music_catalogue_normalization(self, get):
        get.return_value = {"results":[{
            "trackName":"Example Song","artistName":"Example Artist",
            "trackViewUrl":"https://music.apple.com/hu/song/example/123",
            "trackId":123,"primaryGenreName":"Rock","releaseDate":"2024-01-01",
            "collectionName":"Album",
        }]}
        rows = collect_section_topics("music_of_the_day",1)
        self.assertEqual(rows[0]["topic_metadata"]["artist_name"],"Example Artist")
        self.assertTrue(rows[0]["source_url"].startswith("https://music.apple.com/"))

    @patch("world_shards.manual_topic_collectors._get")
    def test_gbif_normalization(self, get):
        get.return_value = {"results":[{"key":1234,"scientificName":"Testus species",
            "canonicalName":"Testus species","vernacularName":"Teszt faj","rank":"SPECIES"}]}
        rows = collect_section_topics("world_explorer_life",1)
        self.assertEqual(rows[0]["topic_metadata"]["taxon_key"],1234)
        self.assertIn("/species/1234",rows[0]["source_url"])

    @patch("world_shards.manual_topic_collectors.requests.get")
    def test_nasa_archive_normalization(self, get):
        response=Mock()
        response.json.return_value=[{"pl_name":"Example b","hostname":"Example","disc_year":2025,
            "discoverymethod":"Transit","pl_rade":1.2,"pl_bmasse":None,"pl_orbper":12.5,"pl_eqt":300}]
        response.raise_for_status.return_value=None
        get.return_value=response
        rows=collect_section_topics("world_explorer_exoplanets",1)
        self.assertEqual(rows[0]["title"],"Example b")
        self.assertIn("Example%20b",rows[0]["source_url"])


    @patch("world_shards.manual_topic_collectors._get")
    def test_commons_art_preserves_license_attribution(self, get):
        get.return_value={"query":{"pages":{"1":{
            "pageid":1,"title":"File:Example artwork.jpg",
            "imageinfo":[{"descriptionurl":"https://commons.wikimedia.org/wiki/File:Example_artwork.jpg",
                "thumburl":"https://upload.wikimedia.org/example.jpg",
                "extmetadata":{"Artist":{"value":"Example Artist"},
                    "LicenseShortName":{"value":"CC BY-SA 4.0"},
                    "LicenseUrl":{"value":"https://creativecommons.org/licenses/by-sa/4.0/"},
                    "ImageDescription":{"value":"Example artwork"}}}
            ]}}}}
        rows=collect_section_topics("art_of_the_day",1)
        image=rows[0]["attribution"]["image"]
        self.assertTrue(image["image_reusable"])
        self.assertEqual(image["author"],"Example Artist")
        self.assertEqual(image["license"],"CC BY-SA 4.0")

    @patch("agora_rss_collector.fetch_feed")
    def test_agora_scopes_use_only_matching_source_registry(self, fetch_feed):
        fetch_feed.side_effect=lambda source: [{
            "title":"News event","summary":"A verified source excerpt.",
            "source_name":source["name"],"url":"https://publisher.example/article",
            "candidate_id":source["code"]+":1","published_at":"2026-12-12T10:00:00+00:00",
            "language":source["language"],"source_code":source["code"],
        }]
        hu=collect_section_topics("agora_hungary",2)
        world=collect_section_topics("agora_world",2)
        self.assertTrue(all(row["topic_metadata"]["scope"]=="hungary" for row in hu))
        self.assertTrue(all(row["topic_metadata"]["scope"]=="international" for row in world))
        self.assertTrue(all(row["source_url"].startswith("https://") for row in hu+world))


    @patch("agora_rss_collector.fetch_feed")
    def test_agora_discards_stale_rss_candidates(self, fetch_feed):
        fetch_feed.return_value=[{
            "title":"Régi hír","summary":"Régi kivonat","source_name":"Régi forrás",
            "url":"https://publisher.example/old","candidate_id":"old:1",
            "published_at":"2020-01-01T00:00:00+00:00","language":"hu","source_code":"old",
        }]
        self.assertEqual(collect_section_topics("agora_hungary",3),[])

    def test_topic_deduplication_is_stable(self):
        first=_topic("A cím","Leírás","Forrás","https://example.org/a","source-1")
        second=_topic("Másik cím","Másik leírás","Forrás","https://example.org/b","source-1")
        self.assertEqual(first["deduplication_key"],second["deduplication_key"])


if __name__ == "__main__":
    unittest.main()
