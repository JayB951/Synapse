import os
import unittest
from unittest.mock import Mock, patch
from datetime import date, timedelta
from collections import Counter

from edition_schedule import edition_manifest
import daily_learning_collector as daily_learning
from daily_learning_collector import LANGUAGE_ENTRIES, LANGUAGE_VARIANTS, LANGUAGE_MEDIA, choose_domain, make_language_record, make_cisa_record, generate_cisa_question
from world_shards.section_handlers import language_of_the_day, cisa_daily_challenge


class DailyLearningTests(unittest.TestCase):
    def test_language_rotation_has_three_documented_entries_and_media(self):
        for language in ("egyptian", "klingon", "elf"):
            self.assertTrue(LANGUAGE_ENTRIES[language]["body"])
            self.assertTrue(LANGUAGE_MEDIA[language].startswith("https://"))
        self.assertIn("fonogram", LANGUAGE_ENTRIES["egyptian"]["body"])
        self.assertIn("Tengwar", LANGUAGE_ENTRIES["elf"]["body"])
        self.assertIn("pIqaD", LANGUAGE_ENTRIES["klingon"]["body"])

    def test_each_language_has_three_date_rotated_words(self):
        for language in ("egyptian", "klingon", "elf"):
            self.assertEqual(len(LANGUAGE_VARIANTS[language]), 3)
            self.assertEqual(len({entry["title"] for entry in LANGUAGE_VARIANTS[language]}), 3)
            self.assertTrue(all(len(entry["body"]) > 500 for entry in LANGUAGE_VARIANTS[language]))
        records = [make_language_record(edition_manifest(date(2026, 12, day))) for day in range(8, 17)]
        for language in ("egyptian", "klingon", "elf"):
            titles = [r["title"] for r in records if r["metadata"]["language_of_day"] == language]
            self.assertEqual(len(set(titles)), 3)


    def test_gemini_429_is_logged_once_and_does_not_try_secondary_model(self):
        response = Mock()
        response.status_code = 429
        response.text = '{"error":{"message":"Too many requests"}}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), \
             patch("daily_learning_collector.gemini_unavailable", side_effect=[False, False, True]), \
             patch("daily_learning_collector.mark_http_429") as mark_quota, \
             patch("daily_learning_collector.requests.post", return_value=response) as post, \
             patch("daily_learning_collector.record_usage") as record_usage:
            with self.assertRaises(RuntimeError):
                daily_learning.gemini_json("test prompt")
        self.assertEqual(post.call_count, 1)
        mark_quota.assert_called_once()
        record_usage.assert_called_once()
        self.assertEqual(record_usage.call_args.kwargs["metadata"]["http_status"], 429)

    def test_cisa_provider_order_uses_cloudflare_before_groq(self):
        with patch.dict(os.environ, {"CLOUDFLARE_ACCOUNT_ID": "test-account", "CLOUDFLARE_API_TOKEN": "test-token"}), \
             patch.object(daily_learning, "gemini_json", side_effect=RuntimeError("Gemini unavailable")), \
             patch.object(daily_learning, "cloudflare_json", return_value={"ok": True}) as cloudflare, \
             patch.object(daily_learning, "groq_json") as groq, \
             patch.object(daily_learning, "cloudflare_quota_exhausted", return_value=False), \
             patch.object(daily_learning, "gemini_unavailable", return_value=False):
            result, provider = daily_learning.generate_json("test prompt")
        self.assertEqual(result, {"ok": True})
        self.assertEqual(provider, "cloudflare")
        cloudflare.assert_called_once()
        groq.assert_not_called()

    def test_cisa_reviewer_distinguishes_audit_testing_from_management_decisions(self):
        review = {
            "approved": True,
            "best_answer": "A",
            "reason": "Az auditor bizonyítékot kér és értékel, nem hajtja végre a kontrollt.",
        }
        captured = {}

        def fake_review(prompt, temperature=0.0, exclude_provider=None):
            captured["prompt"] = prompt
            return review, "cloudflare"

        with patch.dict(os.environ, {"LAST_CISA_GENERATION_PROVIDER": "gemini"}), \
             patch.object(daily_learning, "LAST_CISA_GENERATION_PROVIDER", "gemini"), \
             patch.object(daily_learning, "generate_json", side_effect=fake_review):
            result = daily_learning.independently_review_question({
                "scenario": "Az auditor ellenőrzi a kritikus funkciók megfelelőségét.",
                "question": "Mi a legmegfelelőbb auditori lépés?",
                "options": {"A": "Bizonyítékot kérni", "B": "Kontrollt végrehajtani", "C": "Vezetői döntést hozni", "D": "Fejlesztést telepíteni"},
                "answer": "A",
                "rationale": "A bizonyíték kérése audittevékenység.",
            }, "1")

        self.assertTrue(result["approved"])
        self.assertIn("jogosult kontrollokat tesztelni", captured["prompt"])
        self.assertIn("NEM sértik az auditor függetlenségét", captured["prompt"])
        self.assertIn("kontroll operatív végrehajtására", captured["prompt"])

    def test_cisa_domain_distribution_uses_official_five_domain_weights(self):
        start = date(2026, 1, 1)
        observed = Counter(choose_domain((start + timedelta(days=offset)).isoformat()) for offset in range(100))
        self.assertEqual(observed, {"1": 18, "2": 18, "3": 12, "4": 26, "5": 26})

    def test_language_gate_rejects_modified_preedited_content(self):
        source = {
            "title": "word", "summary": "summary", "body": "body", "image_url": "https://example.test/a.png",
            "metadata": {"preedited_record": True, "language_of_day": "elf"},
        }
        self.assertTrue(language_of_the_day.validate(source, dict(source)))
        with self.assertRaises(Exception):
            language_of_the_day.validate(source, dict(source, body="changed"))

    def test_cisa_record_includes_reviewer_reason_without_formatting_error(self):
        question = {
            "topic": "Access management",
            "title": "Jogosultságkezelési kivétel",
            "scenario": "Egy audit során a belső auditor azt tapasztalja, hogy a kiemelt hozzáférések felülvizsgálata nem dokumentált. " * 7,
            "question": "Mi legyen az auditor legmegfelelőbb első intézkedése ebben a helyzetben?",
            "options": {
                "A": "Bizonyítékot kérni a felülvizsgálat végrehajtásáról",
                "B": "Azonnal letiltani minden kiemelt fiókot",
                "C": "A rendszertanúsítványt visszavonni",
                "D": "A felülvizsgálatot saját maga elvégezni",
            },
            "answer": "A",
            "rationale": "A dokumentált bizonyíték igazolja a kontroll végrehajtását és lehetővé teszi a kivétel kockázatalapú értékelését. " * 8,
        }
        review = {"approved": True, "best_answer": "A", "reason": "A válasz a kontroll működését bizonyító auditnyomra épül."}
        with patch("daily_learning_collector.generate_cisa_question", return_value=question), patch(
            "daily_learning_collector.independently_review_question", return_value=review
        ):
            record = make_cisa_record(edition_manifest(date(2026, 12, 8)))
        self.assertIn("FÜGGETLEN SZAKMAI ELLENŐRZÉS", record["body"])
        self.assertIn(review["reason"], record["body"])
        self.assertIn("AUDITHELYZET", record["body"])
        self.assertNotIn(question["scenario"][:100], record["summary"])
        self.assertEqual(record["title"], question["title"])

    def test_cisa_accepts_concise_84_word_audit_scenario(self):
        question = {
            "topic": "Access management",
            "title": "Jogosultságkezelési kivétel",
            "scenario": "Egy auditor megvizsgálja a kiemelt fiókok hozzáféréseit. A felülvizsgálat dokumentációja hiányzik. A vezető szerint minden jogosultság indokolt, de ezt bizonyíték nem támasztja alá. Az auditor mintát választ, összeveti a jóváhagyásokat a tényleges hozzáférésekkel, majd egyeztet a kontroll felelősével. A vizsgálat célja annak megállapítása, hogy a kontroll működött-e. A mintában több olyan fiók is szerepel, amelynek tulajdonosa időközben munkakört váltott. Az auditor azt is ellenőrzi, hogy a változásokat időben átvezették-e, és a vezetői jóváhagyás visszakereshető-e. A hiányzó dokumentáció miatt a kontroll hatékonysága egyelőre nem igazolható.",
            "question": "Mi legyen az auditor legmegfelelőbb első intézkedése?",
            "options": {
                "A": "Bizonyítékot kérni a felülvizsgálat végrehajtásáról",
                "B": "Azonnal letiltani minden kiemelt fiókot",
                "C": "A rendszertanúsítványt visszavonni",
                "D": "A felülvizsgálatot saját maga elvégezni",
            },
            "answer": "A",
            "rationale": "A dokumentált bizonyíték alapján értékelhető, hogy a kontrollt valóban végrehajtották-e. Az auditor először a felülvizsgálati nyomot, a jóváhagyásokat és a kivételek kezelését vizsgálja. A B válasz aránytalan beavatkozás lenne bizonyíték nélkül. A C válasz nem kapcsolódik közvetlenül a jogosultságok ellenőrzéséhez. A D válasz összekeverné az auditor értékelő szerepét a kontroll végrehajtásával. A mintavétel és az egyeztetés segít megállapítani a kontroll működését. Ha a vezető nem tudja bemutatni a felülvizsgálat nyomát, az auditor további bizonyítékot kérhet a felelőstől és a rendszerből. A következtetést csak a megszerzett bizonyítékok alapján fogalmazza meg, és a hiányosság kockázatát értékeli.",
        }
        with patch("daily_learning_collector.generate_json", return_value=(question, "groq")):
            result = generate_cisa_question("1", "2026-12-09")
        self.assertEqual(result["title"], question["title"])
        self.assertLessEqual(len(question["scenario"].split()), 90)
        self.assertGreaterEqual(len(question["question"].split()), 7)

    def test_cisa_gate_requires_independent_review_and_matching_key(self):
        source = {
            "title": "Question", "summary": "Scenario", "body": "HELYES VÁLASZ A) Alpha",
            "metadata": {
                "preedited_record": True, "cisa_answer": "A", "cisa_options": {
                    "A": "Alpha", "B": "Beta", "C": "Gamma", "D": "Delta",
                }, "cisa_independent_review": {"approved": True, "best_answer": "A"},
                "cisa_domain": "1", "cisa_topic": "Audit evidence",
            },
        }
        self.assertTrue(cisa_daily_challenge.validate(source, dict(source)))
        bad = dict(source, metadata=dict(source["metadata"], cisa_independent_review={"approved": False}))
        with self.assertRaises(Exception):
            cisa_daily_challenge.validate(bad, dict(bad))

    def test_invalid_existing_cisa_row_is_replaced_without_changing_selected_status(self):
        record = {
            "section_code": "cisa_daily_challenge",
            "title": "Új ellenőrzött kérdés",
            "summary": "Témakör: Audit evidence.",
            "body": "HELYES VÁLASZ A) Bizonyítékot kérni",
            "source_name": "WORLD SHARDS",
            "source_url": "https://example.test/cisa",
            "source_language": "hu",
            "status": "candidate",
            "metadata": {
                "edition_date": "2026-12-09",
                "preedited_record": True,
                "cisa_domain": "1",
                "cisa_topic": "Audit evidence",
                "cisa_answer": "A",
                "cisa_options": {"A": "Bizonyítékot kérni", "B": "Kontrollt végrehajtani", "C": "Vezetői döntést hozni", "D": "Fejlesztést telepíteni"},
                "cisa_independent_review": {"approved": True, "best_answer": "A", "reason": "Ellenőrzött."},
            },
        }
        existing = {
            "id": "existing-cisa",
            "status": "selected",
            "title": "Régi hibás kérdés",
            "summary": "Régi",
            "body": "Hibás",
            "metadata": {"edition_date": "2026-12-09", "preedited_record": True},
        }
        client = Mock()
        query = client.table.return_value.select.return_value
        query.eq.return_value = query
        query.contains.return_value = query
        query.limit.return_value = query
        query.execute.return_value = Mock(data=[existing])

        daily_learning.save_record(client, record)

        update = client.table.return_value.update
        update.assert_called_once()
        payload = update.call_args.args[0]
        self.assertEqual(payload["status"], "selected")
        self.assertEqual(payload["title"], "Új ellenőrzött kérdés")
        client.table.return_value.insert.assert_not_called()

    def test_valid_existing_cisa_record_is_preserved(self):
        record = {
            "section_code": "cisa_daily_challenge",
            "metadata": {"edition_date": "2026-12-09"},
        }
        valid_existing = {
            "id": "existing-cisa",
            "status": "selected",
            "title": "Meglévő jó kérdés",
            "summary": "Audit téma",
            "body": "HELYES VÁLASZ A) Alpha",
            "metadata": {
                "preedited_record": True, "cisa_domain": "1", "cisa_topic": "Audit",
                "cisa_answer": "A",
                "cisa_options": {"A": "Alpha", "B": "Beta", "C": "Gamma", "D": "Delta"},
                "cisa_independent_review": {"approved": True, "best_answer": "A"},
            },
        }
        client = Mock()
        query = client.table.return_value.select.return_value
        query.eq.return_value = query
        query.contains.return_value = query
        query.limit.return_value = query
        query.execute.return_value = Mock(data=[valid_existing])

        daily_learning.save_record(client, record)

        client.table.return_value.update.assert_not_called()
        client.table.return_value.insert.assert_not_called()


    def test_cisa_retries_full_generation_when_independent_review_rejects(self):
        q1 = {"topic":"Audit evidence","title":"Első kérdés","scenario":"Első audithelyzet","question":"Mi a legjobb auditori lépés?","options":{"A":"Bizonyítékot kérni","B":"Kontrollt végrehajtani","C":"Vezetői döntést hozni","D":"Fejlesztést telepíteni"},"answer":"A","rationale":"Első indoklás"}
        q2 = dict(q1, title="Második kérdés", scenario="Második, egyedi audithelyzet", question="Milyen bizonyítékot kérjen az auditor?")
        approved = {"approved":True,"best_answer":"A","reason":"A szakmai megoldás helyes.","reviewer_provider":"cloudflare"}
        with patch.object(daily_learning, "generate_cisa_question", side_effect=[q1, q2]) as generate, \
             patch.object(daily_learning, "independently_review_question", side_effect=[RuntimeError("QA reject"), approved]) as review:
            record = make_cisa_record(edition_manifest(date(2026, 12, 11)))
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(review.call_count, 2)
        self.assertEqual(record["title"], "Második kérdés")

    def test_cisa_stops_after_three_complete_failed_attempts_with_diagnostics(self):
        q = {"topic":"Audit evidence","title":"Elutasított kérdés","scenario":"Egyedi audithelyzet","question":"Mi a legjobb auditori lépés?","options":{"A":"Bizonyítékot kérni","B":"Kontrollt végrehajtani","C":"Vezetői döntést hozni","D":"Fejlesztést telepíteni"},"answer":"A","rationale":"Indoklás"}
        q2 = dict(q, scenario="Második, egyedi audithelyzet")
        q3 = dict(q, scenario="Harmadik, egyedi audithelyzet")
        with patch.object(daily_learning, "generate_cisa_question", side_effect=[q, q2, q3]) as generate:
            with patch.object(daily_learning, "independently_review_question", side_effect=RuntimeError("QA reject")) as review:
                with self.assertRaisesRegex(RuntimeError, "Három teljes CISA"):
                    make_cisa_record(edition_manifest(date(2026, 12, 11)))
        self.assertEqual(generate.call_count, 3)
        self.assertEqual(review.call_count, 3)

    def test_cisa_retries_when_generated_question_is_a_recent_duplicate(self):
        duplicate = {"topic":"Audit evidence","title":"Duplikátum","scenario":"Már használt audithelyzet","question":"Mi a legjobb auditori lépés?","options":{"A":"Bizonyítékot kérni","B":"Kontrollt végrehajtani","C":"Vezetői döntést hozni","D":"Fejlesztést telepíteni"},"answer":"A","rationale":"Indoklás"}
        fresh = dict(duplicate, title="Új kérdés", scenario="Új, korábban nem használt audithelyzet")
        fp = daily_learning.question_fingerprint(duplicate["scenario"] + duplicate["question"])
        approved = {"approved":True,"best_answer":"A","reason":"Megfelelő.","reviewer_provider":"groq"}
        with patch.object(daily_learning, "generate_cisa_question", side_effect=[duplicate, fresh]) as generate, \
             patch.object(daily_learning, "independently_review_question", return_value=approved) as review:
            record = make_cisa_record(edition_manifest(date(2026, 12, 11)), {fp})
        self.assertEqual(generate.call_count, 2)
        review.assert_called_once()
        self.assertEqual(record["title"], "Új kérdés")


if __name__ == "__main__":
    unittest.main()
