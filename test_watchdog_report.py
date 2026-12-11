import os
import unittest
from unittest.mock import patch

os.environ.setdefault("GITHUB_REPOSITORY", "JayB951/Synapse")
os.environ.setdefault("GH_TOKEN", "test-token")

from edition_schedule import edition_manifest

import watchdog_report


class WatchDogReportTests(unittest.TestCase):
    def test_delivery_receipt_writes_real_newlines_and_separate_github_outputs(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory) / "receipt.txt"
            output = Path(directory) / "github-output.txt"
            watchdog_report.write_delivery_receipt("2026-12-10", str(receipt), str(output))
            self.assertEqual(receipt.read_text(encoding="utf-8").splitlines(), ["2026-12-10", "scheduled"])
            self.assertEqual(output.read_text(encoding="utf-8").splitlines(), [
                "sent=true", "date=2026-12-10", "receipt_key=scheduled",
                "receipt_name=world-shards-watchdog-sent-2026-12-10-scheduled",
            ])
            self.assertNotIn("\\n", output.read_text(encoding="utf-8"))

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

    def test_legacy_ai_usage_log_is_used_when_database_telemetry_is_empty(self):
        log = "\n".join([
            "AI_USAGE provider=gemini model=gemini-3.5-flash-lite section=research_frontier input_tokens=100 output_tokens=50 total_tokens=150 estimated=False status=response_received",
            "AI_USAGE provider=groq model=openai/gpt-oss-120b prompt_tokens=200 output_tokens=80 total_tokens=280",
        ])
        recovered = watchdog_report.parse_ai_usage_log(log)
        self.assertEqual(len(recovered), 2)
        self.assertEqual(recovered[0]["total_tokens"], 150)
        self.assertEqual(recovered[1]["section_code"], "unclassified")
        _, _, body = watchdog_report.build(None, [], log, [], None, None, "2026-12-08")
        self.assertIn("430 token", body)
        self.assertIn("workflow-napló AI_USAGE sorai", body)

    def test_provider_failure_classification_separates_quota_from_outage_and_bad_json(self):
        log = "\n".join([
            "WARNING Gemini HTTP 429 quota exceeded: free_tier_requests daily limit",
            "WARNING World Explorer Gemini HTTP 503 Service Unavailable",
            "WARNING Cloudflare fallback sikertelen: érvénytelen JSON response",
            "WARNING Groq tokens per minute limit 429",
        ])
        failures = watchdog_report.parse_provider_failure_signals(log)
        self.assertEqual(failures["gemini"]["categories"]["daily_quota_exhausted"], 1)
        self.assertEqual(failures["gemini"]["categories"]["temporary_service_unavailable"], 1)
        self.assertEqual(failures["cloudflare"]["categories"]["invalid_json_response"], 1)
        self.assertEqual(failures["groq"]["categories"]["rate_limited"], 1)

    def test_related_offline_audit_is_named_in_report(self):
        log = "RELATED_DIAGNOSTIC_WORKFLOW name=AGORA Offline Post-Publication Audit run_id=12345 conclusion=success"
        parsed = watchdog_report.parse_related_diagnostic_workflows(log)
        self.assertEqual(parsed[0]["run_id"], "12345")
        _, _, body = watchdog_report.build(None, [], log, [], None, None, "2026-12-08")
        self.assertIn("Azonos napi kiegészítő diagnosztikai workflow", body)
        self.assertIn("AGORA Offline Post-Publication Audit", body)
        self.assertIn("publikálás utáni offline", body)

    def test_durable_receipt_deduplicates_both_watchdog_triggers(self):
        with patch.object(watchdog_report, "get", return_value={
            "artifacts": [
                {"name": "world-shards-watchdog-sent-2026-12-08", "expired": False},
                {"name": "world-shards-watchdog-sent-2026-12-07", "expired": False},
            ]
        }):
            self.assertTrue(watchdog_report.has_report_receipt("2026-12-08"))
            self.assertFalse(watchdog_report.has_report_receipt("2026-12-09"))

    def test_successful_edition_email_does_not_suppress_watchdog_report(self):
        from unittest.mock import mock_open
        run = {
            "id": 123, "status": "completed", "conclusion": "success",
            "run_started_at": "2026-12-08T05:00:00Z",
        }
        jobs = [{"steps": [
            {"name": "Rovat-szintu teljességi ellenőrzés és automatikus publikáció", "conclusion": "success"},
            {"name": "Napi kiadás e-mailben", "conclusion": "success"},
        ]}]
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "WATCHDOG_TEST_MODE": "false"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "has_report_receipt", return_value=False), \
                 patch.object(watchdog_report, "run_jobs", return_value=jobs), \
                 patch.object(watchdog_report, "logs_for", return_value=""), \
                 patch.object(watchdog_report, "related_diagnostic_workflow_logs", return_value=""), \
                 patch.object(watchdog_report, "telemetry", return_value=([], None, None)), \
                 patch.object(watchdog_report, "build", return_value=("SIKERES", "plain", "html")), \
                 patch.object(watchdog_report, "send") as send_report, \
                 patch("builtins.open", mock_open()):
                watchdog_report.main()
        send_report.assert_called_once()

    def test_workflow_run_event_never_sends_before_0605(self):
        run = {"id": 123, "status": "completed", "run_started_at": "2026-12-08T05:00:00Z"}
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_run", "WATCHDOG_TEST_MODE": "false"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "watchdog_report_allowed", return_value=False), \
                 patch.object(watchdog_report, "has_report_receipt") as receipt_check, \
                 patch.object(watchdog_report, "send") as send_report:
                watchdog_report.main()
        receipt_check.assert_not_called()
        send_report.assert_not_called()

    def test_workflow_run_completion_sends_a_per_run_final_report(self):
        run = {"id": 123, "status": "completed", "conclusion": "failure",
               "run_started_at": "2026-12-08T05:00:00Z"}
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_run", "WATCHDOG_TEST_MODE": "false"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "watchdog_report_allowed", return_value=True), \
                 patch.object(watchdog_report, "has_report_receipt", return_value=False) as receipt_check, \
                 patch.object(watchdog_report, "run_jobs", return_value=[]), \
                 patch.object(watchdog_report, "logs_for", return_value=""), \
                 patch.object(watchdog_report, "related_diagnostic_workflow_logs", return_value=""), \
                 patch.object(watchdog_report, "telemetry", return_value=([], None, None)), \
                 patch.object(watchdog_report, "build", return_value=("SIKERTELEN", "plain", "html")), \
                 patch.object(watchdog_report, "send") as send_report, \
                 patch.object(watchdog_report, "write_delivery_receipt") as receipt:
                watchdog_report.main()
        receipt_check.assert_called_once_with("2026-12-08", "123")
        send_report.assert_called_once()
        receipt.assert_called_once_with("2026-12-08", receipt_key="123")

    def test_manual_production_watchdog_is_blocked(self):
        run = {"id": 123, "status": "completed", "run_started_at": "2026-12-08T05:00:00Z"}
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "WATCHDOG_TEST_MODE": "false"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "send") as send_report:
                watchdog_report.main()
        send_report.assert_not_called()

    def test_manual_test_email_does_not_consume_daily_receipt(self):
        run = {"id": 123, "status": "completed", "run_started_at": "2026-12-08T05:00:00Z"}
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "WATCHDOG_TEST_MODE": "true"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "run_jobs", return_value=[]), \
                 patch.object(watchdog_report, "logs_for", return_value=""), \
                 patch.object(watchdog_report, "related_diagnostic_workflow_logs", return_value=""), \
                 patch.object(watchdog_report, "telemetry", return_value=([], None, None)), \
                 patch.object(watchdog_report, "build", return_value=("TESZT", "plain", "html")), \
                 patch.object(watchdog_report, "send") as send_report, \
                 patch("builtins.open") as open_file:
                watchdog_report.main()
        send_report.assert_called_once()
        open_file.assert_not_called()

    def test_expired_receipt_does_not_suppress_daily_report(self):
        with patch.object(watchdog_report, "get", return_value={
            "artifacts": [
                {"name": "world-shards-watchdog-sent-2026-12-08-scheduled", "expired": True},
            ]
        }):
            self.assertFalse(watchdog_report.has_report_receipt("2026-12-08"))

    def test_completed_run_receipt_suppresses_later_scheduled_duplicate(self):
        with patch.object(watchdog_report, "get", return_value={
            "artifacts": [
                {"name": "world-shards-watchdog-sent-2026-12-08-123", "expired": False},
            ]
        }):
            self.assertTrue(watchdog_report.has_report_receipt("2026-12-08", "scheduled"))
            self.assertTrue(watchdog_report.has_report_receipt("2026-12-08", "123"))
            self.assertFalse(watchdog_report.has_report_receipt("2026-12-08", "456"))

    def test_quota_detail_is_rendered_in_watchdog(self):
        quota = {
            "gemini_exhausted": True, "cloudflare_exhausted": False, "groq_exhausted": False,
            "details": {"gemini": "429 free_tier_requests limit 20 per day"}
        }
        _, _, body = watchdog_report.build(None, [], "", [], quota, None, "2026-12-08")
        self.assertIn("Szolgáltatói kvóta- és hibadiagnosztika", body)
        self.assertIn("limit 20 per day", body)

    def test_gemini_rate_limit_is_not_reported_as_daily_quota_exhaustion(self):
        quota = {
            "gemini_exhausted": False, "cloudflare_exhausted": False, "groq_exhausted": False,
            "details": {
                "gemini": "HTTP 429: quota exceeded for requests per minute",
                "gemini_blocked": True,
                "gemini_exhausted": False,
            },
        }
        _, _, body = watchdog_report.build(None, [], "", [], quota, None, "2026-12-09")
        self.assertIn("HTTP 429 miatt letiltva", body)
        self.assertIn("Rögzített Gemini HTTP 429 korlátozás (nem napi kvóta)", body)
        self.assertIn("nem bizonyított napi kvótakimerülés", body)
        self.assertIn("requests per minute", body)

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


    def test_quality_gate_results_are_rendered_individually(self):
        events = [
            {"section_code":"battlefield","gate_name":"Battlefield – szerkesztői bírálat","attempt":1,
             "status":"failed","checks":{"specific_historical_event":True,"military_analysis_substantive":False},
             "reason":"A hadműveleti elemzés hiányos.","details":{"military_analysis_substantive":"Nem elemzi a döntéseket és az erőviszonyokat."}},
            {"section_code":"battlefield","gate_name":"Battlefield – szerkesztői bírálat","attempt":2,
             "status":"passed","checks":{"specific_historical_event":True,"military_analysis_substantive":True}},
        ]
        log = "\n".join("WATCHDOG_QUALITY_GATE " + __import__("json").dumps(x, ensure_ascii=False) for x in events)
        parsed = watchdog_report.parse_quality_gate_events(log)
        self.assertEqual(len(parsed), 2)
        _, _, body = watchdog_report.build(None, [], log, [], None, None, "2026-12-08")
        self.assertIn("Minőségi kapuk", body)
        self.assertIn("Egyetlen konkrét történelmi esemény", body)
        self.assertIn("ELBUKOTT", body)
        self.assertIn("ÁTMENETT", body)
        self.assertIn("A hadműveleti elemzés hiányos.", body)
        self.assertIn("Nem elemzi a döntéseket és az erőviszonyokat.", body)

    def test_missing_quality_gate_telemetry_is_not_assumed_passed(self):
        _, _, body = watchdog_report.build(None, [], "", [], None, None, "2026-12-08")
        self.assertIn("nem található strukturált minőségkapu-eredmény", body)
        self.assertNotIn("Minden rovat sikeresen átment", body)

    def test_quality_gate_aggregate_decision_overrides_nonblocking_minor_flags(self):
        from world_shards.quality_policy import record_quality_gate
        with patch("builtins.print"):
            passed = record_quality_gate(
                "art_of_the_day", "Art of the Day – művészeti szerkesztői bírálat",
                {"creation_and_technique_grounded": False, "reviewer_decision": True},
                reason="A forrás nem közli a technikát, a cikk ezt jelzi.",
            )
            failed = record_quality_gate(
                "fundamentals", "Fundamentals – szerkesztői bírálat",
                {"one_specific_concept": None, "reviewer_decision": False},
                reason="A fogalom nincs megfelelően kifejtve.",
            )
        self.assertEqual(passed["status"], "passed")
        self.assertEqual(failed["status"], "failed")
        self.assertIsNone(failed["checks"]["one_specific_concept"])

    def test_publisher_missing_dictionary_is_parsed_into_missing_sections(self):
        log = "RuntimeError: A publikálási kapu blokkolta a kiadást: hibák={'fundamentals': 1, 'battlefield': 1, 'agora': 1}"
        with patch.object(watchdog_report, "db_rows", side_effect=RuntimeError("offline")):
            missing = watchdog_report.section_health("2026-12-09", log)
        self.assertEqual(missing, ["agora", "battlefield", "fundamentals"])

    def test_partial_publication_log_names_absent_sections(self):
        log = "Kiadás: RÉSZLEGES; tételek: 16/19; hiányzó rovatok: {'agora': 1, 'editorial_oracle': 1}"
        with patch.object(watchdog_report, "db_rows", side_effect=RuntimeError("offline")):
            missing = watchdog_report.section_health("2026-12-09", log)
        self.assertEqual(missing, ["agora", "editorial_oracle"])

    def test_section_health_uses_saved_manifest_and_detects_absent_rows(self):
        manifest = edition_manifest("2026-12-10")
        items = []
        for code, count in manifest["counts"].items():
            if code == "editorial_oracle":
                continue
            for _ in range(count):
                items.append({
                    "section_code": code,
                    "editor_note": "Automatikusan kiválasztva.",
                    "processing_status": "completed",
                })
        # One AGORA half exists; the other is completely absent from the table.
        items.append({
            "section_code": "research_frontier",
            "editor_note": "WORLD AGORA",
            "processing_status": "completed",
        })
        def fake_db_rows(table, params):
            if table == "shard_editions":
                return [{
                    "id": "edition-1",
                    "status": "published",
                    "metadata": {
                        "edition_manifest": manifest,
                        "missing_sections": {"agora": 1, "editorial_oracle": 1},
                    },
                }]
            if table == "shard_edition_items":
                return items
            raise AssertionError("Unexpected table: " + table)
        with patch.object(watchdog_report, "db_rows", side_effect=fake_db_rows):
            missing = watchdog_report.section_health("2026-12-10", "")
        self.assertEqual(missing, ["agora", "editorial_oracle"])

    def test_non_completed_edition_item_is_reported_as_missing_section(self):
        manifest = edition_manifest("2026-12-10")
        items = []
        for code, count in manifest["counts"].items():
            for _ in range(count):
                items.append({
                    "section_code": code,
                    "editor_note": "Automatikusan kiválasztva.",
                    "processing_status": "completed",
                })
        for note in ("MAGYAR AGORA", "WORLD AGORA"):
            items.append({
                "section_code": "research_frontier",
                "editor_note": note,
                "processing_status": "completed",
            })
        items[0]["processing_status"] = "pending"
        def fake_db_rows(table, params):
            if table == "shard_editions":
                return [{"id": "edition-2", "metadata": {"edition_manifest": manifest, "missing_sections": {}}}]
            if table == "shard_edition_items":
                return items
            raise AssertionError("Unexpected table: " + table)
        with patch.object(watchdog_report, "db_rows", side_effect=fake_db_rows):
            missing = watchdog_report.section_health("2026-12-10", "")
        self.assertEqual(missing, ["research_frontier"])


    def test_unknown_reviewer_fields_still_show_gate_decision_and_reason(self):
        event = {
            "section_code": "fundamentals",
            "gate_name": "Fundamentals – szerkesztői bírálat",
            "attempt": 1,
            "status": "failed",
            "checks": {"one_specific_concept": None, "reviewer_decision": False},
            "reason": "A cikk nem tanít meg egyetlen konkrét fogalmat.",
            "details": {"one_specific_concept": "A definíció és a példa hiányzik."},
        }
        log = "WATCHDOG_QUALITY_GATE " + __import__("json").dumps(event, ensure_ascii=False)
        _, _, body = watchdog_report.build(None, [], log, [], None, None, "2026-12-09")
        self.assertIn("ELBUKOTT", body)
        self.assertIn("A cikk nem tanít meg egyetlen konkrét fogalmat.", body)
        self.assertIn("A definíció és a példa hiányzik.", body)

    def test_auxiliary_retry_is_reported_without_claiming_quality_delta(self):
        jobs = []
        log = "auxiliary generation retry for battlefield"
        state, _, body = watchdog_report.build(None, jobs, log, [], None, None, "2026-12-08")
        self.assertIn("auxiliary generation retry", body)
        self.assertIn("minőségromlást nem állítunk", body)


    def test_per_section_provider_usage_keeps_provider_tokens_separate(self):
        rows = [
            {"section_code":"research_frontier","provider":"gemini","total_tokens":100,"tokens_estimated":False,"status":"response_received"},
            {"section_code":"research_frontier","provider":"cloudflare","total_tokens":200,"tokens_estimated":False,"status":"response_received"},
            {"section_code":"agora","provider":"groq","total_tokens":300,"tokens_estimated":True,"status":"response_received"},
            {"section_code":"agora","provider":"gemini","total_tokens":None,"tokens_estimated":False,"status":"provider_error"},
        ]
        usage = watchdog_report.aggregate_section_provider_usage(rows)
        self.assertEqual(usage["research_frontier"]["gemini"]["tokens"], 100)
        self.assertEqual(usage["research_frontier"]["cloudflare"]["tokens"], 200)
        self.assertEqual(usage["agora"]["groq"]["tokens"], 300)
        self.assertEqual(usage["agora"]["gemini"]["unknown"], 1)

    def test_quality_gate_summary_has_a_status_for_every_active_logical_section(self):
        events = [
            {"section_code":"research_frontier","status":"passed","checks":{}},
            {"section_code":"agora","status":"failed","checks":{"international_source":False}},
        ]
        summary = watchdog_report.quality_gate_status_by_section(events, "2026-12-09")
        statuses = {item["section_code"]: item["status"] for item in summary}
        self.assertEqual(len(summary), 14)
        self.assertEqual(statuses["research_frontier"], "passed")
        self.assertEqual(statuses["agora"], "failed")
        self.assertEqual(statuses["battlefield"], "not_run")

    def test_quality_gate_summary_uses_latest_attempt_for_same_gate(self):
        events = [
            {"section_code":"battlefield","gate_name":"Battlefield QA","attempt":1,"status":"failed"},
            {"section_code":"battlefield","gate_name":"Battlefield QA","attempt":2,"status":"passed"},
        ]
        summary = watchdog_report.quality_gate_status_by_section(events, "2026-12-09")
        battlefield = next(item for item in summary if item["section_code"] == "battlefield")
        self.assertEqual(battlefield["status"], "passed")
        self.assertEqual(battlefield["checks"], 1)

    def test_agora_summary_requires_both_blocks_to_pass(self):
        events = [
            {"section_code":"agora_hungary","gate_name":"AGORA source QA","attempt":1,"status":"failed"},
            {"section_code":"agora_world","gate_name":"AGORA source QA","attempt":1,"status":"passed"},
        ]
        summary = watchdog_report.quality_gate_status_by_section(events, "2026-12-09")
        agora = next(item for item in summary if item["section_code"] == "agora")
        self.assertEqual(agora["status"], "failed")
        self.assertEqual(agora["checks"], 2)

    def test_provider_attempt_parser_reports_rounds_and_fallback_providers(self):
        log = "\n".join([
            "ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS: round=1 | battlefield | gemini_primary | gemini-3.8-flash",
            "ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS: round=1 | battlefield | cloudflare | model-cf",
            "ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS: round=2 | battlefield | groq | gpt-oss-120b",
        ])
        attempts = watchdog_report.parse_provider_attempts(log)
        self.assertEqual(len(attempts), 3)
        summary = watchdog_report.summarize_provider_attempts(attempts, "2026-12-09")
        battlefield = next(item for item in summary if item["section_code"] == "battlefield")
        self.assertEqual(battlefield["rounds"], [1, 2])
        self.assertEqual(battlefield["fallback"], ["cloudflare", "groq"])

    def test_no_edition_row_marks_all_active_manifest_sections_as_not_generated(self):
        with patch.object(watchdog_report, "db_rows", return_value=[]):
            missing = watchdog_report.section_health("2026-12-09", "")
        self.assertEqual(set(missing), set(watchdog_report.active_logical_sections("2026-12-09")))
        self.assertEqual(len(missing), 14)

    def test_watchdog_renders_per_section_provider_quality_and_fallback_tables(self):
        rows = [
            {"section_code":"research_frontier","provider":"gemini","total_tokens":100,"tokens_estimated":False,"status":"response_received"},
            {"section_code":"research_frontier","provider":"cloudflare","total_tokens":200,"tokens_estimated":False,"status":"response_received"},
            {"section_code":"battlefield","provider":"groq","total_tokens":300,"tokens_estimated":False,"status":"response_received"},
        ]
        events = [
            {"section_code":"research_frontier","gate_name":"Research Frontier QA","attempt":1,"status":"passed","checks":{}},
        ]
        log = "\n".join(
            ["WATCHDOG_QUALITY_GATE " + __import__("json").dumps(event, ensure_ascii=False) for event in events]
            + [
                "ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS: round=1 | battlefield | gemini_primary | gemini-3.8-flash",
                "ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS: round=1 | battlefield | groq | gpt-oss-120b",
            ]
        )
        with patch.object(watchdog_report, "db_rows", return_value=[]):
            _, _, body = watchdog_report.build(None, [], log, rows, None, None, "2026-12-09")
        self.assertIn("Rovatonkénti provider-fogyasztás", body)
        self.assertIn("Gemini token / hívás", body)
        self.assertIn("100 / 1", body)
        self.assertIn("200 / 1", body)
        self.assertIn("Minőségkapu-állapot rovatonként", body)
        self.assertIn("NEM FUTOTT", body)
        self.assertIn("Provider-failover és szerkesztői körök rovatonként", body)
        self.assertIn("Groq", body)
        self.assertIn("Nem elkészült / hiányos rovatok", body)



    def test_daily_recovery_dispatch_is_date_bound(self):
        import json
        class Response:
            status = 204
            def __enter__(self): return self
            def __exit__(self, *args): return False
        with patch("watchdog_report.urllib.request.urlopen", return_value=Response()) as urlopen:
            self.assertTrue(watchdog_report.dispatch_daily_recovery("2026-12-10"))
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["event_type"], "world-shards-watchdog-retry")
        self.assertEqual(payload["client_payload"]["edition_date"], "2026-12-10")
        self.assertIs(payload["client_payload"]["watchdog_recovery"], True)
        self.assertEqual(request.get_method(), "POST")

    def test_missing_scheduled_run_requests_same_day_recovery(self):
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "WATCHDOG_TEST_MODE": "false"}):
            with patch.object(watchdog_report, "find_run", side_effect=[None, None]), \
                 patch.object(watchdog_report, "has_report_receipt", return_value=False), \
                 patch.object(watchdog_report, "dispatch_daily_recovery", return_value=True) as dispatch, \
                 patch.object(watchdog_report, "run_jobs", return_value=[]), \
                 patch.object(watchdog_report, "logs_for", return_value=""), \
                 patch.object(watchdog_report, "related_diagnostic_workflow_logs", return_value=""), \
                 patch.object(watchdog_report, "telemetry", return_value=([], None, None)), \
                 patch.object(watchdog_report, "build", return_value=("SIKERTELEN", "plain", "html")), \
                 patch.object(watchdog_report, "send") as send_report, \
                 patch("builtins.open"):
                watchdog_report.main()
        dispatch.assert_called_once()
        self.assertRegex(dispatch.call_args.args[0], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn("elfogadta a mai napi workflow újraindítási kérését", send_report.call_args.args[1])

    def test_failed_recovery_run_is_not_recursively_dispatched(self):
        run = {
            "id": 456, "event": "repository_dispatch", "status": "completed",
            "conclusion": "failure", "run_started_at": "2026-12-10T05:10:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "WATCHDOG_TEST_MODE": "false"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "has_report_receipt", return_value=False), \
                 patch.object(watchdog_report, "dispatch_daily_recovery") as dispatch, \
                 patch.object(watchdog_report, "run_jobs", return_value=[]), \
                 patch.object(watchdog_report, "logs_for", return_value=""), \
                 patch.object(watchdog_report, "related_diagnostic_workflow_logs", return_value=""), \
                 patch.object(watchdog_report, "telemetry", return_value=([], None, None)), \
                 patch.object(watchdog_report, "build", return_value=("SIKERTELEN", "plain", "html")), \
                 patch.object(watchdog_report, "send"), \
                 patch("builtins.open"):
                watchdog_report.main()
        dispatch.assert_not_called()

    def test_manual_test_email_never_dispatches_production_recovery(self):
        run = {"id": 123, "status": "completed", "run_started_at": "2026-12-08T05:00:00Z"}
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "WATCHDOG_TEST_MODE": "true"}):
            with patch.object(watchdog_report, "find_run", return_value=run), \
                 patch.object(watchdog_report, "dispatch_daily_recovery") as dispatch, \
                 patch.object(watchdog_report, "run_jobs", return_value=[]), \
                 patch.object(watchdog_report, "logs_for", return_value=""), \
                 patch.object(watchdog_report, "related_diagnostic_workflow_logs", return_value=""), \
                 patch.object(watchdog_report, "telemetry", return_value=([], None, None)), \
                 patch.object(watchdog_report, "build", return_value=("TESZT", "plain", "html")), \
                 patch.object(watchdog_report, "send"), \
                 patch("builtins.open"):
                watchdog_report.main()
        dispatch.assert_not_called()

if __name__ == "__main__":
    unittest.main()
