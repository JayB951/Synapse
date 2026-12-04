import unittest
from unittest.mock import patch

from agora_gemini_engine import (
    GeminiClient, GeminiError, build_gemini_commentary_package, select_historical_figures,
    simulate_historical_figure, translate_event_to_hungarian,
)


class FakeClient:
    model = "gemini-3.8-flash"
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
    def generate_json(self, system, payload, schema):
        self.calls.append((system, payload, schema))
        return self.responses.pop(0)


PROFILE = {
    "id": "machiavelli", "name": "Niccolò Machiavelli",
    "role": "politikai gondolkodó", "nationality": "olasz",
    "lifespan": "1469–1527", "domains": ["politikai elmélet"],
    "topics": ["hatalom", "állam"], "core_ideas": ["A politikai cselekvést a hatalom és az intézmények összefüggésében vizsgálta."],
    "works": [{"title": "A fejedelem", "url": "https://example.org/prince"}],
    "limits": "Nem egyszerűsíthető egyetlen közhelyre.",
}
PROFILE2 = {**PROFILE, "id": "montesquieu", "name": "Montesquieu",
    "role": "jogfilozófus", "nationality": "francia",
    "core_ideas": ["A politikai szabadság feltétele a hatalmi ágak elválasztása."]}
EVENT = {
    "event_id": "event-1", "scope": "hungary",
    "representative_title": "Az árrésstop kivezetése",
    "articles": [{"source_name": "Hírforrás", "title": "Az árrésstop kivezetése",
        "url": "https://news.example/item", "published_at": "2026-12-02T06:00:00Z",
        "summary": "A korábbi kormány bevezette az árréskorlátozást; az új kormány a kivezetéséről döntött. A közlemény az intézkedés célját és a kivezetés indokát is ismerteti."}],
}


def position_response(name="A politikai döntés tényleges hatása nem a jelszavakban, hanem az árképzésben mérhető. "
    "A szabályozás a kiskereskedelmi láncok árrését korlátozta, miközben a fogyasztók rövid távú védelmét célozta; "
    "a kivezetés a láncok árképzési mozgásterét növelheti, de a végső árhatás a versenytől és a beszállítói feltételektől függ. "
    "A hír nem bizonyítja, hogy a kivezetés automatikusan alacsonyabb árakat eredményez."):
    return {"position": name,
        "evidence_notes": ["A hír közli a szabályozás célját és a kivezetés indokát."],
        "source_titles": ["A fejedelem"],
        "provocative_question": "Ki viseli a kockázatot, ha a nagy láncok nagyobb árréshez jutnak, de az árak mégsem csökkennek?",
        "historical_disclosure": "Hipotetikus rekonstrukció.",
        "direct_quote_used": False}


VERDICT = {"verdict": "Machiavelli helyesen figyelmeztet arra, hogy a piaci szereplők a szabályozás változását saját alkupozíciójuk erősítésére használhatják, de téved, ha ebből bizonyíték nélkül tudatos összejátszást olvas ki. "
    "Montesquieu érvelése erősebb ott, ahol a szabályozás hatásának mérését és az ellenőrzés fenntartását kéri számon."}

def candidate_response(ids):
    return {"candidate_figure_ids": ids, "internal_rationale": "A jelöltek több eltérő gondolati kapcsolódást fednek le."}


def relevance_response(candidate_ids, selected_ids):
    checks = []
    for figure_id in candidate_ids:
        relevant = figure_id in selected_ids
        checks.append({
            "figure_id": figure_id,
            "is_relevant": relevant,
            "news_connection": (
                "A hír konkrét szabályozási döntése és a profil intézményi hatalomról szóló dokumentált elemzése közvetlen kapcsolatban áll."
                if relevant else "A profil és a hír között nincs kellően közvetlen, bizonyítható gondolati kapcsolat."
            ),
            "opinion_angle": (
                "A döntést a piaci ösztönzők és az intézményi felelősség konkrét következményei alapján ítélné meg."
                if relevant else "A kapcsolat csak általános és nem adna sajátos véleményt a konkrét hírről."
            ),
            "supporting_profile_fields": ["core_ideas"] if relevant else [],
        })
    return {"relevance_checks": checks, "selected_figure_ids": selected_ids,
            "internal_rationale": "A kiválasztott két jelölt közvetlenül kapcsolódik a hírhez."}


