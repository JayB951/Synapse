import os
import unittest

os.environ.setdefault("GITHUB_REPOSITORY", "JayB951/Synapse")
os.environ.setdefault("GH_TOKEN", "test-token")

import watchdog_report


class WatchDogReportTests(unittest.TestCase):
    def test_success_and_section_token_totals(self):
        jobs = [{
            "steps": [
                {"name": "Rovat-szintu teljességi ellenőrzés és automatikus publikáció", "conclusion": "success"},
                {"name": "Napi kiadás e-mailben", "conclusion": "success"},
                {"name": "Privát napi archívum es SQLite allomany titkositasa", "conclusion": "success"},
                {"name": "Titkositott napi tartalek-adattar megorzese", "conclusion": "success"},
            ]
        }]
        rows = [
            {"section_code":"research_frontier","provider":"gemini","total_tokens":1200,"tokens_estimated":False,"status":"response_received"},
            {"section_code":"research_frontier","provider":"groq","total_tokens":300,"tokens_estimated":True,"status":"response_received"},
            {"section_code":"agora","provider":"cloudflare","total_tokens":None,"tokens_estimated":False,"status":"provider_error"},
        ]
        state, plain, body = watchdog_report.build(None, jobs, "", rows, {"gemini_exhausted":False,"cloudflare_exhausted":True,"groq_exhausted":False}, None, "2026-12-08")
        self.assertEqual(state, "SIKERES")
        self.assertIn("1,500 token", body)
        self.assertIn("Research Frontier", body)
        self.assertIn("nem lekérdezhető", body)
        self.assertIn("nem bizonyít postaládába érkezést", body)

    def test_failure_is_not_reported_as_success(self):
        jobs = [{"steps":[{"name":"Napi kiadás e-mailben","conclusion":"failure"}]}]
        state, _, body = watchdog_report.build(None, jobs, "", [], None, "Supabase error", "2026-12-08")
        self.assertEqual(state, "SIKERTELEN")
        self.assertIn("nem igazolt", body)
        self.assertIn("Supabase", body)

    def test_partial_publication_names_missing_section(self):
        jobs = [{"steps":[
            {"name":"Rovat-szintu teljességi ellenőrzés és automatikus publikáció","conclusion":"success"},
            {"name":"Napi kiadás e-mailben","conclusion":"success"},
        ]}]
        state, _, body = watchdog_report.build(None, jobs, "rovateltérések = {'battlefield': 1}", [], None, None, "2026-12-08")
        self.assertEqual(state, "RÉSZLEGES")
        self.assertIn("Battlefield", body)

    def test_auxiliary_retry_is_reported_without_claiming_quality_delta(self):
        jobs = []
        log = "auxiliary generation retry for battlefield"
        state, _, body = watchdog_report.build(None, jobs, log, [], None, None, "2026-12-08")
        self.assertIn("auxiliary generation retry", body)
        self.assertIn("minőségromlást nem állítunk", body)


if __name__ == "__main__":
    unittest.main()
