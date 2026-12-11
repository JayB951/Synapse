import unittest
from unittest.mock import patch

from agora_gemini_engine import (
    GeminiClient, GeminiError, build_gemini_commentary_package, select_historical_figures,
    simulate_historical_figure, translate_event_to_hungarian, _validate_agora_position,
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
    "A hír nem bizonyítja, hogy a kivezetés automatikusan alacsonyabb árakat eredményez. "
    "Ezért a döntés következményeit a következő hónapok tényleges adatai alapján kell megítélni."):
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
    def test_person_selection_is_deterministic_and_does_not_call_ai(self):
        client = FakeClient([])
        result = select_historical_figures(EVENT, {"figures": [PROFILE, PROFILE2]}, client)
        self.assertEqual(result["selected_count"], 2)
        self.assertEqual({x["figure_id"] for x in result["figures"]}, {"machiavelli", "montesquieu"})
        self.assertEqual(client.calls, [])
        self.assertEqual(result["selection_policy"]["ai_selection_calls"], 0)

    def test_recent_people_are_rotated_when_two_fresh_candidates_exist(self):
        fresh = [{**PROFILE, "id": "cicero"}, {**PROFILE2, "id": "aristotle"}]
        result = select_historical_figures(
            EVENT, {"figures": [PROFILE, PROFILE2, *fresh]}, None,
            recent_figure_ids=["machiavelli", "montesquieu"])
        self.assertEqual({x["figure_id"] for x in result["figures"]}, {"cicero", "aristotle"})

    def test_news_boilerplate_is_removed_before_ai_context(self):
        from agora_gemini_engine import _clean_news_context
        source = (
            "A kormány új intézkedést jelentett be. "
            "Az Origo folyamatosan frissülő cikkben számol be az elhangzottakról."
        )
        cleaned = _clean_news_context(source)
        self.assertIn("A kormány új intézkedést jelentett be.", cleaned)
        self.assertNotIn("Origo", cleaned)
        self.assertNotIn("folyamatosan frissülő", cleaned)

    def test_publication_adapter_removes_feed_boilerplate(self):
        from agora_world_shards_adapter import _clean_agora_prose
        text = (
            "A döntés új szabályokat vezet be. "
            "Az Origo folyamatosan frissülő cikkben számol be az elhangzottakról. "
            "A következményeket függetlenül kell mérni."
        )
        cleaned = _clean_agora_prose(text)
        self.assertIn("A döntés új szabályokat vezet be.", cleaned)
        self.assertIn("A következményeket függetlenül kell mérni.", cleaned)
        self.assertNotIn("Origo", cleaned)
        self.assertNotIn("elhangzottakról", cleaned)

    def test_historical_lifespan_displays_only_birth_and_death_years(self):
        from agora_world_shards_adapter import _publication_lifespan
        self.assertEqual(_publication_lifespan("1689–1755"), "1689–1755")
        self.assertEqual(_publication_lifespan("Kr. e. 384–322"), "Kr. e. 384–322")
        self.assertEqual(_publication_lifespan("Seneca"), "")
        self.assertEqual(_publication_lifespan("5. század"), "")
        self.assertEqual(_publication_lifespan("1456-hoz kötött emlékezet"), "")

    def test_live_blog_suffix_is_removed_from_title_not_embedded_prose(self):
        from agora_gemini_engine import _clean_news_title
        from agora_world_shards_adapter import _clean_agora_prose, _clean_agora_title
        headline = "Magyar Péter bejelentette: indul az alkotmányozás - élőben az Origón"
        self.assertEqual(_clean_news_title(headline), "Magyar Péter bejelentette: indul az alkotmányozás")
        self.assertEqual(_clean_agora_title(headline), "Magyar Péter bejelentette: indul az alkotmányozás")
        opinion = (
            "A „Magyar Péter bejelentette: indul az alkotmányozás - élőben az Origón” ügyében "
            "a döntést független intézményi kontroll mellett lehet csak megítélni."
        )
        self.assertIn("független intézményi kontroll", _clean_agora_prose(opinion))

    def test_prompt_like_historical_preface_is_rejected(self):
        from agora_gemini_engine import _simulation_result_is_valid
        result = {
            "position": (
                "Montesquieu gondolkodásának egyik dokumentált kiindulópontja, hogy "
                "a szabadság intézményi biztosítékait a hatalom megosztásában látta. "
                "Ezért a döntést ellenőrizhető következményei alapján kell megítélni."
            ),
            "provocative_question": "Ki ellenőrzi a döntéshozót?",
            "direct_quote_used": False,
        }
        self.assertFalse(_simulation_result_is_valid(result, "Montesquieu"))

    def test_opinion_extraction_accepts_structured_section_alias(self):
        from agora_gemini_engine import _extract_opinion_fields
        position, question = _extract_opinion_fields({
            "sections": [{
                "id": "opinion",
                "draft_text": "A konkrét döntés ellenőrzés nélkül nem igazolható.",
                "provocative_question": "Ki ellenőrzi a végrehajtást?",
            }]
        })
        self.assertIn("konkrét döntés", position)
        self.assertEqual(question, "Ki ellenőrzi a végrehajtást?")

    def test_short_opinion_is_rejected_and_uses_validated_fallback(self):
        client = FakeClient([{
            "position": "A konkrét döntés következményeit a tényleges ösztönzők mutatják meg.",
            "provocative_question": "Ki viseli a döntés valódi költségét?",
            "direct_quote_used": True,
        }])
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertTrue(result["deterministic_fallback"])
        _validate_agora_position(result["position"], "Machiavelli")
        self.assertIn("Az árrésstop kivezetése", result["position"])

    def test_empty_primary_opinion_triggers_direct_groq_failover(self):
        class EmptyPrimaryWithGroq:
            def generate_json(self, *args, **kwargs):
                return {"position": "", "provocative_question": ""}
            def _generate_groq_json(self, system, payload):
                return {
                    "position": (
                        "A döntés csak akkor védhető, ha az átvilágítás szabályait előre rögzítik. "
                        "A vizsgált hivatal nem kerülhet a vizsgálatot kezdeményező politikai szereplő közvetlen irányítása alá. "
                        "A nyilvánosság számára ellenőrizhető eredmény nélkül az átvilágítás könnyen politikai eszközzé válik. "
                    "Ezért a vizsgálat minden lépésének és következtetésének utólag is ellenőrizhetőnek kell lennie, különben a felelősség elvész a politikai értelmezések között. "
                    "Ez különösen fontos, amikor a vizsgálat politikai bizalmat érint."
                    ),
                    "provocative_question": "Ki ellenőrzi az ellenőrzőket, ha politikai érdek sérül?",
                }
        result = simulate_historical_figure(EVENT, PROFILE2, EmptyPrimaryWithGroq())
        self.assertFalse(result["deterministic_fallback"])
        self.assertIn("átvilágítás szabályait", result["position"])

    def test_does_not_repeat_groq_when_provider_chain_already_used_groq(self):
        class AlreadyGroqClient:
            last_used_model = None
            last_attempted_model = "groq:openai/gpt-oss-120b"
            groq_calls = 0
            def generate_json(self, *args, **kwargs):
                return {"position": "", "provocative_question": ""}
            def _generate_groq_json(self, system, payload):
                self.groq_calls += 1
                raise AssertionError("Groq must not be called twice for the same invalid response")
        client = AlreadyGroqClient()
        result = simulate_historical_figure(EVENT, PROFILE, client)
        self.assertTrue(result["deterministic_fallback"])
        self.assertEqual(client.groq_calls, 0)

    def test_missing_opinion_uses_real_event_specific_fallback_not_prompt_text(self):
        result = simulate_historical_figure(EVENT, PROFILE, FakeClient([{}]))
        self.assertTrue(result["position"])
        self.assertTrue(result["deterministic_fallback"])
        self.assertIn("Az árrésstop kivezetése", result["position"])
        self.assertNotIn("A hír szerint", result["position"])
        self.assertNotIn("A korábbi kormány bevezette", result["position"])
        self.assertIn("Machiavelli", result["position"])
        self.assertNotIn("kiindulva a hírben szereplő döntésnél", result["position"])
        self.assertTrue(result["provocative_question"].endswith("?"))

    def test_package_contains_two_positions_and_a_debate(self):
        selection = {"figures": [PROFILE, PROFILE2]}
        client = FakeClient([
            {"position": "Első, rövid vélemény.", "provocative_question": "Ki felel ezért?"},
            {"position": "Második, eltérő rövid vélemény.", "provocative_question": "Mi ennek az ára?"},
            {"first_question": "Milyen mérhető eredmény igazolja, hogy a döntés valóban teljesíti a kitűzött gazdasági célt?",
             "second_question": "Melyik független intézmény védi meg az érintetteket, ha a döntéshozó visszaél a megnövekedett hatalmával?"},
            {"verdict": "A két álláspont valódi ellentétet mutat."},
        ])
        package = build_gemini_commentary_package(EVENT, selection, client)
        self.assertEqual(package["figure_count"], 2)
        self.assertEqual(package["commentary_count"], 2)
        self.assertEqual(package["debate_count"], 1)
        self.assertEqual(len(package["briefs"]), 2)
        self.assertNotEqual(package["verdict"], "A két álláspont valódi ellentétet mutat.")
        self.assertIn("Machiavelli", package["verdict"])
        verdict_sentences = [part for part in package["verdict"].split(". ") if len(part.split()) >= 4]
        self.assertTrue(2 <= len(verdict_sentences) <= 3)
        self.assertTrue(25 <= len(package["verdict"].split()) <= 70)

    def test_question_pair_has_distinct_substantive_dimensions(self):
        from agora_gemini_engine import _assign_distinct_provocative_questions, _question_similarity
        briefs = [
            {"figure_name": "Machiavelli", "position": "A döntés működőképességét mérni kell.",
             "provocative_question": "Ki felel ezért?"},
            {"figure_name": "Montesquieu", "position": "A döntéshozót ellenőrizni kell.",
             "provocative_question": "Ki felel ezért?"},
        ]
        client = FakeClient([{
            "first_question": "Milyen mérhető eredmény bizonyítja, hogy az intézkedés tényleg elérte a célját?",
            "second_question": "Melyik független intézmény korlátozza a döntéshozó hatalmát, ha az sérti az érintettek jogait?",
        }])
        _assign_distinct_provocative_questions(EVENT, briefs, [PROFILE, PROFILE2], client)
        self.assertNotEqual(briefs[0]["provocative_question"], briefs[1]["provocative_question"])
        self.assertLess(_question_similarity(
            briefs[0]["provocative_question"], briefs[1]["provocative_question"]), 0.48)
        self.assertIn("mérhető eredmény", briefs[0]["provocative_question"])
        self.assertIn("független intézmény", briefs[1]["provocative_question"])

    def test_duplicate_question_pair_uses_two_distinct_fallback_angles(self):
        from agora_gemini_engine import _assign_distinct_provocative_questions
        briefs = [
            {"figure_name": "Machiavelli", "position": "A cél eredményét mérni kell.",
             "provocative_question": "Ki felel ezért?"},
            {"figure_name": "Montesquieu", "position": "A hatalmat ellenőrizni kell.",
             "provocative_question": "Ki felel ezért?"},
        ]
        _assign_distinct_provocative_questions(EVENT, briefs, [PROFILE, PROFILE2], None)
        self.assertNotEqual(briefs[0]["provocative_question"], briefs[1]["provocative_question"])
        self.assertTrue(all(item.get("deterministic_question_fallback") for item in briefs))
        self.assertIn("ellenőrizhető adat", briefs[0]["provocative_question"])
        self.assertIn("elszámoltatás", briefs[1]["provocative_question"])

    def test_persona_instruction_leak_is_rejected_and_replaced(self):
        from agora_gemini_engine import _assign_distinct_provocative_questions
        briefs = [
            {"figure_name": "Machiavelli", "position": "A cél eredményét mérni kell.",
             "provocative_question": "Ki felel ezért?"},
            {"figure_name": "Clara Barton", "position": "A segítségnyújtás felelősségét vizsgálni kell.",
             "provocative_question": "Ki felel ezért?"},
        ]
        client = FakeClient([{
            "first_question": "Milyen bizonyíték igazolja, hogy a döntés elérte a kitűzött célt?",
            "second_question": "Clara Barton nézőpontjából ki viseli a döntés árát, és milyen kontroll kényszeríti ki az elszámoltathatóságot?",
        }])
        _assign_distinct_provocative_questions(EVENT, briefs, [PROFILE, PROFILE2], client)
        for brief in briefs:
            question = brief["provocative_question"].casefold()
            self.assertNotIn("nézőpontjából", question)
            self.assertNotIn("clara barton", question)
            self.assertTrue(question.endswith("?"))

    def test_debate_does_not_reject_more_than_two_paragraphs(self):
        from agora_gemini_engine import build_inter_persona_debate
        text = "Első bekezdés." + chr(10) + chr(10) + "Második." + chr(10) + chr(10) + "Harmadik."
        result = build_inter_persona_debate(EVENT, [], [PROFILE, PROFILE2], FakeClient([{"verdict": text}]))
        self.assertNotEqual(result, text)
        self.assertTrue(25 <= len(result.split()) <= 70)
        self.assertIn("konkrét", result)

    def test_debate_provider_failure_preserves_both_actual_opinions(self):
        from agora_gemini_engine import build_inter_persona_debate
        class BrokenClient:
            def generate_json(self, *args, **kwargs):
                raise RuntimeError("provider unavailable")
        briefs = [
            {"figure_name": "Machiavelli", "position": "A döntés a kereskedelmi láncok alkupozícióját növeli."},
            {"figure_name": "Montesquieu", "position": "A döntés hatását független ellenőrzéssel kell mérni."},
        ]
        client = BrokenClient()
        result = build_inter_persona_debate(EVENT, briefs, [PROFILE, PROFILE2], client)
        self.assertTrue(client._last_agora_debate_fallback)
        self.assertIn("Machiavelli", result)
        self.assertIn("Montesquieu", result)
        self.assertIn(briefs[0]["position"], result)
        self.assertIn(briefs[1]["position"], result)
        self.assertTrue(25 <= len(result.split()) <= 70)
        self.assertNotIn("érvelése a saját alapelveiből következően", result)

    def test_existing_person_opinions_and_debate_are_reused_without_provider_calls(self):
        event = {
            **EVENT,
            "frozen_positions": {
                "machiavelli": {
                    "position": "A korábban elfogadott Machiavelli-vélemény.",
                    "provocative_question": "Ki viseli a döntés következményét?",
                    "figure_name": "Niccolò Machiavelli",
                    "figure_lifespan": "1469–1527",
                },
                "montesquieu": {
                    "position": "A korábban elfogadott Montesquieu-vélemény.",
                    "provocative_question": "Ki ellenőrzi a döntéshozót?",
                    "figure_name": "Montesquieu",
                },
            },
            "frozen_verdict": "A korábban elfogadott VITA-szöveg.",
        }
        selection = {"figures": [PROFILE, PROFILE2]}
        client = FakeClient([])
        with patch.dict("os.environ", {
            "AGORA_REGENERATE_OPINIONS": "",
            "AGORA_REGENERATE_DEBATE": "false",
        }):
            package = build_gemini_commentary_package(event, selection, client)
        self.assertEqual(package["briefs"][0]["position"], "A korábban elfogadott Machiavelli-vélemény.")
        self.assertEqual(package["briefs"][0]["figure_lifespan"], "1469–1527")
        self.assertEqual(package["briefs"][1]["position"], "A korábban elfogadott Montesquieu-vélemény.")
        self.assertEqual(package["verdict"], "A korábban elfogadott VITA-szöveg.")
        self.assertNotEqual(
            package["briefs"][0]["provocative_question"],
            package["briefs"][1]["provocative_question"],
        )
        self.assertEqual(len(client.calls), 1)

    def test_only_named_failed_opinion_is_regenerated_and_debate_follows_it(self):
        event = {
            **EVENT,
            "frozen_positions": {
                "machiavelli": {
                    "position": "A megtartandó Machiavelli-vélemény.",
                    "provocative_question": "Ki viseli a következményt?",
                },
                "montesquieu": {
                    "position": "A hibás Montesquieu-vélemény.",
                    "provocative_question": "Ki ellenőrzi a döntést?",
                },
            },
            "frozen_verdict": "A régi vita.",
        }
        client = FakeClient([
            {"position": "Az új Montesquieu-vélemény konkrétan a döntés intézményi korlátait vizsgálja. "
                         "A hatalmi ágak elválasztása megakadályozza, hogy a döntéshozó ellenőrzés nélkül járjon el. "
                         "A döntés legitimitása nem pusztán a meghirdetett célon, hanem az alkalmazott eszközök arányosságán is múlik. "
                         "A nyilvános ellenőrzésnek ezért a végrehajtás teljes folyamatára ki kell terjednie. "
                         "Ezért a döntés következményeit független intézménynek kell vizsgálnia, és az eredményeket a nyilvánosság számára is hozzáférhetővé kell tenni.",
             "provocative_question": "Ki ellenőrzi a döntés végrehajtását a gyakorlatban?",
             "direct_quote_used": False},
            {"first_question": "Milyen bizonyíték igazolja, hogy a döntés ténylegesen eléri a kitűzött célt?",
             "second_question": "Melyik független intézmény védi meg az érintettek jogait a döntéshozó önkényétől?"},
            {"verdict": "A két álláspont most már valóban az ellenőrzés és a politikai cselekvés határán ütközik."},
        ])
        with patch.dict("os.environ", {
            "AGORA_REGENERATE_OPINIONS": "montesquieu",
            "AGORA_REGENERATE_DEBATE": "false",
        }):
            package = build_gemini_commentary_package(
                event, {"figures": [PROFILE, PROFILE2]}, client
            )
        self.assertEqual(package["briefs"][0]["position"], "A megtartandó Machiavelli-vélemény.")
        self.assertIn("új Montesquieu-vélemény", package["briefs"][1]["position"])
        self.assertIn("intézményi korlátait", package["verdict"])
        self.assertTrue(25 <= len(package["verdict"].split()) <= 70)
        self.assertEqual(len(client.calls), 3)

    def test_package_rejects_three_people(self):
        selection = {"figures": [PROFILE, PROFILE2, {**PROFILE, "id": "third"}]}
        with self.assertRaises(GeminiError):
            build_gemini_commentary_package(EVENT, selection, FakeClient([]))

    def test_translation_uses_contextual_ai_not_unreviewed_free_machine_translation(self):
        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "Summary one"}, {"title": "Second", "summary": "Summary two"}]}
        response = {"event_title_hu": "Világesemény", "articles": [
            {"title_hu": "Első magyar cím", "summary_hu": "Első magyar összefoglaló"}]}
        client = FakeClient([response, {"approved":True,"factual_fidelity":True,"natural_hungarian":True,"complete_translation":True,"title_approved":True,"summary_approved":True,"reason":"A fordítás hű és természetes magyar."}])
        with patch("agora_gemini_engine._translate_text_free",
                   side_effect=AssertionError("A nyers gépi fordító nem használható.")):
            result = translate_event_to_hungarian(event, client)
        self.assertEqual(result["language"], "hu")
        self.assertEqual(result["articles"][0]["title"], "Első magyar cím")
        self.assertEqual(len(client.calls), 2)
        self.assertTrue(result["translation_review"]["approved"])



    def test_structurally_incomplete_translation_triggers_targeted_repair_and_independent_review(self):
        class StructuralFallbackClient:
            def __init__(self):
                self.responses = [
                    {"event_title_hu": "", "articles": [{"title_hu": "", "summary_hu": ""}]},
                    {"approved": True, "factual_fidelity": True, "natural_hungarian": True,
                     "complete_translation": True, "title_approved": True, "summary_approved": True, "reason": "A javított fordítás teljes és pontos."},
                ]
                self.groq_responses = [
                    {"title_hu": "A nemzetközi esemény magyar címe",
                     "summary_hu": "A teljes, pontos magyar összefoglaló."},
                ]
                self.groq_calls = 0
                self.repair_payload = None

            def generate_json(self, system, payload, schema):
                self.last_used_model = "cloudflare:review-model"
                return self.responses.pop(0)

            def _generate_groq_json(self, system, payload):
                self.groq_calls += 1
                self.last_used_model = "groq:openai/gpt-oss-120b"
                if "quality_review" in payload:
                    self.repair_payload = payload
                return self.groq_responses.pop(0)

        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "The original English summary contains the complete facts."}]}
        client = StructuralFallbackClient()
        result = translate_event_to_hungarian(event, client)

        self.assertEqual(result["articles"][0]["summary"], "A teljes, pontos magyar összefoglaló.")
        self.assertTrue(result["translation_repair_used"])
        self.assertTrue(result["translation_failover_used"])
        self.assertEqual(client.groq_calls, 1)
        self.assertIn("szerkezetileg hiányzott", client.repair_payload["quality_review"]["reason"])
        self.assertTrue(result["translation_review"]["approved"])

    def test_translation_semantic_failure_repairs_then_rechecks_independently(self):
        class SemanticFallbackClient:
            last_used_model = "cloudflare:test-model"
            def __init__(self):
                self.responses = [
                    {"event_title_hu": "Világesemény", "articles": [
                        {"title_hu": "Első magyar cím", "summary_hu": "A ruha pántos."}
                    ]},
                    {"approved": False, "factual_fidelity": False, "natural_hungarian": True,
                     "complete_translation": True, "title_approved": True, "summary_approved": False, "reason": "A strapless ruha pánt nélküliként értendő, nem pántos."},
                    {"approved": True, "factual_fidelity": True, "natural_hungarian": True,
                     "complete_translation": True, "title_approved": True, "summary_approved": True, "reason": "A javított fordítás pontos és természetes."},
                ]
                self.groq_responses = [
                    {"event_title_hu": "Világesemény", "articles": [
                        {"title_hu": "Első magyar cím", "summary_hu": "A ruha pánt nélküli."}
                    ]}
                ]
                self.groq_calls = 0
                self.repair_payload = None
            def generate_json(self, system, payload, schema):
                self.last_used_model = "cloudflare:test-model"
                return self.responses.pop(0)
            def _generate_groq_json(self, system, payload):
                self.groq_calls += 1
                self.repair_payload = payload
                self.last_used_model = "groq:openai/gpt-oss-120b"
                return self.groq_responses.pop(0)

        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "A strapless dress was worn at the event."}]}
        client = SemanticFallbackClient()
        result = translate_event_to_hungarian(event, client)
        self.assertEqual(result["articles"][0]["title"], "Első magyar cím")
        self.assertEqual(result["articles"][0]["summary"], "A ruha pánt nélküli.")
        self.assertTrue(result["translation_failover_used"])
        self.assertTrue(result["translation_repair_used"])
        self.assertEqual(client.groq_calls, 1)
        self.assertIn("strapless", client.repair_payload["quality_review"]["reason"])
        self.assertTrue(result["translation_review"]["approved"])

    def test_translation_repair_cannot_certify_itself_with_same_provider(self):
        class SameProviderClient:
            last_used_model = "cloudflare:test-model"
            def __init__(self):
                self.responses = [
                    {"event_title_hu": "Világesemény", "articles": [
                        {"title_hu": "Magyar cím", "summary_hu": "A ruha pántos."}
                    ]},
                    {"approved": False, "factual_fidelity": False, "natural_hungarian": True,
                     "complete_translation": True, "title_approved": True, "summary_approved": False, "reason": "A strapless ruha pánt nélküli."},
                    {"approved": True, "factual_fidelity": True, "natural_hungarian": True,
                     "complete_translation": True, "title_approved": True, "summary_approved": True, "reason": "Elfogadható."},
                ]
            def generate_json(self, system, payload, schema):
                self.last_used_model = "groq:openai/gpt-oss-120b"
                return self.responses.pop(0)
            def _generate_groq_json(self, system, payload):
                self.last_used_model = "groq:openai/gpt-oss-120b"
                return {"event_title_hu": "Világesemény", "articles": [
                    {"title_hu": "Magyar cím", "summary_hu": "A ruha pánt nélküli."}
                ]}

        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "A strapless dress was worn at the event."}]}
        with self.assertRaisesRegex(GeminiError, "javítótól független ellenőrző"):
            translate_event_to_hungarian(event, SameProviderClient())

    def test_translation_uses_ai_fallback_when_free_service_is_unavailable(self):
        event = {"representative_title": "World event", "articles": [
            {"title": "First", "summary": "Summary one"},
            {"title": "Second", "summary": "Summary two"}]}
        response = {"event_title_hu": "Első magyar cím", "articles": [
            {"title_hu": "Első magyar cím", "summary_hu": "Első magyar összefoglaló"}]}
        result = translate_event_to_hungarian(event, FakeClient([response, {"approved":True,"factual_fidelity":True,"natural_hungarian":True,"complete_translation":True,"title_approved":True,"summary_approved":True,"reason":"A fordítás hű és természetes magyar."}]))
        self.assertEqual(result["event_title"], "Első magyar cím")
        self.assertEqual(result["language"], "hu")
        self.assertEqual(len(result["articles"]), 1)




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
        }), patch("agora_gemini_engine.gemini_unavailable", return_value=True):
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
        }), patch("agora_gemini_engine.gemini_unavailable", return_value=False), patch(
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
        }), patch("agora_gemini_engine.gemini_unavailable", return_value=True):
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