class TwoVoiceAgoraTests(unittest.TestCase):
    def test_selector_requires_exactly_two_distinct_catalogue_people(self):
        client = FakeClient([candidate_response(["machiavelli", "montesquieu"]), relevance_response(["machiavelli", "montesquieu"], ["machiavelli", "montesquieu"])])
        result = select_historical_figures(EVENT, {"figures": [PROFILE, PROFILE2]}, client)
        self.assertEqual(result["selected_count"], 2)
        self.assertEqual({x["figure_id"] for x in result["figures"]}, {"machiavelli", "montesquieu"})

    def test_selector_sends_only_top_sixteen_compact_event_matched_profiles(self):
        fillers = [
            {**PROFILE, "id": f"filler_{index}", "name": f"Filler {index}",
             "keywords": ["teljesen más téma"]}
            for index in range(8)
        ]
        machiavelli = {**PROFILE, "keywords": ["hatalom", "állam"]}
        montesquieu = {**PROFILE2, "keywords": ["hatalmi ágak", "jogállam"]}
        event = {
            **EVENT,
            "representative_title": "Alkotmányos hatalmi ágak és állami döntés",
            "articles": [{"title": "Jogállam és hatalommegosztás",
                          "summary": "A hatalmi ágak ellenőrzése és az állami felelősség.",
                          "url": "https://news.example/item"}],
        }
        candidate_ids = ["machiavelli", "montesquieu", "filler_0", "filler_1", "filler_2"]
        client = FakeClient([
            candidate_response(candidate_ids),
            relevance_response(candidate_ids, ["machiavelli", "montesquieu"]),
        ])
        result = select_historical_figures(
            event, {"figures": [*fillers, machiavelli, montesquieu]}, client
        )
        submitted = client.calls[0][1]["historical_name_index"]
        submitted_ids = {item["id"] for item in submitted}
        self.assertLessEqual(len(submitted), 16)
        self.assertTrue(all(set(item).issubset({"id", "name", "role", "domains", "topics"}) for item in submitted))
        self.assertTrue({"machiavelli", "montesquieu"}.issubset(submitted_ids))
        detailed = client.calls[1][1]["candidate_profiles"]
        self.assertTrue(all(len(item.get("core_ideas", [])) <= 1 for item in detailed))
        self.assertTrue(all(len(value) <= 100 for item in detailed for value in item.get("core_ideas", [])))
        self.assertEqual(result["selected_count"], 2)

    def test_selector_falls_back_to_ranked_profiles_for_malformed_ai_selection(self):
        client = FakeClient([{"candidate_figure_ids": ["machiavelli", "montesquieu", "machiavelli"], "internal_rationale": ""}, relevance_response(["machiavelli", "montesquieu"], ["machiavelli", "montesquieu"])])
        result = select_historical_figures(EVENT, {"figures": [PROFILE, PROFILE2]}, client)
        self.assertEqual(result["selected_count"], 2)
        self.assertEqual(
            {item["figure_id"] for item in result["figures"]},
            {"machiavelli", "montesquieu"},
        )
        self.assertEqual(len(client.calls), 2)

    def test_recent_people_are_rotated_when_two_fresh_candidates_exist(self):
        fresh = [{**PROFILE, "id": "cicero"}, {**PROFILE2, "id": "aristotle"}]
        client = FakeClient([
            candidate_response(["cicero", "aristotle"]),
            relevance_response(["cicero", "aristotle"], ["cicero", "aristotle"]),
        ])
        result = select_historical_figures(EVENT, {"figures": [PROFILE, PROFILE2, *fresh]}, client,
            recent_figure_ids=["machiavelli", "montesquieu"])
        self.assertEqual({x["figure_id"] for x in result["figures"]}, {"cicero", "aristotle"})
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(
            {item["id"] for item in client.calls[0][1]["historical_name_index"]},
            {"cicero", "aristotle"},
        )

    def test_selector_keeps_two_names_when_relevance_provider_fails(self):
        class BrokenRelevanceClient(FakeClient):
            def generate_json(self, system, payload, schema):
                self.calls.append((system, payload, schema))
                if len(self.calls) == 1:
                    return candidate_response(["machiavelli", "montesquieu"])
                raise GeminiError("all relevance providers unavailable")

        result = select_historical_figures(
            EVENT, {"figures": [PROFILE, PROFILE2]},
            BrokenRelevanceClient([])
        )
        self.assertEqual(result["selected_count"], 2)
        self.assertEqual(len(result["figures"]), 2)
        self.assertTrue(result["selection_policy"]["forced_fill"])
        self.assertTrue(all(
            item["relevance_check"]["connection_type"] == "indirect_analytical_lens"
            for item in result["figures"]
        ))
        self.assertTrue(all(
            item["relevance_check"]["is_relevant"] is False
            for item in result["figures"]
        ))

    def test_simulator_returns_one_concrete_position_and_no_three_part_sections(self):
        client = FakeClient([position_response()])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertIn("árrését", result["position"])
        self.assertEqual(result["figure_id"], "machiavelli")
        self.assertNotIn("sections", result)
        self.assertTrue(result["historical_source_urls"])

    def test_invalid_normal_opinion_is_rejected_for_the_emergency_path(self):
        invalid = position_response()
        invalid["provocative_question"] = "Miért?"
        client = FakeClient([invalid])
        with self.assertRaises(GeminiError):
            simulate_historical_figure(EVENT, PROFILE, client)
        self.assertEqual(len(client.calls), 1)

    def test_normal_opinion_does_not_silently_turn_into_generic_fallback(self):
        invalid = position_response()
        invalid["direct_quote_used"] = True
        with self.assertRaises(GeminiError):
            simulate_historical_figure(EVENT, PROFILE, FakeClient([invalid]))

    def test_package_contains_two_positions_and_one_short_verdict(self):
        selection = {"figures": [
            {**PROFILE, "figure_id": "machiavelli"},
            {**PROFILE2, "figure_id": "montesquieu"},
        ]}
        client = FakeClient([position_response(), position_response("A másik álláspont a piaci verseny tényleges működését hangsúlyozza. "
            "Az árréskorlátozás átmenetileg védhette a vásárlókat, de tartósan torzíthatja a kínálati döntéseket és a beszállítói kapcsolatokat. "
            "A kivezetés önmagában még nem bizonyítja, hogy a verseny visszaállítja a fogyasztói előnyöket.") , VERDICT])
        package = build_gemini_commentary_package(EVENT, selection, client)
        self.assertEqual(package["figure_count"], 2)
        self.assertEqual(package["commentary_count"], 2)
        self.assertEqual(package["debate_count"], 1)
        self.assertEqual(len(package["briefs"]), 2)
        self.assertEqual(len(client.calls), 3)
        self.assertIn("Montesquieu", package["verdict"])


    def test_debate_accepts_natural_one_or_two_paragraph_length_without_word_limit(self):
        long_verdict = (
            "Machiavelli érvelése ott erős, hogy a döntés mögötti ösztönzőket és a tényleges hatalmi érdekeket "
            "kéri számon, de a piaci szereplők szándékairól nem következtethet többre annál, amit a hír bizonyít. "
            "Montesquieu álláspontja meggyőzőbb az ellenőrzés és az intézményi korlátok kérdésében, ugyanakkor "
            "önmagában az ellenőrzés sem garantálja, hogy a szabályozás a fogyasztók javára működik." + chr(10) + chr(10) +
            "A vita valódi tétje ezért nem az, hogy állam vagy piac, hanem hogy a döntés következményei "
            "átláthatók és számonkérhetők maradnak-e. A közölt információk alapján egyik fél sem zárhatja le "
            "a kérdést: a kivezetés utáni árak, a beszállítói feltételek és a verseny tényleges alakulása "
            "mutatja majd meg, kinek az érvelése állta ki a valóság próbáját."
        )
        from agora_gemini_engine import build_inter_persona_debate
        client = FakeClient([{"verdict": long_verdict}])
        briefs = [
            {"figure_id": "machiavelli", "figure_name": "Machiavelli",
             "historical_basis": {"core_ideas": PROFILE["core_ideas"]}, "position": position_response()["position"]},
            {"figure_id": "montesquieu", "figure_name": "Montesquieu",
             "historical_basis": {"core_ideas": PROFILE2["core_ideas"]}, "position": position_response()["position"]},
        ]
        result = build_inter_persona_debate(EVENT, briefs, [PROFILE, PROFILE2], client)
        self.assertEqual(result, long_verdict)
        self.assertIn("egy vagy két", client.calls[0][0])

    def test_debate_rejects_more_than_two_paragraphs(self):
        from agora_gemini_engine import build_inter_persona_debate
        client = FakeClient([{"verdict": "Első bekezdés." + chr(10) + chr(10) + "Második bekezdés." + chr(10) + chr(10) + "Harmadik bekezdés."}])
        briefs = [
            {"figure_id": "machiavelli", "figure_name": "Machiavelli", "position": "Vélemény",
             "historical_basis": {"core_ideas": []}},
            {"figure_id": "montesquieu", "figure_name": "Montesquieu", "position": "Másik vélemény",
             "historical_basis": {"core_ideas": []}},
        ]
        with self.assertRaises(GeminiError):
            build_inter_persona_debate(EVENT, briefs, [PROFILE, PROFILE2], client)

    def test_package_rejects_three_people(self):
        selection = {"figures": [{**PROFILE, "figure_id": "machiavelli"},
            {**PROFILE2, "figure_id": "montesquieu"}, {**PROFILE, "figure_id": "third"}]}
        with self.assertRaises(GeminiError):
            build_gemini_commentary_package(EVENT, selection, FakeClient([]))

    def test_translation_keeps_event_and_all_article_titles(self):
        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "Summary one"}, {"title": "Second", "summary": "Summary two"}]}
        response = {"event_title_hu": "Világesemény", "articles": [
            {"title_hu": "Első", "summary_hu": "Első összefoglaló"},
            {"title_hu": "Második", "summary_hu": "Második összefoglaló"}]}
        result = translate_event_to_hungarian(event, FakeClient([response]))
        self.assertEqual(result["language"], "hu")
        self.assertEqual(len(result["articles"]), 2)

    def test_translation_uses_first_translated_article_when_event_headline_is_omitted(self):
        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "Summary one"},
            {"title": "Second", "summary": "Summary two"}]}
        response = {"articles": [
            {"title_hu": "Első magyar cím", "summary_hu": "Első magyar összefoglaló"},
            {"title_hu": "Második magyar cím", "summary_hu": "Második magyar összefoglaló"}]}
        result = translate_event_to_hungarian(event, FakeClient([response]))
        self.assertEqual(result["event_title"], "Első magyar cím")
        self.assertEqual(result["language"], "hu")
        self.assertEqual(len(result["articles"]), 2)


