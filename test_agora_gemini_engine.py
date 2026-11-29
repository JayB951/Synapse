import unittest
from unittest.mock import Mock

import requests

from agora_news_selection import (
    INTERNATIONAL_NEWS_SYSTEM,
    select_hungarian_news_event,
    select_international_news_event,
)
from agora_gemini_engine import (
    GeminiClient,
    GeminiError,
    build_gemini_commentary_package,
    select_historical_figures,
    simulate_historical_figure,
    translate_event_to_hungarian,
    _ensure_four_compound_sentences,
    _validate_long_form_commentary,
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
    "id": "machiavelli",
    "name": "Niccolò Machiavelli",
    "lifespan": "1469–1527",
    "era": "reneszánsz Itália",
    "domains": ["political_theory", "statecraft"],
    "topics": ["power", "governance", "diplomacy"],
    "core_ideas": ["A politikai cselekvést a hatalom és az intézmények összefüggésében vizsgálta."],
    "works": [
        {"title": "A fejedelem", "url": "https://example.org/prince", "type": "primary_text"},
        {"title": "Beszélgetések", "url": "https://example.org/discourses", "type": "primary_text"},
    ],
    "limits": "Nem egyszerűsíthető egyetlen közhelyre.",
}
EVENT = {
    "event_id": "event-1",
    "scope": "hungary",
    "representative_title": "Alkotmányos és hatalmi válság",
    "articles": [{"source_name": "Hírforrás", "title": "A mai esemény", "url": "https://news.example/item",
                  "published_at": "2026-11-26T10:00:00Z", "summary": "Ellenőrzött tényösszefoglaló."}],
}


def simulation_response():
    return {
        "sections": [
            {"id": "interpretation", "draft_text": "A politikai intézmények működését a hatalmi viszonyok felől értelmezi, mert a válságok idején különösen láthatóvá válik, hogy a szabályok mennyire korlátozzák a vezetőket. A közösség biztonsága nem pusztán a döntéshozók szándékától függ, hanem attól is, hogy az intézmények képesek-e ellenőrizni egymást. Amikor a felelősségi körök világosak, a hibák feltárása gyorsabbá válik, és a közbizalom is könnyebben helyreáll. Ezért a történelmi tanulság az, hogy a rend tartósságát nem az erő, hanem az elszámoltatható intézményrendszer biztosítja.",
             "evidence_notes": ["A politikai intézményekről szóló elemzéshez kapcsolódik."],
             "source_titles": ["A fejedelem"]},
            {"id": "consequences", "draft_text": "A következményeket a hatalom stabilitása és az intézmények ellenálló képessége felől vizsgálja, mert egyetlen rossz döntés hatása messze túlterjedhet az adott eseményen. Ha a felelősség elmosódik, akkor a hibák ismétlődnek, miközben a polgárok egyre kevésbé bíznak a közös szabályokban. A válság így nemcsak közvetlen károkat okoz, hanem az intézményi együttműködést is gyengítheti. Ugyanakkor a következmények mérsékelhetők, ha a döntések indokai nyilvánosak, és a korrekció lehetősége minden érintett számára biztosított.",
             "evidence_notes": ["A fejedelemségek és politikai rend elemzése releváns."],
             "source_titles": ["A fejedelem"]},
            {"id": "response", "draft_text": "A megoldásnál a politikai célokat az intézményi korlátokkal együtt kell mérlegelni, mert a gyors cselekvés önmagában még nem garantál jó eredményt. A vezetőknek világos felelősséget kell vállalniuk, miközben független ellenőrzésnek is működnie kell. Az intézmények akkor őrzik meg hitelességüket, ha a szabályokat a nehéz helyzetekben is következetesen alkalmazzák, és a hibák kijavítása nem válik politikai presztízskérdéssé. Ezért a tartós megoldás az átláthatóság, az együttműködés és a számonkérhetőség összehangolása lehet.",
             "evidence_notes": ["A mű politikai cselekvésről szóló gondolatmenete releváns."],
             "source_titles": ["Beszélgetések"]},
        ],
        "historical_disclosure": "Hipotetikus rekonstrukció.",
        "provocative_question": "Ha a döntéshozók saját biztonságukat a közjó elé helyezik, milyen jogon várnak engedelmességet az állampolgároktól?",
        "direct_quote_used": False,
    }


class FakeGeminiResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self.payload = payload or {}
        self.text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self):
        return self.payload


class GeminiModelFallbackTests(unittest.TestCase):
    def test_primary_503_uses_configured_fallback_model(self):
        session = Mock()
        session.post.side_effect = [
            FakeGeminiResponse(503, text="temporarily unavailable"),
            FakeGeminiResponse(200, {
                "candidates": [{
                    "content": {"parts": [{"text": '{"ok": true}'}]}
                }]
            }),
        ]
        client = GeminiClient(
            api_key="test-key",
            model="gemini-3.8-flash",
            fallback_model="gemini-3.5-flash-lite",
            session=session,
            sleep=lambda _: None,
        )
        result = client.generate_json("system", {"test": True}, {})
        self.assertEqual(result, {"ok": True})
        self.assertEqual(client.last_used_model, "gemini-3.5-flash-lite")
        self.assertIn("gemini-3.8-flash", session.post.call_args_list[0].args[0])
        self.assertIn("gemini-3.5-flash-lite", session.post.call_args_list[1].args[0])

    def test_primary_network_timeout_uses_configured_fallback_model(self):
        session = Mock()
        session.post.side_effect = [
            requests.Timeout("read timed out"),
            FakeGeminiResponse(200, {
                "candidates": [{
                    "content": {"parts": [{"text": '{"ok": true}'}]}
                }]
            }),
        ]
        client = GeminiClient(
            api_key="test-key",
            model="gemini-3.8-flash",
            fallback_model="gemini-3.5-flash-lite",
            session=session,
            sleep=lambda _: None,
        )
        self.assertEqual(
            client.generate_json("system", {}, {}),
            {"ok": True},
        )
        self.assertEqual(client.last_used_model, "gemini-3.5-flash-lite")


class InternationalNewsSelectionTests(unittest.TestCase):
    def test_selects_only_an_id_from_the_candidate_list(self):
        candidates = [
            {"event_id": "sport", "scope": "international",
             "representative_title": "Champions League final result",
             "articles": [{"title": "The final", "summary": "A football result."}]},
            {"event_id": "world", "scope": "international",
             "representative_title": "Major international climate agreement",
             "articles": [{"title": "Countries reach climate agreement",
                           "summary": "A multi-country agreement changes emissions commitments."}]},
        ]
        client = FakeClient([{
            "selected_event_id": "world",
            "internal_rationale": "Nemzetközi, hosszú távú következményekkel járó fejlemény.",
            "excluded_candidates": [{"event_id": "sport", "reason": "Sporthír."}],
        }])
        result = select_international_news_event(candidates, client)
        self.assertEqual(result["selected_event_id"], "world")
        self.assertEqual(result["status"], "selected")
        self.assertIn("Sport minden formája", client.calls[0][0])
        self.assertIn("Duran Duran", client.calls[0][0])
        self.assertIn("Budapest XII. kerület", client.calls[0][0])
        self.assertIn("kizárólag magyarországi", client.calls[0][0].lower())

    def test_empty_selection_is_a_valid_editorial_decision(self):
        client = FakeClient([{
            "selected_event_id": "",
            "internal_rationale": "A jelöltek egyike sem éri el a hírértékküszöböt.",
            "excluded_candidates": [],
        }])
        result = select_international_news_event(
            [{"event_id": "local", "scope": "international",
              "representative_title": "Budapest district council meeting"}],
            client,
        )
        self.assertEqual(result["status"], "no_qualifying_news")
        self.assertEqual(result["selected_event_id"], "")

    def test_rejects_an_event_id_not_in_the_candidate_list(self):
        client = FakeClient([{
            "selected_event_id": "invented",
            "internal_rationale": "not allowed",
            "excluded_candidates": [],
        }])
        with self.assertRaises(GeminiError):
            select_international_news_event(
                [{"event_id": "real", "representative_title": "Real event"}],
                client,
            )

    def test_empty_candidate_list_does_not_call_gemini(self):
        client = FakeClient([])
        result = select_international_news_event([], client)
        self.assertEqual(result["status"], "no_candidates")
        self.assertEqual(client.calls, [])


