"""Static contract tests for the scheduled publication and 06:05 watchdog workflows."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


def extract_python_heredocs(workflow_text):
    lines = workflow_text.splitlines()
    scripts = []
    index = 0
    while index < len(lines):
        match = re.match(r"^( *)run:\s*\|\s*$", lines[index])
        if not match:
            index += 1
            continue
        base_indent = len(match.group(1))
        block = []
        index += 1
        while index < len(lines):
            line = lines[index]
            indent = len(line) - len(line.lstrip(" "))
            if line.strip() and indent <= base_indent:
                break
            block.append(line[base_indent + 2:] if line.strip() else "")
            index += 1
        cursor = 0
        while cursor < len(block):
            if block[cursor].strip() == "python - <<'PY'":
                script = []
                cursor += 1
                while cursor < len(block) and block[cursor].strip() != "PY":
                    script.append(block[cursor])
                    cursor += 1
                if cursor >= len(block):
                    raise AssertionError("Unclosed Python heredoc in workflow")
                scripts.append("\n".join(script))
            cursor += 1
    return scripts


class AutomationWorkflowContractTests(unittest.TestCase):
    def test_watchdog_embedded_python_scripts_compile(self):
        workflow = (ROOT / ".github/workflows/world-shards-matrix-watchdog.yml").read_text(encoding="utf-8")
        scripts = extract_python_heredocs(workflow)
        self.assertEqual(len(scripts), 2)
        for index, script in enumerate(scripts, start=1):
            compile(script, f"watchdog-heredoc-{index}", "exec")

    def test_watchdog_matches_real_daily_step_names_and_fails_safe(self):
        workflow = (ROOT / ".github/workflows/world-shards-matrix-watchdog.yml").read_text(encoding="utf-8")
        self.assertIn('"Teljessegi ellenorzes es automatikus publikacio" in', workflow)
        self.assertIn('"Napi kiadás e-mailben" in', workflow)
        self.assertIn("steps.check.outcome == 'failure'", workflow)
        self.assertIn("continue-on-error: true", workflow)

    def test_daily_retries_are_not_blocked_by_a_waiting_watchdog_job(self):
        workflow = (ROOT / ".github/workflows/world-shards-daily.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "0 22-23,0-5 * * *"', workflow)
        self.assertIn("group: world-shards-daily-edition", workflow)
        self.assertIn("timeout-minutes: 90", workflow)
        self.assertNotIn("failure-alert:", workflow)
        self.assertNotIn("Várakozás a 06:05-ös budapesti watchdog-határidőig", workflow)

    def test_standalone_watchdog_runs_at_budapest_0605_in_both_dst_offsets(self):
        workflow = (ROOT / ".github/workflows/world-shards-matrix-watchdog.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "5 4 * * *"', workflow)
        self.assertIn('cron: "5 5 * * *"', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("workflow_run:", workflow)
        self.assertIn('"WORLD SHARDS - Daily Automatic Edition"', workflow)
        self.assertIn("SCHEDULE_CRON", workflow)
        self.assertIn("expected_utc_hour", workflow)

    def test_online_publication_failure_remains_visible_after_archive_fallback(self):
        publisher = (ROOT / "publish_edition.py").read_text(encoding="utf-8")
        self.assertIn('"published_at": datetime.now(timezone.utc).isoformat()', publisher)
        self.assertIn("az online publikáció nem igazolható", publisher)
        self.assertIn("a Supabase-szinkron függőben maradt", publisher)


if __name__ == "__main__":
    unittest.main()