class CloudflareQuotaFallbackTests(unittest.TestCase):
    def test_existing_quota_breaker_routes_agora_to_cloudflare_without_gemini_call(self):
        class Response:
            status_code = 200
            text = ""

            def raise_for_status(self):
                return None

            def json(self):
                return {"success": True, "result": {"response": '{"selected_figure_ids":["machiavelli","montesquieu"],"internal_rationale":"Two distinct perspectives."}'}}

        class Session:
            def __init__(self):
                self.calls = []

            def post(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return Response()

        session = Session()
        with patch.dict("os.environ", {
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-token",
            "CLOUDFLARE_TEXT_MODEL": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        }), patch("agora_gemini_engine.gemini_quota_exhausted", return_value=True):
            client = GeminiClient(api_key="test-gemini-key", session=session)
            result = client.generate_json("Return JSON.", {"topic": "test"}, {"type": "OBJECT"})

        self.assertEqual(result["selected_figure_ids"], ["machiavelli", "montesquieu"])
        self.assertEqual(len(session.calls), 1)
        self.assertIn("/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast", session.calls[0][0])
        self.assertTrue(session.calls[0][1]["headers"]["Authorization"].startswith("Bearer "))
        self.assertTrue(client.last_used_model.startswith("cloudflare:"))

    def test_transient_gemini_outage_routes_to_cloudflare_after_both_models_fail(self):
        class Response:
            def __init__(self, status_code, payload=None, text=""):
                self.status_code = status_code
                self._payload = payload or {}
                self.text = text

            def json(self):
                return self._payload

            def raise_for_status(self):
                return None

        class Session:
            def __init__(self):
                self.calls = []

            def post(self, url, **kwargs):
                self.calls.append(url)
                if "/ai/run/" in url:
                    return Response(200, {"success": True, "result": {
                        "response": '{"selected_figure_ids":["machiavelli","montesquieu"],"internal_rationale":"Two distinct perspectives."}'
                    }})
                return Response(503, text='{"error":"temporarily unavailable"}')

        session = Session()
        with patch.dict("os.environ", {
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-token",
            "CLOUDFLARE_TEXT_MODEL": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        }), patch("agora_gemini_engine.gemini_quota_exhausted", return_value=False), patch(
            "agora_gemini_engine.MAX_ATTEMPTS", 1
        ):
            client = GeminiClient(
                api_key="test-gemini-key", model="gemini-primary",
                fallback_model="gemini-fallback", session=session,
            )
            result = client.generate_json("Return JSON.", {"topic": "test"}, {"type": "OBJECT"})

        self.assertEqual(result["selected_figure_ids"], ["machiavelli", "montesquieu"])
        self.assertEqual(len(session.calls), 3)
        self.assertIn("/ai/run/", session.calls[-1])
        self.assertTrue(client.last_used_model.startswith("cloudflare:"))

    def test_cloudflare_can_run_when_gemini_key_is_missing(self):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"success": True, "result": {"response": '{"ok":true}'}}

        class Session:
            def post(self, url, **kwargs):
                return Response()

        with patch.dict("os.environ", {
            "GEMINI_API_KEY": "",
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-token",
        }):
            client = GeminiClient(api_key="", session=Session())
            self.assertEqual(
                client.generate_json("Return JSON.", {}, {"type": "OBJECT"}),
                {"ok": True},
            )


