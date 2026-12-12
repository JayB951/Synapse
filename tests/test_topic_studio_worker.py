import unittest

from unittest.mock import patch

from world_shards.topic_studio_worker import GUIDANCE, build_prompt, parse_json, quality_check, run_quality_check, select_topic_image_url


class TopicStudioWorkerTests(unittest.TestCase):
    def test_guidance_covers_every_canonical_section(self):
        from world_shards.roster import SECTIONS
        self.assertEqual(set(GUIDANCE), {section["code"] for section in SECTIONS})

    def test_agora_prompt_requires_two_personas_one_source_and_coherent_debate(self):
        topic = {
            "title": "A magyar reformkor",
            "summary": "Politikai és társadalmi változások.",
            "source_name": "Encyclopaedia",
            "source_url": "https://example.org/reformkor",
            "source_payload": {"fact": "source-grounded fact"},
            "topic_metadata": {},
        }
        prompt = build_prompt("agora_hungary", topic)
        self.assertIn("Pontosan KÉT történelmi személy", prompt)
        self.assertIn("Pontosan EGY forrást", prompt)
        self.assertIn("logikailag következetes", prompt)

    def test_dinosaur_prompt_uses_saved_payload_without_recollection(self):
        topic = {
            "title": "Tyrannosaurus",
            "summary": "Késő kréta ragadozó.",
            "source_name": "RESTasaurus / Wikipedia",
            "source_url": "https://en.wikipedia.org/wiki/Tyrannosaurus",
            "source_payload": {"temporalRange": "Late Cretaceous"},
            "topic_metadata": {"diet": "carnivore"},
            "attribution": {"image": {"author": "Photographer", "license": "CC BY-SA 4.0"}},
        }
        prompt = build_prompt("world_explorer_dinosaurs", topic)
        self.assertIn("Late Cretaceous", prompt)
        self.assertIn("ne indíts új keresést", prompt)
        self.assertIn("Photographer", prompt)


    def test_section_specific_prompts_keep_team_up_and_cisa_rules(self):
        team = build_prompt("team_up", {
            "title":"TEAM UP: Middle-earth","summary":"Build a team",
            "source_payload":{"team_up":{"characters":[{"name":"Aragorn"}],"team_size":5,"token_budget":10}},
            "topic_metadata":{},
        })
        self.assertIn("Pontosan 15",team)
        self.assertIn("legfeljebb 10 zsetonból",team)
        cisa = build_prompt("cisa_daily_challenge", {
            "title":"Access review","summary":"Privileged access review",
            "source_payload":{},"topic_metadata":{},
        })
        self.assertIn("A–D válaszokat",cisa)
        self.assertIn("egy legjobb választ",cisa)

    def test_art_image_uses_saved_source_payload_url_when_license_is_reusable(self):
        topic = {
            "source_payload": {"image_url": "https://upload.wikimedia.org/example.jpg"},
            "topic_metadata": {"commons_page_id": 123},
            "attribution": {"image": {
                "image_reusable": True, "author": "Artist", "license": "CC BY-SA 4.0",
                "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            }},
        }
        self.assertEqual(
            select_topic_image_url("art_of_the_day", topic),
            "https://upload.wikimedia.org/example.jpg",
        )

    def test_art_image_is_not_reused_without_reusable_license(self):
        topic = {
            "source_payload": {"image_url": "https://upload.wikimedia.org/example.jpg"},
            "attribution": {"image": {"image_reusable": False}},
        }
        self.assertIsNone(select_topic_image_url("art_of_the_day", topic))

    def test_dinosaur_image_requires_explicit_reusable_flag(self):
        topic = {
            "attribution": {
                "image_reusable": True,
                "image": {"display_url": "https://commons.wikimedia.org/wiki/Special:FilePath/dino.jpg"},
            },
        }
        self.assertEqual(
            select_topic_image_url("world_explorer_dinosaurs", topic),
            "https://commons.wikimedia.org/wiki/Special:FilePath/dino.jpg",
        )

    def test_image_url_must_be_https(self):
        topic = {
            "source_payload": {"image_url": "http://example.org/image.jpg"},
            "attribution": {"image": {"image_reusable": True}},
        }
        self.assertIsNone(select_topic_image_url("art_of_the_day", topic))

    def test_json_parser_accepts_plain_json(self):
        parsed = parse_json('{"title":"Cím","summary":"Rövid","body":"Szöveg"}')
        self.assertEqual(parsed["title"], "Cím")

    def test_standard_quality_gate_passes_complete_grounded_article(self):
        topic = {"source_url": "https://example.org/source", "topic_metadata": {"film_title": "The Matrix", "film_year": 1999}}
        article = {"title": "The Matrix — alternatív történet", "summary": "Összefoglaló", "body": "The Matrix " + "story " * 300}
        result = quality_check("what_if", article, topic)
        self.assertEqual(result["status"], "passed")



    def test_short_original_joke_is_not_rejected_for_article_length(self):
        topic={"source_url":None,"topic_metadata":{}}
        article={"title":"Runtime-vicc","summary":"Rövid poén.","body":"A programozó sétálni ment: kellett egy kis runtime."}
        result=quality_check("closing_joke",article,topic)
        self.assertEqual(result["status"],"needs_review")
        self.assertFalse(result["blocking_issues"])

    @patch("world_shards.topic_studio_worker.rest")
    def test_quality_check_is_a_separate_manual_operation(self, rest_mock):
        article = {
            "id": "article-1", "topic_id": "topic-1", "title": "Cím",
            "summary": "Összefoglaló", "body": "x" * 800,
        }
        topic = {"source_url": "https://example.org/source"}
        rest_mock.side_effect = [[article], [topic], None]
        result = run_quality_check({
            "article_id": "article-1",
            "section_code": "research_frontier",
        })
        self.assertEqual(result["quality"]["status"], "needs_review")
        self.assertEqual(result["article_status"], "ready_for_review")
        self.assertEqual(rest_mock.call_args_list[-1].args[:2], ("PATCH", "shard_articles"))

    @patch("world_shards.topic_studio_worker.rest")
    def test_manual_agora_quality_check_keeps_article_in_human_review(self, rest_mock):
        article = {
            "id": "article-2", "topic_id": "topic-2", "title": "AGORA",
            "summary": "Összefoglaló",
            "body": ("A születési adatok ismertek. Provokatív kérdés: miért? " * 30),
        }
        topic = {"source_url": "https://example.org/source"}
        rest_mock.side_effect = [[article], [topic], None]
        result = run_quality_check({
            "article_id": "article-2",
            "section_code": "agora_hungary",
        })
        self.assertEqual(result["quality"]["status"], "needs_review")
        self.assertEqual(result["article_status"], "ready_for_review")

    def test_agora_is_never_auto_approved_by_basic_deterministic_gate(self):
        topic = {"source_url": "https://example.org/source"}
        article = {
            "title": "Történelmi vita",
            "summary": "Összefoglaló",
            "body": ("A születési adatok ismertek. Provokatív kérdés: miért? " * 30),
        }
        result = quality_check("agora_hungary", article, topic)
        self.assertEqual(result["status"], "needs_review")
        self.assertTrue(any("emberi AGORA-ellenőrzés" in issue for issue in result["issues"]))


if __name__ == "__main__":
    unittest.main()
