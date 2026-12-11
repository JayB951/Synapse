import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timezone

from publication_timing import publication_release_allowed, watchdog_report_allowed, write_github_outputs


class PublicationTimingTests(unittest.TestCase):
    def test_winter_publication_uses_0500_utc_cron(self):
        now = datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc)
        self.assertTrue(publication_release_allowed("schedule", "0 5 * * *", now))

    def test_summer_publication_uses_0400_utc_cron(self):
        now = datetime(2026, 7, 15, 4, 0, tzinfo=timezone.utc)
        self.assertTrue(publication_release_allowed("schedule", "0 4 * * *", now))

    def test_publication_is_blocked_before_local_six_but_allows_late_same_day_delivery(self):
        before = datetime(2026, 1, 15, 4, 59, tzinfo=timezone.utc)
        after = datetime(2026, 1, 15, 6, 0, tzinfo=timezone.utc)
        self.assertFalse(publication_release_allowed("schedule", "0 5 * * *", before))
        self.assertTrue(publication_release_allowed("schedule", "0 5 * * *", after))

    def test_actual_daily_workflow_hour_range_is_accepted_for_local_0600(self):
        winter_0600 = datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc)
        summer_0600 = datetime(2026, 7, 15, 4, 0, tzinfo=timezone.utc)
        winter_before = datetime(2026, 1, 15, 4, 59, tzinfo=timezone.utc)
        winter_after = datetime(2026, 1, 15, 5, 6, tzinfo=timezone.utc)
        actual_daily_cron = "0 22-23,0-5 * * *"
        self.assertTrue(publication_release_allowed("schedule", actual_daily_cron, winter_0600))
        self.assertTrue(publication_release_allowed("schedule", actual_daily_cron, summer_0600))
        self.assertFalse(publication_release_allowed("schedule", actual_daily_cron, winter_before))
        self.assertTrue(publication_release_allowed("schedule", actual_daily_cron, winter_after))

    def test_daily_retry_cron_and_late_same_day_delivery_are_allowed(self):
        winter_retry = datetime(2026, 1, 15, 5, 30, tzinfo=timezone.utc)
        summer_retry = datetime(2026, 7, 15, 4, 30, tzinfo=timezone.utc)
        late_same_day = datetime(2026, 1, 15, 18, 51, tzinfo=timezone.utc)
        too_early = datetime(2026, 1, 15, 5, 20, tzinfo=timezone.utc)
        self.assertTrue(publication_release_allowed("schedule", "30 5 * * *", winter_retry))
        self.assertTrue(publication_release_allowed("schedule", "30 4 * * *", summer_retry))
        self.assertTrue(publication_release_allowed("schedule", "0 22-23,0-5 * * *", late_same_day))
        self.assertFalse(publication_release_allowed("schedule", "30 5 * * *", too_early))

    def test_github_outputs_are_written_as_real_separate_lines(self):
        now = datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc)
        for mode, key in (("publication", "release"), ("watchdog", "run")):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "github-output.txt"
                write_github_outputs(str(path), mode, True, now)
                lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, [f"{key}=true", f"local_time={now.isoformat()}"])
            self.assertFalse(any("\\n" in line for line in lines))

    def test_manual_and_wrong_cron_events_cannot_publish(self):
        now = datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc)
        self.assertFalse(publication_release_allowed("workflow_dispatch", "0 5 * * *", now))
        self.assertFalse(publication_release_allowed("schedule", "0 4 * * *", now))
        self.assertFalse(publication_release_allowed("schedule", "15 5 * * *", now))

    def test_watchdog_winter_and_summer_are_exactly_0605(self):
        winter = datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc)
        summer = datetime(2026, 7, 15, 4, 5, tzinfo=timezone.utc)
        self.assertTrue(watchdog_report_allowed("schedule", "5 5 * * *", winter))
        self.assertTrue(watchdog_report_allowed("schedule", "5 4 * * *", summer))

    def test_watchdog_accepts_primary_backup_and_late_same_day_start(self):
        primary = datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc)
        backup = datetime(2026, 1, 15, 5, 15, tzinfo=timezone.utc)
        late_same_day = datetime(2026, 1, 15, 18, 51, tzinfo=timezone.utc)
        before_primary = datetime(2026, 1, 15, 5, 4, tzinfo=timezone.utc)
        before_backup = datetime(2026, 1, 15, 5, 14, tzinfo=timezone.utc)
        self.assertTrue(watchdog_report_allowed("schedule", "5 5 * * *", primary))
        self.assertTrue(watchdog_report_allowed("schedule", "15 5 * * *", backup))
        self.assertTrue(watchdog_report_allowed("schedule", "5 5 * * *", late_same_day))
        self.assertFalse(watchdog_report_allowed("schedule", "5 5 * * *", before_primary))
        self.assertFalse(watchdog_report_allowed("schedule", "15 5 * * *", before_backup))

    def test_watchdog_retries_every_ten_minutes_through_0655(self):
        now = datetime(2026, 1, 15, 5, 35, tzinfo=timezone.utc)
        cron = "5,15,25,35,45,55 5 * * *"
        self.assertTrue(watchdog_report_allowed("schedule", cron, now))
        self.assertTrue(watchdog_report_allowed("schedule", cron, datetime(2026, 1, 15, 18, 51, tzinfo=timezone.utc)))
        self.assertFalse(watchdog_report_allowed("schedule", cron, datetime(2026, 1, 15, 5, 4, tzinfo=timezone.utc)))

    def test_watchdog_rejects_wrong_daylight_hour_and_manual_runs(self):
        now = datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc)
        self.assertFalse(watchdog_report_allowed("schedule", "15 4 * * *", now))
        self.assertFalse(watchdog_report_allowed("schedule", "5 4 * * *", now))
        self.assertFalse(watchdog_report_allowed("workflow_dispatch", "5 5 * * *", now))

    def test_workflow_run_completion_report_is_blocked_before_0605_and_allowed_after(self):
        before = datetime(2026, 1, 15, 5, 4, tzinfo=timezone.utc)
        at_deadline = datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc)
        summer_before = datetime(2026, 7, 15, 4, 4, tzinfo=timezone.utc)
        summer_deadline = datetime(2026, 7, 15, 4, 5, tzinfo=timezone.utc)
        self.assertFalse(watchdog_report_allowed("workflow_run", "", before))
        self.assertTrue(watchdog_report_allowed("workflow_run", "", at_deadline))
        self.assertFalse(watchdog_report_allowed("workflow_run", "", summer_before))
        self.assertTrue(watchdog_report_allowed("workflow_run", "", summer_deadline))

    def test_cloudflare_watchdog_dispatch_is_allowed_only_at_local_deadlines(self):
        self.assertTrue(watchdog_report_allowed(
            "repository_dispatch", "", datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc),
            "world-shards-watchdog-tick", "2026-01-15T05:05:00+00:00"
        ))
        self.assertTrue(watchdog_report_allowed(
            "repository_dispatch", "", datetime(2026, 1, 15, 5, 15, tzinfo=timezone.utc),
            "world-shards-watchdog-tick", "2026-01-15T05:15:00+00:00"
        ))
        self.assertFalse(watchdog_report_allowed(
            "repository_dispatch", "", datetime(2026, 1, 15, 5, 10, tzinfo=timezone.utc),
            "world-shards-watchdog-tick", "2026-01-15T05:10:00+00:00"
        ))
        self.assertFalse(watchdog_report_allowed(
            "repository_dispatch", "", datetime(2026, 1, 15, 5, 5, tzinfo=timezone.utc),
            "other-event", "2026-01-15T05:05:00+00:00"
        ))
        self.assertTrue(watchdog_report_allowed(
            "repository_dispatch", "", datetime(2026, 7, 15, 4, 8, tzinfo=timezone.utc),
            "world-shards-watchdog-tick", "2026-07-15T04:05:00+00:00"
        ))

    def test_cloudflare_dispatch_uses_original_scheduled_time_when_runner_starts_late(self):
        scheduled = "2026-01-15T05:05:00+00:00"
        delayed_runner = datetime(2026, 1, 15, 5, 8, tzinfo=timezone.utc)
        self.assertTrue(watchdog_report_allowed(
            "repository_dispatch", "", delayed_runner, "world-shards-watchdog-tick", scheduled
        ))

    def test_cloudflare_dispatch_rejects_stale_wrong_time_or_missing_timestamp(self):
        now = datetime(2026, 1, 15, 5, 20, tzinfo=timezone.utc)
        self.assertFalse(watchdog_report_allowed(
            "repository_dispatch", "", now, "world-shards-watchdog-tick",
            "2026-01-14T05:05:00+00:00"
        ))
        self.assertFalse(watchdog_report_allowed(
            "repository_dispatch", "", now, "world-shards-watchdog-tick",
            "2026-01-15T05:10:00+00:00"
        ))
        self.assertFalse(watchdog_report_allowed(
            "repository_dispatch", "", now, "world-shards-watchdog-tick", ""
        ))
        self.assertFalse(watchdog_report_allowed(
            "repository_dispatch", "", now, "other-event",
            "2026-01-15T05:05:00+00:00"
        ))

    def test_only_same_day_watchdog_recovery_can_open_publication_gate(self):
        now = datetime(2026, 1, 15, 5, 10, tzinfo=timezone.utc)
        self.assertTrue(publication_release_allowed(
            "repository_dispatch", "", now, watchdog_recovery=True, edition_date="2026-01-15"
        ))
        self.assertTrue(publication_release_allowed(
            "repository_dispatch", "", datetime(2026, 1, 15, 18, 51, tzinfo=timezone.utc),
            watchdog_recovery="true", edition_date="2026-01-15"
        ))
        self.assertFalse(publication_release_allowed(
            "repository_dispatch", "", now, watchdog_recovery=True, edition_date="2026-01-14"
        ))
        self.assertFalse(publication_release_allowed(
            "repository_dispatch", "", now, watchdog_recovery=False, edition_date="2026-01-15"
        ))
        self.assertFalse(publication_release_allowed(
            "workflow_dispatch", "", now, watchdog_recovery=True, edition_date="2026-01-15"
        ))


if __name__ == "__main__":
    unittest.main()