class CloudflareJsonRecoveryTests(unittest.TestCase):
    def _parse_cloudflare(self, raw):
        class Response:
            def raise_for_status(self):
                return None
            def json(self):
                return {"success": True, "result": {"response": raw}}
        class Session:
            def post(self, url, **kwargs):
                return Response()
        with patch.dict("os.environ", {
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-token",
        }), patch("agora_gemini_engine.gemini_quota_exhausted", return_value=True):
            client = GeminiClient(api_key="test-gemini-key", session=Session())
            return client.generate_json("Return one JSON object.", {}, {"type": "OBJECT"})

    def test_recovers_python_single_quoted_dictionary(self):
        raw = "{'selected_figure_ids': ['machiavelli', 'montesquieu'], 'internal_rationale': 'Two perspectives.'}"
        result = self._parse_cloudflare(raw)
        self.assertEqual(result["selected_figure_ids"], ["machiavelli", "montesquieu"])

    def test_extracts_json_from_markdown_and_surrounding_text(self):
        fence = chr(96) * 3
        json_object = '{"selected_figure_ids":["machiavelli","montesquieu"],"internal_rationale":"Two perspectives."}'
        raw = "Result follows:" + chr(10) + fence + "json" + chr(10) + json_object + chr(10) + fence + chr(10) + "Done."
        result = self._parse_cloudflare(raw)
        self.assertEqual(result["internal_rationale"], "Two perspectives.")

    def test_recovers_unquoted_keys_and_single_quoted_values(self):
        raw = "{selected_figure_ids: ['machiavelli', 'montesquieu'], internal_rationale: 'Two perspectives.'}"
        result = self._parse_cloudflare(raw)
        self.assertEqual(len(result["selected_figure_ids"]), 2)
        self.assertEqual(result["internal_rationale"], "Two perspectives.")



