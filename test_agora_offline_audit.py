import os
import unittest
from unittest.mock import patch

from agora_offline_audit import fetch_agora_records, resolve_edition_date


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return [{"id": "record-1"}]


class AgoraOfflineAuditWorkflowTests(unittest.TestCase):
    def test_daily_run_utc_timestamp_resolves_to_budapest_edition_date(self):
        self.assertEqual(
            resolve_edition_date(run_started_at="2026-12-07T23:30:00Z"),
            "2026-12-08",
        )

    def test_manual_edition_date_has_priority(self):
        self.assertEqual(
            resolve_edition_date(
                explicit_date="2026-12-06",
                run_started_at="2026-12-07T23:30:00Z",
            ),
            "2026-12-06",
        )

    def test_supabase_query_is_read_only_and_scoped_to_two_agora_records(self):
        with patch.dict(os.environ, {
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SECRET_KEY": "test-secret",
        }), patch("agora_offline_audit.requests.get", return_value=FakeResponse()) as get:
            records = fetch_agora_records("2026-12-08")

        self.assertEqual(records, [{"id": "record-1"}])
        args, kwargs = get.call_args
        self.assertEqual(args[0], "https://example.supabase.co/rest/v1/shard_content_items")
        self.assertEqual(kwargs["params"]["section_code"], "eq.research_frontier")
        self.assertEqual(kwargs["params"]["metadata->>edition_date"], "eq.2026-12-08")
        self.assertEqual(kwargs["params"]["metadata->>content_type"], "in.(agora_hungary,agora_world)")
        self.assertEqual(kwargs["headers"]["apikey"], "test-secret")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-secret")
        self.assertEqual(kwargs["timeout"], 30)

    def test_missing_supabase_credentials_is_explicit_error(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "SUPABASE_URL"):
                fetch_agora_records("2026-12-08")


if __name__ == "__main__":
    unittest.main()