class DeterministicPersonaSelectionTests(unittest.TestCase):
    def test_selection_does_not_consume_ai_tokens_even_if_groq_is_configured(self):
        profiles = [
            {**PROFILE, "id": "person_a"},
            {**PROFILE2, "id": "person_b"},
            {**PROFILE, "id": "person_c"},
        ]
        client = FakeClient([])
        result = select_historical_figures(EVENT, {"figures": profiles}, client)
        self.assertEqual(result["selected_count"], 2)
        self.assertEqual(client.calls, [])
        self.assertFalse(result["selection_policy"]["quality_gate"])



class ProviderSchemaContractTests(unittest.TestCase):
    def test_simulation_schema_matches_the_consumed_position_field(self):
        from agora_gemini_engine import SIMULATION_SCHEMA
        self.assertIn("position", SIMULATION_SCHEMA["required"])
        self.assertIn("position", SIMULATION_SCHEMA["properties"])
        self.assertNotIn("sections", SIMULATION_SCHEMA["properties"])

    def test_nested_required_translation_fields_are_validated(self):
        from agora_gemini_engine import _validate_response_schema, TRANSLATION_SCHEMA
        valid = {
            "event_title_hu": "Világesemény",
            "articles": [{"title_hu": "Magyar cím", "summary_hu": "Magyar összefoglaló"}],
        }
        _validate_response_schema(valid, TRANSLATION_SCHEMA)
        invalid = {
            "event_title_hu": "Világesemény",
            "articles": [{"title_hu": "Magyar cím"}],
        }
        with self.assertRaises(GeminiError):
            _validate_response_schema(invalid, TRANSLATION_SCHEMA)

    def test_fallback_prompt_contains_the_same_required_schema(self):
        from agora_gemini_engine import _schema_contract_text, SIMULATION_SCHEMA
        prompt = _schema_contract_text("Írj hírspecifikus véleményt.", SIMULATION_SCHEMA)
        self.assertIn("KÖTELEZŐ VÁLASZSZERZŐDÉS", prompt)
        self.assertIn('"position"', prompt)
        self.assertIn('"required"', prompt)

    def test_cloudflare_rejects_json_missing_required_opinion_fields(self):
        class Response:
            headers = {}
            def raise_for_status(self):
                return None
            def json(self):
                return {"success": True, "result": {"response": '{"provocative_question":"Ki felel?"}'}}

        class Session:
            def post(self, url, **kwargs):
                self.kwargs = kwargs
                return Response()

        session = Session()
        with patch.dict("os.environ", {
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-token",
        }):
            client = GeminiClient(api_key="test-key", session=session)
            with self.assertRaises(GeminiError):
                client._generate_cloudflare_json(
                    "Írj véleményt.", {}, {
                        "type": "OBJECT",
                        "properties": {"position": {"type": "STRING"}},
                        "required": ["position"],
                    }
                )
        self.assertIn('"position"', session.kwargs["json"]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()

