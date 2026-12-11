import copy
import os
import unittest
from unittest.mock import Mock, patch

import edition_processor
import groq_text
import world_shards.ai_gateway as ai_gateway


class EditionProcessorSectionFallbackTests(unittest.TestCase):
    def tearDown(self):
        ai_gateway.reset_active_provider()

    def test_minor_quality_issues_are_accepted_but_major_issues_are_not(self):
        self.assertEqual(
            edition_processor.editorial_quality_severity({"severity": "MINOR", "reason": "Slightly awkward wording"}),
            "MINOR",
        )
        self.assertTrue(edition_processor.editorial_quality_passes({"severity": "MINOR"}))
        self.assertFalse(edition_processor.editorial_quality_passes({"severity": "MAJOR"}))
        self.assertFalse(edition_processor.editorial_quality_passes({"severity": "CRITICAL"}))

    def test_quality_rejection_starts_one_second_complete_round_without_provider_failover(self):
        seen = []

        def reject(_supabase, _item):
            seen.append(ai_gateway.get_active_provider())
            raise edition_processor.QualityGateError("Major content error after local repair")

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.object(edition_processor, "_process_item_once", side_effect=reject),
            patch.object(ai_gateway, "gemini_quota_exhausted", return_value=False),
        ):
            with self.assertRaises(edition_processor.QualityGateError):
                edition_processor.process_item(None, {"section_code": "battlefield"})

        # A quality rejection restarts the full section flow once, but never
        # treats the same content rejection as a provider outage/failover.
        self.assertEqual(seen, ["gemini_primary", "gemini_primary"])
        self.assertEqual(ai_gateway.get_active_provider(), "gemini_primary")

    def test_second_complete_round_can_recover_after_first_round_quality_rejection(self):
        seen = []

        def reject_then_accept(_supabase, _item):
            seen.append(ai_gateway.get_active_provider())
            if len(seen) == 1:
                raise edition_processor.QualityGateError("First editorial round rejected")

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.object(edition_processor, "_process_item_once", side_effect=reject_then_accept),
            patch.object(ai_gateway, "gemini_quota_exhausted", return_value=False),
        ):
            edition_processor.process_item(None, {"section_code": "battlefield"})

        self.assertEqual(seen, ["gemini_primary", "gemini_primary"])

    def test_agora_keeps_its_separate_single_round_contract(self):
        seen = []

        def reject(_supabase, _item):
            seen.append(ai_gateway.get_active_provider())
            raise edition_processor.QualityGateError("AGORA rejection")

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.object(edition_processor, "_process_item_once", side_effect=reject),
            patch.object(ai_gateway, "gemini_quota_exhausted", return_value=False),
        ):
            with self.assertRaises(edition_processor.QualityGateError):
                edition_processor.process_item(None, {"section_code": "agora"})

        self.assertEqual(seen, ["gemini_primary"])

    def test_groq_fundamentals_fallback_requires_the_full_teaching_structure(self):
        paragraphs = [
            "A mindennapi döntésekben gyakran új információ alapján változtatjuk meg a korábbi véleményünket. A Bayes-tétel azt jelenti, hogy egy állítás valószínűségét az új bizonyíték fényében frissítjük. Ez az egyetlen fogalom áll a cikk középpontjában, nem a teljes valószínűségszámítás.",
            "A definíció szerint a feltételes valószínűség azt fejezi ki, mennyire valószínű egy esemény akkor, ha egy másik eseményről már tudunk valamit. A Bayes-tétel lényege, hogy a korábbi esélyt és az új bizonyíték megbízhatóságát együtt veszi figyelembe, így pontosabb következtetésre juthatunk.",
            "A működés több lépésből áll: először megadjuk a korábbi valószínűséget, majd megvizsgáljuk, mennyire várható az új bizonyíték az adott állítás mellett. Ezután a feltételes valószínűségeket összevetjük, és ezért az új információ módosítja a korábbi becslést.",
            "Például tegyük fel, hogy egy orvosi teszt pozitív eredményt ad. Számoljunk azzal, hogy a betegség ritka, ezért a pozitív jelzés önmagában nem jelenti azt, hogy biztosan beteg az illető. A kiinduló gyakoriságot és a teszt hibaarányát együtt kell értelmezni.",
            "Gyakori tévhit, hogy a pozitív teszt pontossága azonos a betegség valószínűségével. Ez nem azt jelenti, hogy a teszt használhatatlan, hanem azt, hogy a tévhit figyelmen kívül hagyja a kiinduló gyakoriságot és a hamis pozitív eredményeket.",
            "A gyakorlatban a Bayes-tétel alkalmazható diagnosztikában, spam-szűrésben és gépi tanulásban is. A korlát az, hogy a bemeneti valószínűségek és a feltételezések minősége meghatározza az eredményt; bizonytalan adatokból nem lesz automatikusan biztos következtetés.",
        ];
        generated = {
            "title": "Bayes-tétel: hogyan változtatja meg a bizonyíték a véleményünket?",
            "summary": "A cikk megmutatja, hogyan frissítjük a korábbi valószínűséget új információ alapján.",
            "body": "\n\n".join(paragraphs),
        }
        verdict = edition_processor.fundamentals_groq_fallback_verdict(generated)
        self.assertTrue(edition_processor.fundamentals_content_passes(verdict, generated))

    def test_groq_fundamentals_fallback_accepts_four_substantive_paragraphs(self):
        paragraphs = [
            "A mindennapi döntésekben új információ alapján változtatjuk meg a korábbi véleményünket. A Bayes-tétel azt jelenti, hogy egy állítás valószínűségét az új bizonyíték fényében frissítjük. Ez az egyetlen fogalom áll a cikk középpontjában, nem a teljes valószínűségszámítás.",
            "A definíció szerint a feltételes valószínűség azt fejezi ki, mennyire valószínű egy esemény akkor, ha egy másik eseményről már tudunk valamit. A Bayes-tétel lényege, hogy a korábbi esélyt és az új bizonyíték megbízhatóságát együtt veszi figyelembe, így pontosabb következtetésre juthatunk.",
            "A működés több lépésből áll: először megadjuk a korábbi valószínűséget, majd megvizsgáljuk, mennyire várható az új bizonyíték az adott állítás mellett. Ezután a feltételes valószínűségeket összevetjük, és ezért az új információ módosítja a korábbi becslést. Például tegyük fel, hogy egy orvosi teszt pozitív eredményt ad. Számoljunk azzal, hogy a betegség ritka, ezért a pozitív jelzés önmagában nem jelenti azt, hogy biztosan beteg az illető. A kiinduló gyakoriságot és a teszt hibaarányát együtt kell értelmezni.",
            "Gyakori tévhit, hogy a pozitív teszt pontossága azonos a betegség valószínűségével. Ez nem azt jelenti, hogy a teszt használhatatlan, hanem azt, hogy a tévhit figyelmen kívül hagyja a kiinduló gyakoriságot és a hamis pozitív eredményeket. A gyakorlatban a Bayes-tétel alkalmazható diagnosztikában, spam-szűrésben és gépi tanulásban is. A korlát az, hogy a bemeneti valószínűségek és a feltételezések minősége meghatározza az eredményt; bizonytalan adatokból nem lesz automatikusan biztos következtetés.",
        ]
        generated = {
            "title": "Bayes-tétel: hogyan változtatja meg a bizonyíték a véleményünket?",
            "summary": "A cikk megmutatja, hogyan frissítjük a korábbi valószínűséget új információ alapján.",
            "body": "\n\n".join(paragraphs),
        }
        self.assertTrue(edition_processor.fundamentals_groq_fallback_passes(generated))

    def test_research_frontier_relaxes_sentence_shape_but_keeps_substance(self):
        from world_shards.section_handlers.research_frontier import validate
        source = {}
        generated = {
            "summary": "A kutatás új eredményt mutat be.",
            "novelty": "A módszer új összehasonlítást tesz lehetővé a minták között.",
            "challenge": "A minta korlátozott.",
            "synthesis": "Az eredmény további vizsgálatot indokol.",
        }
        with self.assertRaises(edition_processor.SectionFormatError):
            validate(source, generated)
        self.assertTrue(validate(source, generated, allow_format_deviation=True))
        with self.assertRaises(edition_processor.QualityGateError):
            validate(source, {"summary": "hiányos"}, allow_format_deviation=True)

    def test_world_explorer_relaxes_article_length_but_keeps_place_identity(self):
        from world_shards.section_handlers.world_explorer import validate
        source = {"title": "Cusco Peru", "metadata": {"world_explorer_type": "place"}}
        generated = {
            "title": "Cusco történelmi városa",
            "summary": "Cusco különleges andoki város.",
            "body": ("Cusco történelmi központja és környezete fontos kulturális helyszín. " * 7),
        }
        with self.assertRaises(edition_processor.SectionFormatError):
            validate(source, generated)
        self.assertTrue(validate(source, generated, allow_format_deviation=True))
        generated["title"] = "Egy általános utazási cikk"
        generated["body"] = "A helyszínről szóló szöveg. " * 30
        with self.assertRaises(edition_processor.QualityGateError):
            validate(source, generated, allow_format_deviation=True)

    def test_music_relaxes_recommendation_length_but_keeps_catalogue_identity(self):
        from world_shards.section_handlers.music_of_the_day import validate
        source = {
            "source_url": "https://music.apple.com/us/album/example/123",
            "metadata": {"track_name": "Blue in Green", "artist_name": "Miles Davis"},
        }
        generated = {
            "title": "Miles Davis – Blue in Green",
            "summary": "A dal visszafogott jazzhangulatot teremt.",
            "body": "A felvétel finom hangszínekkel és lassú építkezéssel dolgozik.",
        }
        with self.assertRaises(edition_processor.SectionFormatError):
            validate(source, generated)
        generated["body"] += " " + ("A zenei tér nyugodt és árnyalt. " * 3)
        self.assertTrue(validate(source, generated, allow_format_deviation=True))

    def test_unsolved_relaxes_only_length_and_paragraph_gates_on_second_generation(self):
        from world_shards.section_handlers.unsolved import validate
        source = {
            "title": "Mary Celeste",
            "summary": "The Mary Celeste was found abandoned, with its crew missing.",
            "body": (
                "The ship was found abandoned in the Atlantic Ocean in 1872. The fate of "
                "the crew remains unknown, and no accepted explanation establishes why "
                "they left the vessel. Food and personal belongings remained aboard, "
                "and the ship was still seaworthy. Historians have examined several "
                "possible explanations, but the available evidence does not establish "
                "what happened to the crew."
            ),
        }
        generated = {
            "title": "Mary Celeste",
            "summary": "A legénység eltűnésének rejtélye.",
            "body": "Mi történhetett a legénységgel? " * 5,
        }
        with self.assertRaises(edition_processor.SectionFormatError):
            validate(source, generated, edition_processor.logger)
        self.assertIsNone(
            validate(
                source, generated, edition_processor.logger,
                allow_format_deviation=True,
            )
        )

    def test_unsolved_never_relaxes_case_identity_or_open_question(self):
        from world_shards.section_handlers.unsolved import validate
        generated = {
            "title": "Másik történet",
            "summary": "Egy rövid összefoglaló.",
            "body": "Ez a szöveg nem nevezi meg a konkrét esetet. " * 30,
        }
        with self.assertRaises(edition_processor.QualityGateError):
            validate(
                {
                    "title": "Mary Celeste",
                    "summary": "The crew of the Mary Celeste disappeared.",
                    "body": (
                        "The ship was found abandoned in 1872. The fate of the crew remains "
                        "unknown, and no accepted explanation establishes why they left. "
                        "Food and personal belongings remained aboard. The historical "
                        "evidence leaves several theories open, but none provides a final "
                        "answer. The ship's condition and the circumstances remain disputed."
                    ),
                },
                generated, edition_processor.logger, allow_format_deviation=True,
            )

    def test_unsolved_repair_can_override_groq_model(self):
        with patch.object(ai_gateway, "groq_generate_text", return_value='{"title":"x","summary":"y","body":"z"}') as mocked:
            ai_gateway.set_active_provider("groq", "openai/gpt-oss-120b", "unsolved")
            edition_processor.call_gemini(
                "repair prompt",
                max_output_tokens=1800,
                model_override="openai/gpt-oss-20b",
            )
        self.assertEqual(mocked.call_args.kwargs["model"], "openai/gpt-oss-20b")
        self.assertEqual(mocked.call_args.kwargs["max_tokens"], 1800)

    def test_unsolved_review_ignores_internal_candidate_bookkeeping(self):
        source = {
            "title": "Mary Celeste",
            "summary": "A hajót elhagyottan találták meg.",
            "body": "A legénység eltűnésének oka máig vitatott. " * 12,
            "source_name": "Wikipedia",
            "source_url": "https://en.wikipedia.org/wiki/Mary_Celeste",
            "metadata": {
                "note": "Search result candidate only. Unsolved status has not been independently verified.",
                "candidate_review_required": True,
                "source_provider": "Wikipedia",
                "editorial_open_question": "What happened to the crew?",
            },
        }
        generated = {"title": "Mary Celeste", "summary": "A legénység eltűnése.", "body": "Tények. " * 40}
        response = (
            '{"specific_case":true,"one_clear_open_question":true,'
            '"still_unresolved":true,"thought_provoking":true,'
            '"question":"Mi történt a legénységgel?","reason":"Konkrét, nyitott eset."}'
        )
        with patch.object(edition_processor, "call_gemini", return_value=response) as mocked:
            verdict = edition_processor.review_unsolved_content(source, generated)
        prompt = mocked.call_args.args[0]
        self.assertTrue(verdict["still_unresolved"])
        self.assertNotIn("Unsolved status has not been independently verified", prompt)
        self.assertIn("candidate_review_required kizárólag belső munkafolyamat-jelölés", prompt)
        self.assertIn("Ne követelj külön második forráslinket", prompt)
        self.assertIn("KÖZPONTI NYITOTT KÉRDÉS: What happened to the crew?", prompt)
        self.assertIn("egy eset akkor is megfelel", prompt.casefold())
        self.assertIn("szerkesztett forrás vagy enciklopédikus kivonat", prompt)
        self.assertNotIn("a Wikipedia-cikk hivatkozásokat tartalmazhat", prompt)

    def test_unsolved_length_repair_prompt_targets_three_paragraphs_and_140_words(self):
        prompt = edition_processor.build_unsolved_length_repair_prompt(
            {"title": "D. B. Cooper", "summary": "Egy megoldatlan eltűnés.", "body": "Forrásanyag"},
            {"body": "Túl rövid szöveg."},
        )
        self.assertIn("135–145 magyar szó", prompt)
        self.assertIn("pontosan 3 bekezdést", prompt)
        self.assertIn("nem érte el a minimumot", prompt)

    def test_review_failure_details_counts_real_paragraphs(self):
        details = edition_processor.review_failure_details(
            {"specific_historical_event": False, "reason": "Not accepted"},
            ("specific_historical_event",),
            {"body": "Első bekezdés.\n\nMásodik bekezdés."},
        )
        self.assertIn("specific_historical_event", details)
        self.assertIn("bekezdések: 2", details)

    def test_single_block_article_is_preserved_without_format_repair(self):
        body = " ".join(
            f"Ez a {index}. mondat a témáról szól." for index in range(1, 11)
        )
        normalized = edition_processor.normalize_article_paragraphs(body)
        paragraphs = [part for part in normalized.split("\n\n") if part.strip()]
        self.assertEqual(len(paragraphs), 1)
        self.assertEqual(normalized.split(), body.split())

    def test_strict_editorial_sections_accept_single_paragraph_layout(self):
        body = " ".join(
            f"A {index}. elemzés bemutatja az összefüggést és annak következményeit."
            for index in range(1, 8)
        )
        for section in ("fundamentals", "battlefield", "the_thinker"):
            with self.subTest(section=section):
                normalized = edition_processor.normalize_article_paragraphs(
                    body, section_code=section
                )
                paragraphs = [part for part in normalized.split("\n\n") if part.strip()]
                self.assertEqual(len(paragraphs), 1)
                self.assertEqual(normalized.split(), body.split())

    def test_parse_generated_content_accepts_one_paragraph(self):
        body = " ".join(
            f"A {index}. bekezdés részletesen bemutatja a fogalom működését és jelentőségét."
            for index in range(1, 8)
        )
        generated = {
            "title": "Egy fontos alapfogalom",
            "summary": "A cikk bemutatja a fogalom működését és gyakorlati jelentőségét.",
            "body": body,
        }
        parsed = edition_processor.parse_generated_content(
            __import__("json").dumps(generated), section_code="fundamentals"
        )
        paragraphs = [part for part in parsed["body"].split("\n\n") if part.strip()]
        self.assertEqual(len(paragraphs), 1)

    def test_research_frontier_keeps_additional_sentences_without_retry(self):
        generated = {
            "title": "Egy új kutatási eredmény",
            "summary": (
                "A kutatás új mérési módszert vezet be a jelenség pontosabb vizsgálatához. "
                "Ez az eredmény a korábbi becslések korlátait is megmutatja."
            ),
            "novelty": (
                "A korábbi vizsgálatok kisebb mintákkal dolgoztak. "
                "Ez a kutatás szélesebb adatbázist használ. "
                "Az új módszer összehasonlíthatóbb eredményeket ad. "
                "A hozzájárulás azonban erre a mintára korlátozódik."
            ),
            "challenge": "A módszer általánosíthatóságát nagyobb és változatosabb mintán kell vizsgálni.",
            "synthesis": (
                "Az eredmény pontosítja a jelenségről alkotott képet. "
                "Nem bizonyítja azonban, hogy minden környezetben ugyanígy működik."
            ),
        }
        parsed = edition_processor.parse_generated_content(
            __import__("json").dumps(generated), section_code="research_frontier"
        )
        self.assertEqual(edition_processor.editorial_sentence_count(parsed["summary"]), 2)
        self.assertEqual(edition_processor.editorial_sentence_count(parsed["synthesis"]), 2)
        self.assertTrue(parsed["summary"].endswith("megmutatja."))

    def test_research_sentence_counter_ignores_common_abbreviations(self):
        self.assertEqual(
            edition_processor.editorial_sentence_count(
                "A kutatás például új mérési módszert vezet be, pl. A korábbi becslések "
                "pontosításával jelentős eredményt ad."
            ),
            1,
        )
        self.assertEqual(
            edition_processor.editorial_sentence_count(
                "Az első eredmény meggyőző. A második azonban korlátozza az általánosítást."
            ),
            2,
        )

    def test_positive_review_reason_with_false_flags_is_resolved_without_second_ai_call(self):
        previous = {
            "specific_historical_event": False,
            "date_and_location_grounded": True,
            "reason": "A cikk minden kritériumnak megfelel, a tények pontosak.",
        }
        with patch.object(edition_processor, "call_gemini") as mocked:
            result = edition_processor.reconcile_positive_review_contradiction(
                "battlefield", {"title": "A csata", "body": "Forrás"},
                {"title": "Cikk", "summary": "Összefoglaló", "body": "Szöveg"},
                previous, ("specific_historical_event", "date_and_location_grounded"),
            )
        mocked.assert_not_called()
        self.assertEqual(result["severity"], "MAJOR")
        self.assertFalse(result["specific_historical_event"])

    def test_groq_retries_json_validation_error_without_constrained_json_mode(self):
        first = Mock(status_code=400, text='{"error":{"code":"json_validate_failed"}}')
        second = Mock(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": '{"title":"ok"}'}}]},
        )
        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "test-key", "GROQ_MODEL": "openai/gpt-oss-120b"}),
            patch.object(groq_text, "quota_exhausted", return_value=False),
            patch.object(
                groq_text.requests, "post",
                side_effect=lambda *args, **kwargs: (
                    snapshots.append(copy.deepcopy(kwargs["json"])),
                    first if len(snapshots) == 1 else second,
                )[1],
            ),
            patch.object(groq_text, "record_usage") as telemetry,
        ):
            snapshots = []
            result = groq_text.generate_text("Return a JSON object", max_tokens=100)
        self.assertEqual(result, '{"title":"ok"}')
        self.assertEqual(len(snapshots), 2)
        self.assertIn("response_format", snapshots[0])
        self.assertNotIn("response_format", snapshots[1])
        self.assertEqual(telemetry.call_count, 2)
        retry_event = telemetry.call_args_list[0].kwargs
        self.assertEqual(retry_event["status"], "provider_error")
        self.assertEqual(retry_event["metadata"]["retry_reason"], "json_validate_failed")
        self.assertEqual(retry_event["metadata"]["token_usage"], "unknown")


    def test_section_uses_cloudflare_before_groq_after_gemini(self):
        providers_seen = []

        def attempt(_supabase, _item):
            providers_seen.append(ai_gateway.get_active_provider())
            if ai_gateway.get_active_provider() != "cloudflare":
                raise RuntimeError("A teljes rovatpróbálkozás sikertelen")
            return None

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.object(ai_gateway, "groq_quota_exhausted", return_value=False),
            patch.dict(os.environ, {
                "GROQ_API_KEY": "test-groq-key",
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
                "CLOUDFLARE_TEXT_MODEL": "@cf/zai-org/glm-4.7-flash",
            }),
            patch.object(edition_processor, "_process_item_once", side_effect=attempt),
        ):
            edition_processor.process_item(None, {"section_code": "research_frontier"})

        self.assertEqual(
            providers_seen,
            ["gemini_primary", "gemini_secondary", "cloudflare"],
        )
        self.assertEqual(ai_gateway.get_active_provider(), "gemini_primary")

    def test_cloudflare_is_not_used_when_second_gemini_succeeds(self):
        providers_seen = []

        def attempt(_supabase, _item):
            providers_seen.append(ai_gateway.get_active_provider())
            if ai_gateway.get_active_provider() == "gemini_primary":
                raise RuntimeError("Első Gemini-próba elbukott")

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.dict(os.environ, {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
            }),
            patch.object(edition_processor, "_process_item_once", side_effect=attempt),
        ):
            edition_processor.process_item(None, {"section_code": "agora"})

        self.assertEqual(providers_seen, ["gemini_primary", "gemini_secondary"])


    def test_cloudflare_extracts_glm_chat_completion_content(self):
        class FakeResponse:
            status_code = 200
            def json(self):
                return {
                    "success": True,
                    "result": {
                        "choices": [
                            {"message": {"content": '{"title":"Teszt","summary":"Rövid","body":"Tartalom"}'}}
                        ]
                    },
                }

        with (
            patch.dict(os.environ, {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
                "CLOUDFLARE_TEXT_MODEL": "@cf/zai-org/glm-4.7-flash",
            }),
            patch.object(edition_processor.requests, "post", return_value=FakeResponse()) as post,
        ):
            result = edition_processor.call_cloudflare_text_fallback("Írj JSON-t.")

        self.assertEqual(
            result,
            '{"title":"Teszt","summary":"Rövid","body":"Tartalom"}',
        )
        self.assertEqual(post.call_count, 1)

    def test_cloudflare_default_model_supports_json_mode(self):
        class FakeResponse:
            status_code = 200
            def json(self):
                return {
                    "success": True,
                    "result": {
                        "choices": [
                            {"message": {"content": '{"title":"Teszt","summary":"Rövid","body":"Tartalom"}'}}
                        ]
                    },
                }

        with (
            patch.dict(os.environ, {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
            }, clear=True),
            patch.object(edition_processor.requests, "post", return_value=FakeResponse()) as post,
        ):
            result = edition_processor.call_cloudflare_text_fallback("Írj JSON-t.")

        self.assertIn('"title":"Teszt"', result)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(
            payload["messages"][0]["role"],
            "system",
        )
        self.assertEqual(
            post.call_args.args[0].endswith("/@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
            True,
        )

    def test_cloudflare_quota_marker_uses_budapest_calendar_date(self):
        import json
        import tempfile
        from datetime import datetime as RealDateTime
        from pathlib import Path
        from zoneinfo import ZoneInfo

        local_now = RealDateTime(2026, 12, 4, 23, 30, tzinfo=ZoneInfo("Europe/Budapest"))
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "cloudflare-quota.json"
            with (
                patch.object(ai_gateway, "CLOUDFLARE_QUOTA_MARKER", marker),
                patch.object(
                    ai_gateway,
                    "datetime",
                    Mock(now=Mock(return_value=local_now)),
                ),
            ):
                ai_gateway.mark_cloudflare_quota_exhausted("daily limit reached")
            saved = json.loads(marker.read_text(encoding="utf-8"))
        self.assertEqual(saved["date"], "2026-12-04")

    def test_cloudflare_keeps_legacy_response_shape(self):
        class FakeResponse:
            status_code = 200
            def json(self):
                return {"success": True, "result": {"response": '{"ok":true}'}}

        with (
            patch.dict(os.environ, {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
            }),
            patch.object(edition_processor.requests, "post", return_value=FakeResponse()),
        ):
            result = edition_processor.call_cloudflare_text_fallback("Írj JSON-t.")

        self.assertEqual(result, '{"ok":true}')

    def test_cloudflare_missing_credentials_is_skipped_after_two_gemini_failures(self):
        providers_seen = []

        def attempt(_supabase, _item):
            providers_seen.append(ai_gateway.get_active_provider())
            raise RuntimeError("Próba sikertelen")

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.dict(os.environ, {}, clear=True),
            patch.object(edition_processor, "_process_item_once", side_effect=attempt),
        ):
            with self.assertRaisesRegex(RuntimeError, "egyik AI-szolgáltatóval sem"):
                edition_processor.process_item(None, {"section_code": "battlefield"})

        self.assertEqual(providers_seen, ["gemini_primary", "gemini_secondary"])
        self.assertEqual(ai_gateway.get_active_provider(), "gemini_primary")


    def test_unsolved_generation_uses_one_ai_call_without_json_retry(self):
        raw = {
            "title": "A Mary Celeste rejtélye",
            "summary": "Egy eltűnt legénység máig nyitott története.",
            "body": "\\n\\n".join(["Ez egy tartalmas bekezdés a dokumentált eseményekről." for _ in range(5)]),
        }
        with (
            patch.object(edition_processor, "build_prompt", return_value="UNSOLVED PROMPT"),
            patch.object(edition_processor, "call_gemini", return_value=__import__("json").dumps(raw)) as call,
        ):
            result = edition_processor.generate_content_with_retries(
                "unsolved",
                {"title": "Mary Celeste", "body": "Forrásanyag"},
            )
        self.assertEqual(result["title"], raw["title"])
        self.assertEqual(call.call_count, 1)

    def test_unsolved_prompt_truncates_long_wikipedia_source(self):
        prompt = edition_processor.build_prompt(
            "unsolved",
            {
                "title": "Mary Celeste",
                "summary": "Rövid kivonat",
                "body": "Bizonyított forrásszöveg. " * 1200,
                "source_name": "Wikipedia",
                "source_language": "en",
                "source_url": "https://en.wikipedia.org/wiki/Mary_Celeste",
                "metadata": {},
            },
        )
        self.assertIn("Forráskivonat rövidítve", prompt)
        self.assertLess(len(prompt), 7000)

    def test_unsolved_groq_call_uses_smaller_output_budget(self):
        with patch.object(ai_gateway, "groq_generate_text", return_value='{"ok":true}') as groq:
            ai_gateway.set_active_provider("groq", "openai/gpt-oss-120b", "unsolved")
            edition_processor.call_gemini("UNSOLVED PROMPT")
        self.assertEqual(groq.call_args.kwargs["max_tokens"], 1800)
        self.assertFalse(groq.call_args.kwargs["json_mode"])

    # Regression: model responses can be Python dict literals instead of strict JSON.
    def test_parser_accepts_python_dict_style_model_output_safely(self):
        raw = "{'title': 'Doktori vizsgálat', 'summary': 'Egy rövid, de teljes összefoglaló szöveg.', 'body': 'Ez egy megfelelő hosszúságú magyar vicc.'}"
        parsed = edition_processor.parse_generated_content(raw, section_code="closing")
        self.assertEqual(parsed["title"], "Doktori vizsgálat")
        self.assertIn("magyar vicc", parsed["body"])

    def test_cloudflare_default_model_is_shared_by_provider_chain(self):
        self.assertEqual(
            ai_gateway.CLOUDFLARE_DEFAULT_MODEL,
            "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        )

    def test_unsolved_editorial_gate_requires_specific_open_case_and_exact_length(self):
        verdict = {
            "specific_case": True,
            "still_unresolved": True,
            "thought_provoking": True,
            "question": "Mi történt a legénységgel?",
            "one_clear_open_question": True,
            "reason": "",
        }
        body = " ".join(["bizonyított körülmény"] * 32)
        generated = {"body": body + "\n\n" + body}
        self.assertTrue(edition_processor.unsolved_content_passes(verdict, generated))
        self.assertFalse(
            edition_processor.unsolved_content_passes(
                {**verdict, "still_unresolved": False}, generated
            )
        )
        self.assertFalse(
            edition_processor.unsolved_content_passes(
                verdict, {"body": "Rövid szöveg.\n\nMásodik rövid bekezdés."}
            )
        )

    def test_unsolved_prompt_sets_compact_article_requirements(self):
        prompt = edition_processor.build_prompt(
            "unsolved",
            {
                "title": "Mary Celeste",
                "summary": "A hajó rejtélye",
                "body": "A" * 100,
                "source_url": "https://en.wikipedia.org/wiki/Mary_Celeste",
                "metadata": {},
            },
        )
        self.assertIn("120–160 magyar szó", prompt)
        self.assertIn("2–3 tartalmas bekezdés", prompt)


    def test_gemini_transport_is_delegated_to_gateway_with_schema_and_quota_callback(self):
        class FakeResponse:
            status_code = 200
            text = ""
            def json(self):
                return {
                    "candidates": [{
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": '{"title":"Teszt","summary":"Rövid","body":"Kész."}'}]},
                    }]
                }

        schema = {"type": "OBJECT", "properties": {"title": {"type": "STRING"}}}
        with (
            patch.object(ai_gateway, "_ACTIVE_MODEL", "gemini-test"),
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch.object(ai_gateway, "gemini_quota_exhausted", return_value=False),
            patch.object(edition_processor.requests, "post", return_value=FakeResponse()) as post,
            patch.object(ai_gateway, "mark_http_429") as mark_quota,
        ):
            result = edition_processor.call_gemini(
                "Return JSON", response_schema=schema, max_output_tokens=321
            )

        self.assertIn('"title":"Teszt"', result)
        args, kwargs = post.call_args
        self.assertIn("/gemini-test:generateContent", args[0])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-key")
        self.assertEqual(kwargs["json"]["generationConfig"]["responseSchema"], schema)
        self.assertEqual(kwargs["json"]["generationConfig"]["maxOutputTokens"], 321)
        mark_quota.assert_not_called()

    def test_gemini_daily_quota_response_marks_shared_circuit_breaker(self):
        class QuotaResponse:
            status_code = 429
            text = '{"error":"quota exceeded: free_tier_requests"}'

        with (
            patch.object(ai_gateway, "_ACTIVE_PROVIDER", "gemini_primary"),
            patch.object(ai_gateway, "_ACTIVE_MODEL", "gemini-test"),
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch.object(ai_gateway, "gemini_quota_exhausted", return_value=False),
            patch.object(edition_processor.requests, "post", return_value=QuotaResponse()),
            patch.object(ai_gateway, "mark_http_429") as mark_quota,
        ):
            with self.assertRaisesRegex(RuntimeError, "Gemini API hiba"):
                edition_processor.call_gemini("Return JSON")
        mark_quota.assert_called_once()


    def test_cloudflare_records_each_network_attempt_separately(self):
        class FakeResponse:
            status_code = 200
            headers = {"cf-ray": "cf-success"}
            text = '{"success":true}'
            def json(self):
                return {
                    "success": True,
                    "result": {
                        "response": '{"title":"ok"}',
                        "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
                    },
                }

        timeout_error = ai_gateway.requests.exceptions.Timeout("first request timed out")
        with (
            patch.dict(os.environ, {
                "CLOUDFLARE_ACCOUNT_ID": "test-account",
                "CLOUDFLARE_API_TOKEN": "test-token",
                "CLOUDFLARE_TEXT_MODEL": "@cf/meta/test-model",
            }),
            patch.object(ai_gateway.requests, "post", side_effect=[timeout_error, FakeResponse()]),
            patch.object(ai_gateway.time, "sleep"),
            patch.object(ai_gateway, "record_usage") as telemetry,
        ):
            result = ai_gateway.generate_cloudflare_text("A test prompt")

        self.assertEqual(result, '{"title":"ok"}')
        self.assertEqual(telemetry.call_count, 2)
        failed_attempt = telemetry.call_args_list[0].kwargs
        self.assertEqual(failed_attempt["status"], "provider_error")
        self.assertEqual(failed_attempt["metadata"]["attempt"], 1)
        self.assertEqual(failed_attempt["metadata"]["token_usage"], "unknown")
        successful_attempt = telemetry.call_args_list[1].kwargs
        self.assertEqual(successful_attempt["request_id"], "cf-success")


    def test_gemini_invalid_json_response_is_recorded_as_a_failed_attempt(self):
        class InvalidJsonResponse:
            status_code = 200
            text = "not-json"
            headers = {"x-request-id": "gemini-invalid-json"}
            def raise_for_status(self):
                return None
            def json(self):
                raise ValueError("invalid JSON")

        with (
            patch.object(ai_gateway.requests, "post", return_value=InvalidJsonResponse()),
            patch.object(ai_gateway, "record_usage") as telemetry,
        ):
            with self.assertRaisesRegex(RuntimeError, "érvénytelen JSON"):
                ai_gateway.generate_gemini_text(
                    "A test prompt", api_key="test-key", model_name="test-model"
                )

        telemetry.assert_called_once()
        event = telemetry.call_args.kwargs
        self.assertEqual(event["status"], "provider_error")
        self.assertEqual(event["request_id"], "gemini-invalid-json")
        self.assertTrue(event["metadata"]["response_json_invalid"])
        self.assertEqual(event["metadata"]["token_usage"], "unknown")


if __name__ == "__main__":
    unittest.main()

# World Shards 2.0 AI gateway extraction regression coverage.
