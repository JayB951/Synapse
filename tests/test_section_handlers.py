import logging
import unittest

from world_shards.section_handlers import (
    art_of_the_day, battlefield, fundamentals, the_thinker, unsolved,
    research_frontier, world_explorer, music_of_the_day, closing,
    what_if, vs, captain_bridge, monster_hunt, agora,
    language_of_the_day, cisa_daily_challenge, team_up,
)
from world_shards.quality_policy import QualityGateError
from world_shards.content_generation import generate_content_with_retries
from world_shards.section_processors import registered_sections, SECTION_HANDLERS, should_apply_non_agora_quality_gate


class SectionHandlerTests(unittest.TestCase):
    def test_every_non_agora_section_is_present_in_handler_registry(self):
        expected = {"research_frontier", "art_of_the_day", "the_thinker", "battlefield",
                    "fundamentals", "world_explorer", "unsolved", "music_of_the_day",
                    "closing", "what_if", "vs", "captain_bridge", "monster_hunt", "team_up", "language_of_the_day", "cisa_daily_challenge"}
        self.assertTrue(expected.issubset(set(registered_sections())))
        self.assertEqual(SECTION_HANDLERS.get("agora"), "agora")

    def test_agora_research_frontier_records_bypass_non_agora_quality_gate(self):
        self.assertFalse(should_apply_non_agora_quality_gate("research_frontier", {"metadata": {"content_type": "agora_hungary"}}))
        self.assertFalse(should_apply_non_agora_quality_gate("research_frontier", {"metadata": {"content_type": "agora_world"}}))
        self.assertTrue(should_apply_non_agora_quality_gate("research_frontier", {"metadata": {}}))

    def test_section_review_contracts(self):
        cases = [
            (battlefield, "battlefield", "military_analysis_substantive"),
            (fundamentals, "fundamentals", "worked_example_present"),
            (the_thinker, "the_thinker", "reasoning_reconstructed"),
            (art_of_the_day, "art_of_the_day", "visual_analysis_responsible"),
        ]
        for module, section, expected_field in cases:
            with self.subTest(section=section):
                seen = {}

                def reviewer(source, generated):
                    return {"ok": True}

                def reconcile(actual_section, source, generated, verdict, fields):
                    seen.update(section=actual_section, fields=fields)
                    return verdict

                result = module.review(
                    {"title": "source"}, {"title": "generated"},
                    reviewer=reviewer, reconcile=reconcile,
                )
                self.assertEqual(result, {"ok": True})
                self.assertEqual(seen["section"], section)
                self.assertIn(expected_field, seen["fields"])

    def test_unsolved_deterministic_gate_accepts_grounded_open_case(self):
        body = (
            "The case remains unresolved because investigators never established "
            "what happened to the missing expedition. Several witnesses described "
            "different events, and the surviving records do not resolve those "
            "contradictions. The available evidence supports more than one account, "
            "but none can be confirmed. Researchers continue to examine the records "
            "and the physical evidence, comparing testimony with the few surviving "
            "documents and checking whether later accounts introduced assumptions "
            "that cannot be verified. No single explanation has been established "
            "by the available material, and responsible accounts distinguish "
            "documented evidence from speculation. The central question is still "
            "open: what happened to the expedition, and why did it disappear?"
        )
        unsolved.validate(
            {
                "title": "Missing expedition",
                "summary": "The expedition disappeared, and its fate remains unknown.",
                "body": (
                    "The case remains unresolved because investigators never established "
                    "what happened to the missing expedition. Several witnesses described "
                    "different events, and the surviving records do not resolve those "
                    "contradictions. The available evidence supports more than one account, "
                    "but none can be confirmed. Researchers continue to examine the records "
                    "and the physical evidence, comparing testimony with the few surviving "
                    "documents and checking whether later accounts introduced assumptions "
                    "that cannot be verified."
                ),
            },
            {"title": "The missing expedition", "body": body},
            logging.getLogger("test"),
        )

    def test_unsolved_gate_rejects_missing_open_question(self):
        with self.assertRaises(QualityGateError):
            unsolved.validate(
                {
                    "title": "Missing expedition",
                    "summary": "The expedition disappeared, and its fate remains unknown.",
                    "body": (
                        "The case remains unresolved because investigators never established "
                        "what happened to the missing expedition. Several witnesses described "
                        "different events, and the surviving records do not resolve those "
                        "contradictions. The available evidence supports more than one account, "
                        "but none can be confirmed. Researchers continue to examine the records "
                        "and the physical evidence, comparing testimony with the few surviving "
                        "documents and checking whether later accounts introduced assumptions "
                        "that cannot be verified."
                    ),
                },
                {"title": "The missing expedition", "body": "A short summary."},
                logging.getLogger("test"),
            )

    def test_generation_keeps_schema_and_bounded_parse_retry(self):
        calls = {"model": 0, "parse": 0}

        def call_gemini(prompt, response_schema=None):
            calls["model"] += 1
            self.assertEqual(response_schema, {"schema": "research"})
            return "response"

        def parse(text, section_code=None, source=None):
            calls["parse"] += 1
            if calls["parse"] == 1:
                raise RuntimeError("invalid json")
            return {"title": "ok", "summary": "ok", "body": "ok"}

        result = generate_content_with_retries(
            "research_frontier", {"metadata": {}},
            build_prompt=lambda section, source: "prompt",
            call_gemini=call_gemini,
            parse_generated_content=parse,
            logger=logging.getLogger("test"),
            research_frontier_schema={"schema": "research"},
            joke_twopart_schema={"schema": "joke"},
            json_retry_limit=1,
        )
        self.assertEqual(result["title"], "ok")
        self.assertEqual(calls, {"model": 2, "parse": 2})


    def test_research_frontier_sentence_contract(self):
        valid = {
            "summary": "Ez a kutatás új megvilágításba helyezi a jelenséget.",
            "novelty": "Első mondat, amely részletesen bemutatja az új megközelítést és annak tudományos jelentőségét. Második mondat, amely összeveti az eredményt a korábbi szakirodalmi álláspontokkal. Harmadik mondat, amely kifejti az új módszer lényegét és hozzáadott értékét. Negyedik mondat, amely megmutatja, hogyan változtatja meg mindez a korábbi értelmezést.",
            "challenge": "Az eredmény korlátja az adatforrás szűk köre, ezért további, független mintákon végzett ellenőrzésre van szükség.",
            "synthesis": "Az eredmény új kérdéseket nyit meg a terület további kutatásához."
        }
        self.assertTrue(research_frontier.validate({"title": "Paper"}, valid))
        with self.assertRaises(QualityGateError):
            research_frontier.validate({"title": "Paper"}, dict(valid, novelty="Túl rövid."))

    def test_world_explorer_preserves_preedited_science_records(self):
        source = {"title": "Kepler-186f", "summary": "A távoli bolygórendszer alapvető megfigyelési adatai.", "body": "A forrásolt exobolygó-leírás részletes tudományos ismertetést tartalmaz. " * 18,
                  "metadata": {"world_explorer_type": "exoplanet"}}
        self.assertTrue(world_explorer.validate(source, dict(source)))

    def test_music_gate_requires_catalogue_identity(self):
        source = {"source_url": "https://music.apple.com/us/song/example/1",
                  "metadata": {"track_name": "Song", "artist_name": "Artist"}}
        generated = {"title": "Artist – Song", "summary": "Artist and Song",
                     "body": ("Artist and Song are presented in a substantial editorial recommendation. " * 3)}
        self.assertTrue(music_of_the_day.validate(source, generated))
        with self.assertRaises(QualityGateError):
            music_of_the_day.validate(source, {"title": "Unknown", "summary": "A general recommendation.", "body": "A long but unrelated editorial text. " * 5})

    def test_preedited_sections_are_immutable(self):
        story = " ".join(["alternatív"] * 300)
        body = "MI VÁLTOZIK MEG?\nA döntő fordulat.\n\nMI LETT VOLNA, HA…?\n" + story
        source = {"title": "Film", "summary": "Summary", "body": body,
                  "metadata": {"what_if_film_title": "Film", "what_if_film_year": 2000}}
        self.assertTrue(what_if.validate(source, dict(source)))
        with self.assertRaises(QualityGateError):
            what_if.validate(source, dict(source, body="Changed"))

    def test_vs_captain_bridge_and_monster_hunt_contracts(self):
        base = {"title": "Title", "summary": "Summary", "body": "Body"}
        vs_body = (
            "AZ ÖSSZECSAPÁS\nElső taktikai fordulat.\n\nMásodik taktikai fordulat."
            "\n\nHarmadik taktikai fordulat.\n\nNegyedik taktikai fordulat."
            "\n\nNYITOTT KÉRDÉS\nKi nyerne?"
        )
        vs_source = {"title": "VS.", "summary": "Nyitott párosítás.", "body": vs_body,
                     "metadata": {"fighter_a":"A","fighter_b":"B","arena":"Earth"}}
        self.assertTrue(vs.validate(vs_source, dict(vs_source)))
        self.assertTrue(captain_bridge.validate(dict(base, metadata={"scenario_key":"x","vessel_or_station":"Ship"}), base))
        monster_body = " ".join(["A lény a ködben figyel és lassan közeledik."] * 12)
        monster_source = {"title": "Szörny", "summary": "Egy különös lény.", "body": monster_body,
                          "metadata": {"content_type":"monster_hunt"}}
        self.assertTrue(monster_hunt.validate(monster_source, dict(monster_source)))
        from datetime import date, timedelta
        from edition_schedule import edition_manifest
        import team_up_collector
        team_day = next(date(2026, 12, 8) + timedelta(days=i) for i in range(3)
                        if edition_manifest(date(2026, 12, 8) + timedelta(days=i))["three_day_section"] == "team_up")
        payload = team_up_collector.choose_daily_challenge(team_day)
        team_source = dict(base, metadata={"content_type":"team_up", "preedited_record":True, "team_up":payload})
        self.assertTrue(team_up.validate(team_source, base))

    def test_closing_gate_delegates_to_objective_source_validators(self):
        calls = []
        source = {"title": "Comic", "body": "Alt text", "metadata": {}}
        generated = {"title": "Comic", "summary": "Summary", "body": "Translated alt text"}
        self.assertTrue(closing.validate(
            source, generated, is_xkcd=lambda s: True,
            validate_xkcd=lambda s,g: calls.append("xkcd"),
            is_jokeapi=lambda s: False, validate_jokeapi=lambda s,g: calls.append("joke")
        ))
        self.assertEqual(calls, ["xkcd"])



    def test_agora_handoff_requires_approved_independent_qa_and_preserves_text(self):
        source = {
            "title": "AGORA title", "summary": "AGORA summary", "body": "AGORA body",
            "metadata": {"content_type": "agora_hungary", "qa_status": "approved",
                         "qa_engine": "AGORA_STRICT_EDITORIAL_QA_M1",
                         "historical_figures": [{"figure_id": "one"}, {"figure_id": "two"}]}
        }
        self.assertTrue(agora.is_agora_source(source))
        self.assertEqual(agora.preserve_approved_content(source),
                         {"title": "AGORA title", "summary": "AGORA summary", "body": "AGORA body"})
        rejected = dict(source, metadata=dict(source["metadata"], qa_status="pending"))
        with self.assertRaises(QualityGateError):
            agora.preserve_approved_content(rejected)


    def test_language_of_the_day_requires_verified_immutable_record_and_image(self):
        source = {
            "title": "Óegyiptomi írás",
            "summary": "A nyelv és az írásrendszer bemutatása.",
            "body": "Ellenőrzött, előreszerkesztett nyelvi tartalom.",
            "image_url": "https://example.test/hieroglyphs.png",
            "metadata": {"preedited_record": True, "language_of_day": "egyptian"},
        }
        self.assertTrue(language_of_the_day.validate(source, dict(source)))
        with self.assertRaises(QualityGateError):
            language_of_the_day.validate(source, dict(source, body="Módosított tartalom"))
        missing_image = dict(source, image_url=None)
        with self.assertRaises(QualityGateError):
            language_of_the_day.validate(missing_image, missing_image)
        unverified = dict(source, metadata={"language_of_day": "egyptian"})
        with self.assertRaises(QualityGateError):
            language_of_the_day.validate(unverified, unverified)

    def test_cisa_daily_challenge_rejects_bad_answer_key_duplicates_and_mutation(self):
        source = {
            "title": "CISA kérdés",
            "summary": "Egy audithelyzet elemzése.",
            "body": "HELYES VÁLASZ: Második. A kérdés és a négy válaszlehetőség.",
            "metadata": {
                "preedited_record": True,
                "cisa_answer": "B",
                "cisa_options": {"A": "Első", "B": "Második", "C": "Harmadik", "D": "Negyedik"},
                "cisa_domain": "4",
                "cisa_topic": "Operations",
                "cisa_independent_review": {"approved": True, "best_answer": "B"},
            },
        }
        generated = dict(source)
        self.assertTrue(cisa_daily_challenge.validate(source, generated))

        wrong_review = dict(source, metadata=dict(
            source["metadata"],
            cisa_independent_review={"approved": True, "best_answer": "A"},
        ))
        with self.assertRaises(QualityGateError):
            cisa_daily_challenge.validate(wrong_review, generated)

        duplicate_options = dict(source, metadata=dict(
            source["metadata"],
            cisa_options={"A": "Azonos", "B": "Azonos", "C": "Harmadik", "D": "Negyedik"},
        ))
        with self.assertRaises(QualityGateError):
            cisa_daily_challenge.validate(duplicate_options, generated)

        with self.assertRaises(QualityGateError):
            cisa_daily_challenge.validate(source, dict(generated, title="Módosított kérdés"))

    def test_world_explorer_place_article_requires_grounded_long_description(self):
        source = {"title": "Plitvicei-tavak", "summary": "A nemzeti park fő természeti értékei.",
                  "body": "Forrásanyag."}
        generated = {"title": "Plitvicei-tavak nemzeti park", "summary": source["summary"],
                     "body": ("A Plitvicei-tavak vízesései és mészkőképződményei különleges tájat alkotnak. " * 15)}
        self.assertTrue(world_explorer.validate(source, generated))
        with self.assertRaises(QualityGateError):
            world_explorer.validate(source, dict(generated, body="A Plitvicei-tavak rövid leírása."))
        with self.assertRaises(QualityGateError):
            world_explorer.validate(
                source,
                dict(
                    generated,
                    title="Általános utazási napló",
                    body=("Egy általános utazási napló részletes leírása. " * 25),
                ),
            )

    def test_closing_jokeapi_and_generic_fallback_paths_are_covered(self):
        calls = []
        source = {"title": "Vicc", "body": "Eredeti vicc"}
        generated = {"title": "Vicc", "summary": "Rövid bevezetés", "body": "Lefordított, teljes vicc."}
        self.assertTrue(closing.validate(
            source, generated,
            is_xkcd=lambda _: False, validate_xkcd=lambda *_: calls.append("xkcd"),
            is_jokeapi=lambda _: True, validate_jokeapi=lambda *_: calls.append("jokeapi"),
        ))
        self.assertEqual(calls, ["jokeapi"])
        self.assertTrue(closing.validate(
            source, generated,
            is_xkcd=lambda _: False, validate_xkcd=lambda *_: None,
            is_jokeapi=lambda _: False, validate_jokeapi=lambda *_: None,
        ))
        with self.assertRaises(QualityGateError):
            closing.validate(
                source, dict(generated, body="rövid"),
                is_xkcd=lambda _: False, validate_xkcd=lambda *_: None,
                is_jokeapi=lambda _: False, validate_jokeapi=lambda *_: None,
            )

    def test_preedited_game_and_scenario_handlers_reject_invalid_metadata_or_mutation(self):
        base = {"title": "Title", "summary": "Summary", "body": "Body"}
        with self.assertRaises(QualityGateError):
            monster_hunt.validate(dict(base, metadata={"content_type": "wrong"}), base)
        with self.assertRaises(QualityGateError):
            monster_hunt.validate(dict(base, metadata={"content_type": "monster_hunt"}),
                                  dict(base, body="Changed"))

        with self.assertRaises(QualityGateError):
            what_if.validate(dict(base, metadata={"what_if_film_title": "Film"}),
                             base)
        with self.assertRaises(QualityGateError):
            vs.validate(dict(base, metadata={"fighter_a": "A", "fighter_b": "B"}), base)
        with self.assertRaises(QualityGateError):
            captain_bridge.validate(dict(base, metadata={"scenario_key": "x"}), base)

if __name__ == "__main__":
    unittest.main()
