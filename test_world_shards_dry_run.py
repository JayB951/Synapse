import unittest
from datetime import date
from edition_schedule import edition_manifest, active_logical_section_codes
from world_shards_dry_run import build_dry_run, classify_daily_run, simulate_gates, simulate_publication_decisions

class WorldShardsDryRunTests(unittest.TestCase):
    def test_manifest_has_expected_shape_for_consecutive_dates(self):
        for day in (date(2026,12,10),date(2026,12,11),date(2026,12,12)):
            manifest=edition_manifest(day)
            self.assertEqual(manifest["planned_item_count"],17)
            self.assertEqual(manifest["active_logical_section_count"],14)
            self.assertEqual(len(active_logical_section_codes(day)),14)
    def test_dry_run_never_executes_production_actions(self):
        report=build_dry_run("2026-12-10")
        self.assertFalse(report["production_pipeline_started"])
        self.assertEqual(report["ai_provider_calls"],0)
        self.assertEqual(report["supabase_writes"],0)
        self.assertFalse(report["production_email_sent"])
        self.assertTrue(report["dry_run_passed"],report["errors"])
    def test_schedule_gate_scenarios_cover_winter_summer_retry_and_manual(self):
        cases=simulate_gates()
        self.assertTrue(all(case["passed"] for case in cases),cases)
    def test_publication_threshold_and_email_idempotency_decisions(self):
        decisions=simulate_publication_decisions()
        self.assertTrue(decisions["passed"])
        self.assertTrue(decisions["partial_publication"][2]["publish_allowed"])
        self.assertFalse(decisions["partial_publication"][3]["publish_allowed"])
        self.assertFalse(decisions["email_idempotency"][3]["send_email"])

    def test_probe_classifies_missing_running_success_and_failure(self):
        self.assertEqual(classify_daily_run([],"2026-12-10")["state"],"MISSING")
        base={"event":"schedule","created_at":"2026-12-10T05:00:00Z","run_number":10,"run_attempt":1}
        self.assertEqual(classify_daily_run([{**base,"status":"in_progress"}],"2026-12-10")["state"],"RUNNING")
        self.assertEqual(classify_daily_run([{**base,"status":"completed","conclusion":"success"}],"2026-12-10")["state"],"SUCCESS")
        self.assertEqual(classify_daily_run([{**base,"status":"completed","conclusion":"failure"}],"2026-12-10")["state"],"FAILED")
    def test_manual_runs_are_not_counted_as_scheduled_runs(self):
        manual={"event":"workflow_dispatch","created_at":"2026-12-10T05:00:00Z","status":"completed","conclusion":"success"}
        self.assertEqual(classify_daily_run([manual],"2026-12-10")["state"],"MISSING")

if __name__=="__main__": unittest.main()
