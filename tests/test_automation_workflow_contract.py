"""Static contract tests for the scheduled publication and 06:05 watchdog workflows."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AutomationWorkflowContractTests(unittest.TestCase):
    def test_watchdog_report_module_and_timezone_gate_compile(self):
        timing = (ROOT / "publication_timing.py").read_text(encoding="utf-8")
        report = (ROOT / "watchdog_report.py").read_text(encoding="utf-8")
        compile(timing, "publication-timing", "exec")
        compile(report, "watchdog-report", "exec")

    def test_watchdog_uses_0605_primary_and_0615_backup_and_reports_latest_run(self):
        workflow = (ROOT / ".github/workflows/world-shards-matrix-watchdog.yml").read_text(encoding="utf-8")
        report = (ROOT / "watchdog_report.py").read_text(encoding="utf-8")
        self.assertIn('"publikáció" in x.lower()', report)
        self.assertIn('"kiadás e-mailben" in x.lower()', report)
        self.assertIn("workflow_run:", workflow)
        self.assertIn("repository_dispatch:", workflow)
        self.assertIn("world-shards-watchdog-tick", workflow)
        self.assertIn('WORLD SHARDS - Daily Automatic Edition', workflow)
        self.assertIn('event_name == "workflow_run"', report)
        self.assertIn("steps.gate.outputs.run == 'true'", workflow)
        self.assertIn("python publication_timing.py watchdog", workflow)
        self.assertIn("python watchdog_report.py", workflow)
        self.assertIn("Report the latest run as it actually stands", report)

    def test_daily_accepts_only_date_bound_watchdog_recovery_dispatch(self):
        workflow = (ROOT / ".github/workflows/world-shards-daily.yml").read_text(encoding="utf-8")
        timing = (ROOT / "publication_timing.py").read_text(encoding="utf-8")
        self.assertIn("repository_dispatch:", workflow)
        self.assertIn("world-shards-watchdog-retry", workflow)
        self.assertIn("RECOVERY_EDITION_DATE", workflow)
        self.assertIn('event_name == "repository_dispatch"', timing)
        self.assertIn('str(edition_date) == local.date().isoformat()', timing)

    def test_daily_retries_include_0630_backup_and_allow_same_day_catchup(self):
        workflow = (ROOT / ".github/workflows/world-shards-daily.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "0 22-23,0-5 * * *"', workflow)
        self.assertIn('cron: "30 4 * * *"', workflow)
        self.assertIn('cron: "30 5 * * *"', workflow)
        self.assertIn("késleltetett", workflow.lower())
        self.assertIn("group: world-shards-daily-edition", workflow)
        self.assertIn("timeout-minutes: 90", workflow)
        self.assertIn("python publication_timing.py publication", workflow)
        self.assertIn("steps.release_gate.outputs.release == 'true'", workflow)
        self.assertNotIn("archive_ready == 'true'", workflow)
        self.assertIn("steps.publish.outputs.published == 'true'", workflow)
        publish_start = workflow.index("id: publish")
        release_gate_start = workflow.index("id: release_gate")
        email_start = workflow.index("id: email")
        self.assertLess(publish_start, release_gate_start)
        self.assertLess(release_gate_start, email_start)
        self.assertNotIn("release_gate.outputs.release", workflow[publish_start:release_gate_start])
        self.assertNotIn("Várakozás a 06:05-ös budapesti watchdog-határidőig", workflow)

    def test_watchdog_retries_from_0605_through_0655_and_can_dispatch_recovery(self):
        workflow = (ROOT / ".github/workflows/world-shards-matrix-watchdog.yml").read_text(encoding="utf-8")
        report = (ROOT / "watchdog_report.py").read_text(encoding="utf-8")
        self.assertIn('cron: "5,15,25,35,45,55 4 * * *"', workflow)
        self.assertIn('cron: "5,15,25,35,45,55 5 * * *"', workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("pull-request-checks:", workflow)
        self.assertIn("if: github.event_name != 'pull_request'", workflow)
        self.assertIn("dispatch_daily_recovery", report)
        self.assertIn('API + "/dispatches"', report)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("workflow_run:", workflow)
        self.assertIn('WORLD SHARDS - Daily Automatic Edition', workflow)
        self.assertIn("SCHEDULE_CRON", workflow)
        self.assertIn("python publication_timing.py watchdog", workflow)
        self.assertIn("WatchDog napi jelentés", workflow)
        self.assertIn("inputs.test_mode == true", workflow)

    def test_three_day_roster_runs_only_the_manifest_selected_collector(self):
        workflow = (ROOT / ".github/workflows/world-shards-daily.yml").read_text(encoding="utf-8")
        self.assertIn("steps.roster.outputs.three_day_section == 'captain_bridge'", workflow)
        self.assertIn("steps.roster.outputs.three_day_section == 'monster_hunt'", workflow)
        self.assertIn("steps.roster.outputs.three_day_section == 'team_up'", workflow)
        self.assertIn("python team_up_collector.py", workflow)

    def test_online_publication_failure_never_marks_archive_deliverable(self):
        publisher = (ROOT / "publish_edition.py").read_text(encoding="utf-8")
        self.assertIn('"published_at": datetime.now(timezone.utc).isoformat()', publisher)
        self.assertIn("az online publikáció nem igazolható", publisher)
        self.assertIn('if getattr(supabase, "local_fallback_used", False)', publisher)
        self.assertIn("write_github_output(archive_path=archive_path, published=False)", publisher)
        success_marker = "write_github_output(archive_ready=True, archive_path=archive_path, published=True)"
        self.assertIn(success_marker, publisher)
        self.assertLess(publisher.index('edition["status"] = "published"'), publisher.index(success_marker))

    def test_only_verified_archives_can_skip_recovery_or_authorize_email(self):
        restore = (ROOT / "restore_edition_archive.py").read_text(encoding="utf-8")
        email = (ROOT / "send_edition_email.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/world-shards-daily.yml").read_text(encoding="utf-8")
        self.assertIn('archive_restored = edition.get("status") == "published"', restore)
        self.assertIn("if receipt_member and archive_restored:", restore)
        self.assertIn("Supabase-visszaellenőrzés következik", email)
        self.assertIn("steps.restore.outputs.archive_found == 'true'", workflow)

    def test_manual_recovery_cannot_send_full_edition_email_outside_daily_gate(self):
        workflow = (ROOT / ".github/workflows/world-shards-manual-section-recovery.yml").read_text(encoding="utf-8")
        self.assertNotIn("Teljes vagy részleges napi kiadás e-mailben", workflow)
        self.assertNotIn("python send_edition_email.py", workflow.split("Csak a helyreállított rovat e-mailben", 1)[0])
        self.assertIn("Csak a helyreállított rovat e-mailben", workflow)
        self.assertIn("EMAIL_SECTION_CODE", workflow)

    def test_manual_recovery_can_generate_only_without_publishing_or_sending_email(self):
        workflow = (ROOT / ".github/workflows/world-shards-manual-section-recovery.yml").read_text(encoding="utf-8")
        self.assertIn("recovery_mode:", workflow)
        self.assertIn("generate_only", workflow)
        self.assertIn("read -r edition_date section_codes recovery_mode", workflow)
        self.assertIn("steps.request.outputs.recovery_mode == 'publish_if_eligible'", workflow)
        publish_start = workflow.index("id: publish")
        email_start = workflow.index("Csak a helyreállított rovat e-mailben")
        self.assertIn("steps.request.outputs.recovery_mode == 'publish_if_eligible'", workflow[publish_start:email_start])
        self.assertIn("steps.request.outputs.recovery_mode == 'publish_if_eligible'", workflow[email_start:])

    def test_world_explorer_receives_cloudflare_fallback_credentials(self):
        workflow = (ROOT / ".github/workflows/world-shards-daily.yml").read_text(encoding="utf-8")
        start = workflow.index("World Explorer – a manifest által kijelölt egyetlen forrás")
        end = workflow.index("WHAT IF – alternatív filmtörténet", start)
        collector_step = workflow[start:end]
        self.assertIn("CLOUDFLARE_ACCOUNT_ID", collector_step)
        self.assertIn("CLOUDFLARE_API_TOKEN", collector_step)


if __name__ == "__main__":
    unittest.main()
