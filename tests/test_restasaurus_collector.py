import unittest
from unittest.mock import Mock

from world_shards.restasaurus_collector import collect_dinosaur_topics, normalize_dinosaur


def sample_record(identifier=12, name="Stegosaurus"):
    return {
        "id": identifier, "name": name, "temporalRange": "Late Jurassic",
        "diet": "herbivore", "locomotionType": "quadruped",
        "description": "A plated herbivorous dinosaur.",
        "classificationInfo": {"clade": ["Dinosauria"]},
        "image": {
            "title": "Stegosaurus skeleton", "author": "Museum photographer",
            "authorURL": "https://example.org/author", "imageURL": "https://commons.wikimedia.org/wiki/File:Stegosaurus_skeleton.jpg",
            "license": "CC BY-SA 4.0", "licenseURL": "https://creativecommons.org/licenses/by-sa/4.0",
        },
        "source": {
            "pageTitle": name, "author": "Wikipedia contributors",
            "wikipediaURL": "https://en.wikipedia.org/wiki/Stegosaurus",
            "license": "CC BY-SA 4.0", "licenseURL": "https://creativecommons.org/licenses/by-sa/4.0",
            "permalink": "https://en.wikipedia.org/w/index.php?oldid=123",
        },
    }


class RestasaurusCollectorTests(unittest.TestCase):
    def test_batch_size_is_limited_to_one_through_ten(self):
        for count in (0, 11, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                collect_dinosaur_topics(count)

    def test_one_api_record_becomes_one_topic_and_keeps_attribution(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"count": 1, "data": [sample_record()]}
        session.get.return_value = response
        topics = collect_dinosaur_topics(1, session=session)
        self.assertEqual(len(topics), 1)
        topic = topics[0]
        self.assertEqual(topic["section_code"], "world_explorer_dinosaurs")
        self.assertEqual(topic["deduplication_key"], "restasaurus:dinosaur:12")
        self.assertTrue(topic["attribution"]["image_reusable"])
        self.assertEqual(topic["attribution"]["image"]["license"], "CC BY-SA 4.0")
        self.assertEqual(
            topic["attribution"]["image"]["display_url"],
            "https://commons.wikimedia.org/wiki/Special:FilePath/File:Stegosaurus_skeleton.jpg",
        )
        session.get.assert_called_once()
        self.assertEqual(session.get.call_args.args[0].endswith("/dinosaurs/random/1"), True)
        self.assertGreaterEqual(session.get.call_args.kwargs["timeout"][1], 60)

    def test_missing_image_license_disables_image_reuse_but_keeps_topic(self):
        record = sample_record()
        record["image"]["license"] = ""
        topic = normalize_dinosaur(record)
        self.assertFalse(topic["attribution"]["image_reusable"])
        self.assertEqual(topic["title"], "Stegosaurus")

    def test_duplicate_api_ids_are_deduplicated_within_one_batch(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"data": [sample_record(), sample_record()]}
        session.get.return_value = response
        self.assertEqual(len(collect_dinosaur_topics(2, session=session)), 1)


    def test_missing_article_source_url_is_not_replaced_with_api_documentation(self):
        record = sample_record()
        record["source"]["wikipediaURL"] = ""
        topic = normalize_dinosaur(record)
        self.assertEqual(topic["source_url"], "")
        self.assertEqual(topic["source_name"], "RESTasaurus / Wikipedia")

    def test_collector_does_not_generate_article_or_call_ai(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"data": [sample_record()]}
        session.get.return_value = response
        topic = collect_dinosaur_topics(1, session=session)[0]
        self.assertNotIn("article", topic)
        self.assertNotIn("generated_body", topic)


if __name__ == "__main__":
    unittest.main()