class HungarianNewsSelectionTests(unittest.TestCase):
    def test_selects_hungarian_event_using_editorial_merit_not_political_quota(self):
        client = FakeClient([{
            "selected_event_id": "hu-story",
            "internal_rationale": "Közérdekű, több forrásból megerősített fejlemény.",
            "excluded_candidates": [],
        }])
        result = select_hungarian_news_event([
            {"event_id": "hu-story", "scope": "hungary",
             "representative_title": "Jelentős egészségügyi fejlesztés"},
        ], client)
        self.assertEqual(result["status"], "selected")
        self.assertIn("Nincs politikai kvóta", client.calls[0][0])
        self.assertIn("jelentős magyar vonatkozású", client.calls[0][0])


class GeminiEngineTests(unittest.TestCase):
    def test_selector_uses_catalog_ids_and_internal_rationale(self):
        client = FakeClient([{
            "selected_figure_ids": ["machiavelli", "aristotle", "cicero"],
            "internal_rationale": "A releváns intézményi és hatalmi gondolkodás miatt.",
        }])
        catalog = {"figures": [PROFILE, {**PROFILE, "id": "aristotle", "name": "Arisztotelész"},
                               {**PROFILE, "id": "cicero", "name": "Cicero"}]}
        result = select_historical_figures(EVENT, catalog, client)
        self.assertEqual(result["selected_count"], 3)
        self.assertEqual(result["figures"][0]["figure_id"], "machiavelli")
        self.assertEqual(result["figures"][0]["selection_rationale_internal"], "A releváns intézményi és hatalmi gondolkodás miatt.")

    def test_selector_retries_with_recent_figures_excluded_when_alternatives_exist(self):
        catalog = {"figures": [
            PROFILE,
            {**PROFILE, "id": "aristotle", "name": "Arisztotelész"},
            {**PROFILE, "id": "cicero", "name": "Cicero"},
            {**PROFILE, "id": "plato", "name": "Platón"},
        ]}
        client = FakeClient([
            {"selected_figure_ids": ["machiavelli", "aristotle", "cicero"],
             "internal_rationale": "Első választás."},
            {"selected_figure_ids": ["aristotle", "cicero", "plato"],
             "internal_rationale": "Friss szereplők."},
        ])
        result = select_historical_figures(
            EVENT, catalog, client, recent_figure_ids={"machiavelli"}
        )
        self.assertEqual(
            [item["figure_id"] for item in result["figures"]],
            ["aristotle", "cicero", "plato"],
        )
        self.assertEqual(len(client.calls), 2)
        self.assertIn("machiavelli", client.calls[1][1]["excluded_figure_ids"])

    def test_selector_fails_closed_when_rotation_retry_still_repeats_recent_people(self):
        catalog = {"figures": [
            PROFILE,
            {**PROFILE, "id": "aristotle", "name": "Arisztotelész"},
            {**PROFILE, "id": "cicero", "name": "Cicero"},
            {**PROFILE, "id": "plato", "name": "Platón"},
        ]}
        client = FakeClient([
            {"selected_figure_ids": ["machiavelli", "aristotle", "cicero"],
             "internal_rationale": "Első választás."},
            {"selected_figure_ids": ["machiavelli", "aristotle", "plato"],
             "internal_rationale": "Hibás ismétlés."},
            {"selected_figure_ids": ["machiavelli", "cicero", "plato"],
             "internal_rationale": "Második hibás ismétlés."},
        ])
        with self.assertRaisesRegex(GeminiError, "két javító kísérlet"):
            select_historical_figures(
                EVENT, catalog, client, recent_figure_ids={"machiavelli"}
            )

    def test_selector_rejects_duplicate_or_unknown_ids(self):
        client = FakeClient([{"selected_figure_ids": ["machiavelli", "machiavelli"],
                              "internal_rationale": "duplicate"}])
        with self.assertRaises(GeminiError):
            select_historical_figures(EVENT, {"figures": [PROFILE]}, client)

    def test_simulator_returns_three_coherent_dimensions_with_catalog_sources(self):
        client = FakeClient([simulation_response()])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertEqual([item["id"] for item in result["sections"]],
                         ["interpretation", "consequences", "response"])
        self.assertTrue(all(item["source_urls"] for item in result["sections"]))
        self.assertTrue(result["mandatory_disclosures"]["hypothetical_reconstruction"])
        self.assertFalse(result["mandatory_disclosures"]["direct_quote_used"])

    def test_simulator_prompt_demands_persona_specific_critical_analysis(self):
        client = FakeClient([simulation_response()])
        simulate_historical_figure(EVENT, PROFILE, client)
        system, payload, _ = client.calls[0]
        self.assertIn("NE elégedj meg azzal", system)
        self.assertIn("kemény és vitatható ítéletet", system)
        self.assertIn("Machiavelli", system)
        self.assertIn("valódi nézőpontkülönbség", system)
        self.assertIn("editorial_depth_requirements", payload)
        self.assertIn("bizonyítatlan jogsértést", " ".join(payload["editorial_depth_requirements"]))

    def test_simulator_regenerates_short_commentary_before_failing(self):
        invalid = simulation_response()
        invalid["sections"][0]["draft_text"] = "Ez egy túl rövid mondat."
        client = FakeClient([invalid, simulation_response()])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(len(result["sections"]), 3)

    def test_simulator_uses_second_repair_when_first_repair_is_still_short(self):
        invalid_first = simulation_response()
        invalid_first["sections"][0]["draft_text"] = "Ez egy túl rövid mondat."
        invalid_second = simulation_response()
        invalid_second["sections"][1]["draft_text"] = "Ez még mindig túl rövid. Nincs elég tartalom."
        client = FakeClient([invalid_first, invalid_second, simulation_response()])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(len(result["sections"]), 3)

    def test_news_source_urls_keep_valid_http_and_https_links(self):
        event = {
            **EVENT,
            "articles": EVENT["articles"] + [{
                "source_name": "Másik kiadó",
                "title": "Második forrás",
                "url": "http://news.example/second",
                "published_at": "2026-11-26T10:00:00Z",
                "summary": "Második ellenőrző forrás.",
            }],
        }
        result = simulate_historical_figure(event, PROFILE, FakeClient([simulation_response()]))
        self.assertIn("http://news.example/second", result["sections"][0]["news_source_urls"])

    def test_simple_fourth_sentence_is_strengthened_without_regeneration(self):
        response = simulation_response()
        response["sections"][0]["draft_text"] = (
            "A döntés azért fontos, mert a történelmi környezet meghatározta a lehetséges választásokat, a szereplők mozgásterét és a korabeli intézményi lehetőségeket. "
            "A közösség biztonsága nemcsak az egyéni szándékoktól függ, hanem az intézmények együttműködésétől is. "
            "A folyamat akkor válik érthetővé, ha a korábbi tapasztalatokat is figyelembe vesszük. "
            "A változás a későbbi intézményi működés szempontjából is jelentős."
        )
        client = FakeClient([response])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertEqual(len(client.calls), 1)
        _validate_long_form_commentary(
            result["sections"][0]["draft_text"], "Teszt személy", "interpretation"
        )

    def test_simulator_derives_missing_evidence_notes_from_catalogue(self):
        response = simulation_response()
        response["sections"][0]["evidence_notes"] = []
        response["sections"][0]["source_titles"] = []
        client = FakeClient([response])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(result["sections"][0]["evidence_notes"])
        self.assertTrue(result["sections"][0]["source_urls"])

    def test_simulator_replaces_unlisted_historical_source_with_catalogue_source(self):
        response = simulation_response()
        response["sections"][0]["source_titles"] = ["Kitalált mű"]
        result = simulate_historical_figure(EVENT, PROFILE, FakeClient([response]))
        allowed_title = PROFILE["works"][0]["title"]
        self.assertIn(PROFILE["works"][0]["url"], result["sections"][0]["source_urls"])
        self.assertNotIn("Kitalált mű", result["sections"][0]["draft_text"])
        self.assertTrue(result["sections"][0]["source_urls"])

    def test_simulator_rejects_direct_quote(self):
        response = simulation_response()
        response["direct_quote_used"] = True
        with self.assertRaises(GeminiError):
            simulate_historical_figure(EVENT, PROFILE, FakeClient([response]))

    def test_package_normalizes_selector_figure_ids_before_simulation(self):
        # select_historical_figures returns figure_id, not id; this is the
        # exact production shape passed from the selector to the simulator.
        base = {key: value for key, value in PROFILE.items() if key != "id"}
        selection = {"figures": [
            {**base, "figure_id": "machiavelli"},
            {**base, "figure_id": "figure2", "name": "Második gondolkodó"},
            {**base, "figure_id": "figure3", "name": "Harmadik gondolkodó"},
        ]}
        debate = {"replies": [
            {"figure_id": "machiavelli", "reply_to_figure_id": "figure2", "reply_text": "A másik álláspont alábecsüli a hatalom megszerzésének ösztönzőit, mert a formális szabályok önmagukban nem akadályozzák meg a politikai befolyás koncentrációját."},
            {"figure_id": "figure2", "reply_to_figure_id": "figure3", "reply_text": "Ez az érvelés túl sokat vár az intézményi önkorlátozástól, miközben a közösségi célok és a tényleges erőviszonyok is számítanak. A döntés konkrét költségeit sem hagyhatjuk figyelmen kívül."},
            {"figure_id": "figure3", "reply_to_figure_id": "machiavelli", "reply_text": "A puszta hatalmi racionalitás nem igazolja a közjó feláldozását, hiszen a köztársaság tartósságát a tisztségviselők kötelessége is meghatározza, és a politikai felelősség mércéjét is kijelöli."},
        ]}
        client = FakeClient([simulation_response(), simulation_response(), simulation_response(), debate])
        package = build_gemini_commentary_package(EVENT, selection, client)
        self.assertEqual(package["figure_count"], 3)
        self.assertEqual(package["commentary_count"], 9)
        self.assertEqual(package["debate_count"], 3)
        self.assertTrue(all(item.get("debate_reply") for item in package["briefs"]))
        self.assertEqual(
            {item["figure_id"] for item in package["briefs"]},
            {"machiavelli", "figure2", "figure3"},
        )
        self.assertEqual(len(client.calls), 4)