class RelevanceGateFailoverTests(unittest.TestCase):
    def test_incomplete_cloudflare_relevance_gate_gets_one_groq_retry(self):
        profiles = [
            {
                "id": f"figure_{index}",
                "name": f"Historical Figure {index}",
                "role": "gondolkodó",
                "nationality": "nemzetközi",
                "domains": ["politika", "társadalom"],
                "topics": ["intézmények", "hatalom"],
                "core_ideas": ["A politikai intézmények ellenőrzése és a hatalmi egyensúly alapvető kérdés."],
                "perspective_breadth": ["A társadalmi és intézményi következményeket együtt vizsgálja."],
                "decision_lens": ["A döntések következményeit és az elszámoltathatóságot méri."],
                "values_under_conflict": ["szabadság", "rend"],
                "cross_domain_relevance": ["politika", "gazdaság"],
                "modern_applications": ["intézményi ellenőrzés"],
                "works": [{"title": f"Documented work {index}", "url": f"https://history.example/{index}"}],
            }
            for index in range(8)
        ]
        candidate_response = {
            "candidate_figure_ids": [item["id"] for item in profiles],
            "internal_rationale": "A jelöltek a hír intézményi konfliktusához kapcsolódnak.",
        }
        groq_response = {
            "relevance_checks": [
                {
                    "figure_id": item["id"],
                    "is_relevant": True,
                    "news_connection": (
                        "A hír konkrét intézményi ellenőrzési konfliktusa összekapcsolható "
                        "a személy dokumentált hatalomelméleti gondolataival."
                    ),
                    "opinion_angle": (
                        "A döntés elszámoltathatóságát és a hatalmi egyensúly következményeit "
                        "kell számon kérni a nyilvánosság előtt."
                    ),
                    "supporting_profile_fields": ["core_ideas"],
                }
                for item in profiles
            ],
            "selected_figure_ids": ["figure_0", "figure_1"],
            "internal_rationale": "Két különböző, ellenőrzött szempont.",
        }

        class Client:
            def __init__(self):
                self.calls = 0
                self.groq_calls = 0

            def generate_json(self, system, payload, schema):
                self.calls += 1
                return candidate_response if self.calls == 1 else {"relevance_checks": "malformed"}

            def _generate_groq_json(self, system, payload):
                self.groq_calls += 1
                return groq_response

        client = Client()
        with patch("agora_gemini_engine.match_figure", return_value={"score": 0}), patch("agora_gemini_engine._broad_profile_score", return_value=0), patch("agora_gemini_engine.groq_configured", return_value=True), patch("agora_gemini_engine.groq_quota_exhausted", return_value=False):
            result = select_historical_figures(
                EVENT, {"figures": profiles}, client
            )

        self.assertEqual(client.groq_calls, 1)
        self.assertEqual(result["selected_count"], 2)
        self.assertEqual(
            [item["figure_id"] for item in result["figures"]],
            ["figure_0", "figure_1"],
        )


if __name__ == "__main__":
    unittest.main()
