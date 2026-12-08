import contextlib
import io
import json
import unittest

from world_shards.quality_policy import record_quality_gate, run_quality_gate


class QualityGateTelemetryTests(unittest.TestCase):
    def test_passed_gate_records_each_verified_criterion(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            record_quality_gate("battlefield", "Battlefield review", {
                "specific_event": True, "military_analysis": True,
            })
        event = json.loads(output.getvalue().split("WATCHDOG_QUALITY_GATE ", 1)[1])
        self.assertEqual(event["status"], "passed")
        self.assertEqual(event["checks"]["specific_event"], True)

    def test_failed_gate_does_not_mark_unknown_criteria_as_failed(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            record_quality_gate("battlefield", "Battlefield review", {
                "specific_event": None, "gate_execution": False,
            }, reason="Validator rejected the content")
        event = json.loads(output.getvalue().split("WATCHDOG_QUALITY_GATE ", 1)[1])
        self.assertEqual(event["status"], "failed")
        self.assertEqual(event["checks"]["specific_event"], None)
        self.assertEqual(event["checks"]["gate_execution"], False)

    def test_unavailable_review_is_unknown_not_failed(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            record_quality_gate("agora", "Semantic review", {
                "reviewer_available": None,
            }, reason="Reviewer did not run")
        event = json.loads(output.getvalue().split("WATCHDOG_QUALITY_GATE ", 1)[1])
        self.assertEqual(event["status"], "unknown")
        self.assertEqual(event["unknown_checks"], ["reviewer_available"])


if __name__ == "__main__":
    unittest.main()