if __name__ == "__main__":
    unittest.main()


class InternationalTranslationTests(unittest.TestCase):
    def test_translates_event_and_all_article_titles_and_summaries(self):
        client = FakeClient([{
            "event_title_hu": "Magyar eseménycím",
            "articles": [
                {"title_hu": "Első magyar cím", "summary_hu": "Első magyar összefoglaló."},
                {"title_hu": "Második magyar cím", "summary_hu": "Második magyar összefoglaló."},
            ],
        }])
        event = {
            "representative_title": "Original event title",
            "articles": [
                {"title": "First title", "summary": "First summary."},
                {"title": "Second title", "summary": "Second summary."},
            ],
        }
        result = translate_event_to_hungarian(event, client)
        self.assertEqual(result["language"], "hu")
        self.assertEqual(result["event_title"], "Magyar eseménycím")
        self.assertEqual(len(result["articles"]), 2)
        self.assertEqual(result["articles"][1]["title"], "Második magyar cím")

    def test_rejects_incomplete_translation(self):
        client = FakeClient([{
            "event_title_hu": "Magyar eseménycím",
            "articles": [{"title_hu": "Első cím", "summary_hu": "Első összefoglaló"}],
        }])
        event = {"articles": [
            {"title": "First", "summary": "Summary"},
            {"title": "Second", "summary": "Summary"},
        ]}
        with self.assertRaises(GeminiError):
            translate_event_to_hungarian(event, client)
