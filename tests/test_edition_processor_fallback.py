import os
import unittest
from unittest.mock import patch

import edition_processor


class EditionProcessorSectionFallbackTests(unittest.TestCase):
    def test_section_retries_complete_attempt_gemini_then_gemini_then_cloudflare(self):
        providers_seen = []

        def attempt(_supabase, _item):
            providers_seen.append(edition_processor.ACTIVE_AI_PROVIDER)
            if edition_processor.ACTIVE_AI_PROVIDER != "cloudflare":
                raise RuntimeError("A teljes rovatpróbálkozás sikertelen")
            return None

        with (
            patch.object(edition_processor, "MODEL_NAME", "gemini-primary"),
            patch.object(edition_processor, "FALLBACK_MODEL_NAME", "gemini-secondary"),
            patch.dict(os.environ, {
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
        self.assertEqual(edition_processor.ACTIVE_AI_PROVIDER, "gemini_primary")

    def test_cloudflare_is_not_used_when_second_gemini_succeeds(self):
        providers_seen = []

        def attempt(_supabase, _item):
            providers_seen.append(edition_processor.ACTIVE_AI_PROVIDER)
            if edition_processor.ACTIVE_AI_PROVIDER == "gemini_primary":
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
            providers_seen.append(edition_processor.ACTIVE_AI_PROVIDER)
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
        self.assertEqual(edition_processor.ACTIVE_AI_PROVIDER, "gemini_primary")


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
        with (
            patch.object(edition_processor, "ACTIVE_AI_PROVIDER", "groq"),
            patch.object(edition_processor, "ACTIVE_AI_MODEL", "openai/gpt-oss-120b"),
            patch.object(edition_processor, "ACTIVE_AI_SECTION", "unsolved"),
            patch.object(edition_processor, "groq_generate_text", return_value='{"ok":true}') as groq,
        ):
            edition_processor.call_gemini("UNSOLVED PROMPT")
        self.assertEqual(groq.call_args.kwargs["max_tokens"], 1400)

    # Regression: model responses can be Python dict literals instead of strict JSON.
    def test_parser_accepts_python_dict_style_model_output_safely(self):
        raw = "{'title': 'Doktori vizsgálat', 'summary': 'Egy rövid, de teljes összefoglaló szöveg.', 'body': 'Ez egy megfelelő hosszúságú magyar vicc.'}"
        parsed = edition_processor.parse_generated_content(raw, section_code="closing")
        self.assertEqual(parsed["title"], "Doktori vizsgálat")
        self.assertIn("magyar vicc", parsed["body"])

    def test_cloudflare_default_model_is_shared_by_provider_chain(self):
        self.assertEqual(
            edition_processor.CLOUDFLARE_DEFAULT_MODEL,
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
        body = " ".join(["bizonyított körülmény"] * 65)
        generated = {"body": body + "\\n\\n" + body}
        self.assertTrue(edition_processor.unsolved_content_passes(verdict, generated))
        self.assertFalse(
            edition_processor.unsolved_content_passes(
                {**verdict, "still_unresolved": False}, generated
            )
        )
        self.assertFalse(
            edition_processor.unsolved_content_passes(
                verdict, {"body": "Rövid szöveg.\\n\\nMásodik rövid bekezdés."}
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


if __name__ == "__main__":
    unittest.main()
