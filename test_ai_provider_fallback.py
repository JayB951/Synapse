import os
import unittest
from unittest.mock import patch

import ai_provider_fallback
import monster_hunt_collector
import what_if_collector
import captain_bridge_collector
import vs_collector
from agora_gemini_engine import GeminiClient


class FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class CloudflareProviderTests(unittest.TestCase):
    @patch.dict(os.environ, {
        "CLOUDFLARE_ACCOUNT_ID": "account-test",
        "CLOUDFLARE_API_TOKEN": "token-test",
        "CLOUDFLARE_TEXT_MODEL": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    })
    @patch("ai_provider_fallback.requests.post")
    def test_cloudflare_json_request_uses_configured_model_and_parses_response(self, post):
        post.return_value = FakeResponse({
            "success": True,
            "result": {"response": '{"ok": true, "title": "Cloudflare teszt"}'},
        })
        result = ai_provider_fallback.generate_json("Írj JSON-t.", max_tokens=321, temperature=0.4)
        self.assertEqual(result["title"], "Cloudflare teszt")
        args, kwargs = post.call_args
        self.assertIn("/accounts/account-test/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast", args[0])
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer token-test")
        self.assertEqual(kwargs["json"]["max_tokens"], 321)
        self.assertEqual(kwargs["json"]["response_format"], {"type": "json_object"})

    @patch.dict(os.environ, {"CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_API_TOKEN": ""}, clear=False)
    def test_cloudflare_missing_credentials_fail_before_network(self):
        with patch("ai_provider_fallback.requests.post") as post:
            with self.assertRaisesRegex(RuntimeError, "nincs konfigurálva"):
                ai_provider_fallback.generate_json("prompt")
            post.assert_not_called()

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": "test-groq"}, clear=False)
    def test_monster_hunt_tries_cloudflare_before_groq(self):
        generated = {"title": "Ködjáró", "summary": "Rövid felvezetés.", "story": " ".join(["A ködben élő lény éjszakánként különös fényeket gyújt a hegygerincen, és az elhagyott ösvényeket őrzi."] * 10), "image_prompt": "A creature."}
        with patch.object(monster_hunt_collector, "gemini_unavailable", return_value=True), \
             patch.object(monster_hunt_collector, "cloudflare_configured", return_value=True), \
             patch.object(monster_hunt_collector, "cloudflare_generate_json", return_value=generated), \
             patch.object(monster_hunt_collector, "groq_configured", return_value=True), \
             patch.object(monster_hunt_collector, "groq_generate_json", side_effect=AssertionError("Groq must be later")):
            result = monster_hunt_collector.generate_monster_story("2026-12-03")
        self.assertEqual(result["title"], generated["title"])
        self.assertTrue(result["monster_type"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False)
    def test_what_if_tries_cloudflare_before_groq(self):
        story = " ".join(["Ez egy részletes alternatív történet."] * 24)
        generated = {"turning_point": "A döntés megváltozik.", "story": story}
        with patch.object(what_if_collector, "cloudflare_configured", return_value=True), \
             patch.object(what_if_collector, "cloudflare_generate_json", return_value=generated), \
             patch.object(what_if_collector, "groq_configured", return_value=True), \
             patch.object(what_if_collector, "groq_generate_json", side_effect=AssertionError("Groq must be later")):
            point, text = what_if_collector.generate_story("The Matrix", 1999)
        self.assertEqual(point, generated["turning_point"])
        self.assertEqual(text, story)

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False)
    def test_captain_bridge_tries_cloudflare_before_groq(self):
        scenario = captain_bridge_collector.SCENARIOS[0]
        generated = {
            "title": "Vészjelzés", "situation": "Helyzet. " * 20,
            "first_decision": "A kapitány két lehetőség között mérlegel: azonnal beavatkozik, vagy további adatokat gyűjt. " * 8, "twist": "Új szenzoradat érkezik, amely mindkét lehetőség kockázatát növeli. " * 8,
            "second_decision": "Második döntés. " * 20,
            "closing_question": "Ön a kapitány. Mi a parancsa?",
        }
        with patch.object(captain_bridge_collector, "cloudflare_configured", return_value=True), \
             patch.object(captain_bridge_collector, "cloudflare_generate_json", return_value=generated), \
             patch.object(captain_bridge_collector, "groq_configured", return_value=True), \
             patch.object(captain_bridge_collector, "groq_generate_json", side_effect=AssertionError("Groq must be later")):
            result, usage = captain_bridge_collector.generate_story(scenario)
        self.assertEqual(result["title"], "Vészjelzés")
        self.assertEqual(usage["provider"], "cloudflare")

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False)
    def test_vs_tries_cloudflare_before_groq(self):
        duel = vs_collector.DUELS[0]
        generated = {
            "why_interesting": "Két eltérő stratégia találkozik.",
            "encounter_beats": [
                "Batman felméri a fedezékeket és a menekülési útvonalakat.",
                "Black Panther a vibrániumruháját használva lezárja a közvetlen megközelítést.",
                "Batman csellel megváltoztatja a harc helyszínét.",
                "Black Panther ellenlépéssel alkalmazkodik az új terephez.",
            ],
            "closing_question": "Ki nyerne?",
        }
        with patch.object(vs_collector, "cloudflare_configured", return_value=True), \
             patch.object(vs_collector, "cloudflare_generate_json", return_value=generated), \
             patch.object(vs_collector, "groq_configured", return_value=True), \
             patch.object(vs_collector, "groq_generate_json", side_effect=AssertionError("Groq must be later")):
            result, usage = vs_collector.generate_duel(duel)
        self.assertEqual(result["closing_question"], "Ki nyerne?")
        self.assertEqual(usage["provider"], "cloudflare")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-gemini", "GROQ_API_KEY": "test-groq"}, clear=False)
    def test_agora_quota_path_continues_to_groq_when_cloudflare_fails(self):
        client = GeminiClient(api_key="test-gemini")
        with patch("agora_gemini_engine.gemini_unavailable", return_value=True), \
             patch.object(client, "_generate_cloudflare_json", side_effect=RuntimeError("Cloudflare down")), \
             patch.object(client, "_generate_groq_json", return_value={"provider": "groq"}) as groq:
            result = client.generate_json("system", {"input": "test"}, {"type": "OBJECT"})
        self.assertEqual(result["provider"], "groq")
        groq.assert_called_once()


    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-gemini", "GROQ_API_KEY": "test-groq", "CLOUDFLARE_ACCOUNT_ID": "test-account", "CLOUDFLARE_API_TOKEN": "test-token"}, clear=False)
    def test_agora_invalid_gemini_json_falls_through_to_cloudflare(self):
        class Response:
            status_code = 200
            text = ""
            def raise_for_status(self):
                return None
            def json(self):
                return {"candidates": [{"content": {"parts": [{"text": "not valid json"}]}}]}

        class Session:
            def post(self, *args, **kwargs):
                return Response()

        client = GeminiClient(api_key="test-gemini", model="gemini-primary", fallback_model="", session=Session())
        cloudflare_result = {"provider": "cloudflare"}
        with patch("agora_gemini_engine.gemini_unavailable", return_value=False), \
             patch.object(client, "_generate_cloudflare_json", return_value=cloudflare_result) as cloudflare, \
             patch.object(client, "_generate_groq_json", side_effect=AssertionError("Cloudflare must be tried first")):
            result = client.generate_json("system", {"input": "test"}, {"type": "OBJECT"})
        self.assertEqual(result["provider"], "cloudflare")
        cloudflare.assert_called_once()


if __name__ == "__main__":
    unittest.main()

# Reliability verification run: 2026-12-03.
