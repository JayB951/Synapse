import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import restore_edition_archive
from artifact_crypto import encrypt_bytes
from urllib.request import Request


class RestoreEditionArchiveTests(unittest.TestCase):
    def _artifact_zip(self, include_receipt, status="published"):
        today = datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
        archive = {
            "schema_version": 1,
            "archive_type": "world_shards_edition",
            "edition": {"edition_date": today, "status": status},
            "items": [],
            "source_by_id": {},
        }
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as bundle:
            bundle.writestr(
                f"edition-{today}.json.gpg",
                encrypt_bytes(json.dumps(archive).encode("utf-8"), "test-secret"),
            )
            bundle.writestr(
                "world-shards-fallback.sqlite3.gpg",
                encrypt_bytes(b"SQLite format 3\x00test-database", "test-secret"),
            )
            if include_receipt:
                bundle.writestr(
                    "delivery-receipt.json.gpg",
                    encrypt_bytes(json.dumps({
                        "edition_date": today,
                        "status": "sent",
                        "sent_at": "2026-11-28T07:00:00+00:00",
                    }).encode("utf-8"), "test-secret"),
                )
        return today, buffer.getvalue()

    def _run_restore(self, include_receipt):
        today, zip_bytes = self._artifact_zip(include_receipt)
        runs_response = json.dumps({
            "workflow_runs": [
                {"id": 100, "created_at": f"{today}T07:00:00Z"},
                {"id": 101, "created_at": f"{today}T07:01:00Z"},
            ]
        }).encode("utf-8")
        artifacts_response = json.dumps({
            "artifacts": [{
                "name": "world-shards-edition-100",
                "expired": False,
                "archive_download_url": "https://example.test/artifact.zip",
            }]
        }).encode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "github-output.txt")
            with patch.dict(os.environ, {
                "GH_TOKEN": "test-token",
                "SUPABASE_SECRET_KEY": "test-secret",
                "GITHUB_REPOSITORY": "JayB951/Synapse",
                "GITHUB_REF_NAME": "main",
                "GITHUB_RUN_ID": "101",
                "WORLD_SHARDS_FORCE_REGENERATE": "false",
                "WORLD_SHARDS_ARCHIVE_DIR": directory,
                "WORLD_SHARDS_SQLITE_PATH": os.path.join(directory, "world-shards-fallback.sqlite3"),
                "GITHUB_OUTPUT": output_path,
            }), patch.object(
                restore_edition_archive,
                "api_get",
                side_effect=[runs_response, artifacts_response, zip_bytes],
            ):
                result = restore_edition_archive.restore_today_archive()
            archive_path = os.path.join(directory, f"edition-{today}.json")
            self.assertTrue(os.path.isfile(archive_path))
            with open(archive_path, encoding="utf-8") as handle:
                restored = json.load(handle)
            with open(output_path, encoding="utf-8") as handle:
                outputs = handle.read()
            sqlite_path = os.path.join(directory, "world-shards-fallback.sqlite3")
            self.assertTrue(os.path.isfile(sqlite_path))
            with open(sqlite_path, "rb") as handle:
                self.assertTrue(handle.read().startswith(b"SQLite format 3\x00"))

        self.assertEqual(restored["edition"]["edition_date"], today)
        return result, outputs

    def test_github_run_date_is_converted_to_budapest_calendar_date(self):
        # 23:30 UTC is already the following calendar day in Budapest during winter.
        self.assertEqual(
            restore_edition_archive.budapest_run_date("2026-12-03T23:30:00Z"),
            "2026-12-04",
        )

    def test_quota_markers_restore_only_from_same_day_and_include_cloudflare(self):
        today = datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
        previous_day = (datetime.now(ZoneInfo("Europe/Budapest")).date() - timedelta(days=1)).isoformat()
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as bundle:
            bundle.writestr(".world-shards-gemini-quota-exhausted", "Gemini quota")
            bundle.writestr(".world-shards-groq-quota-exhausted", json.dumps({"date": today, "detail": "Groq quota"}))
            bundle.writestr(".world-shards-cloudflare-quota-exhausted", json.dumps({"date": today, "detail": "Cloudflare quota"}))

        with tempfile.TemporaryDirectory() as directory:
            with ZipFile(io.BytesIO(buffer.getvalue())) as bundle:
                restore_edition_archive.restore_quota_markers(bundle, previous_day, today, directory)
            self.assertEqual(os.listdir(directory), [])

            with ZipFile(io.BytesIO(buffer.getvalue())) as bundle:
                restore_edition_archive.restore_quota_markers(bundle, today, today, directory)
            self.assertEqual(
                set(os.listdir(directory)),
                {
                    ".world-shards-gemini-quota-exhausted",
                    ".world-shards-groq-quota-exhausted",
                    ".world-shards-cloudflare-quota-exhausted",
                },
            )

    def test_artifact_redirect_does_not_forward_github_bearer_token(self):
        handler = restore_edition_archive.SafeGitHubRedirectHandler()
        request = Request(
            "https://api.github.com/repos/JayB951/Synapse/actions/artifacts/1/zip",
            headers={"Authorization": "Bearer test-secret"},
        )
        redirected = handler.redirect_request(
            request,
            None,
            302,
            "Found",
            {},
            "https://signed-artifact-storage.example/blob.zip",
        )
        self.assertNotIn("Authorization", redirected.headers)
        self.assertNotIn("authorization", redirected.headers)

    def test_restores_archive_and_sent_receipt(self):
        result, outputs = self._run_restore(include_receipt=True)
        self.assertTrue(result)
        self.assertIn("archive_found=true", outputs)
        self.assertIn("delivery_sent=true", outputs)
        self.assertIn("sqlite_found=true", outputs)

    def test_restores_archive_without_claiming_delivery(self):
        result, outputs = self._run_restore(include_receipt=False)
        self.assertTrue(result)
        self.assertIn("archive_found=true", outputs)
        self.assertIn("delivery_sent=false", outputs)
        self.assertIn("sqlite_found=true", outputs)



    def test_draft_archive_is_restored_for_recovery_but_not_reported_as_deliverable(self):
        today, zip_bytes = self._artifact_zip(include_receipt=True, status="draft")
        runs_response = json.dumps({
            "workflow_runs": [{"id": 100, "created_at": f"{today}T07:00:00Z"}]
        }).encode("utf-8")
        artifacts_response = json.dumps({
            "artifacts": [{
                "name": "world-shards-edition-100",
                "expired": False,
                "archive_download_url": "https://example.test/artifact.zip",
            }]
        }).encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "github-output.txt")
            with patch.dict(os.environ, {
                "GH_TOKEN": "test-token",
                "SUPABASE_SECRET_KEY": "test-secret",
                "GITHUB_REPOSITORY": "JayB951/Synapse",
                "GITHUB_REF_NAME": "main",
                "GITHUB_RUN_ID": "101",
                "WORLD_SHARDS_FORCE_REGENERATE": "false",
                "WORLD_SHARDS_ARCHIVE_DIR": directory,
                "WORLD_SHARDS_SQLITE_PATH": os.path.join(directory, "world-shards-fallback.sqlite3"),
                "GITHUB_OUTPUT": output_path,
            }), patch.object(
                restore_edition_archive,
                "api_get",
                side_effect=[runs_response, artifacts_response, zip_bytes],
            ):
                result = restore_edition_archive.restore_today_archive()
            self.assertTrue(os.path.isfile(os.path.join(directory, f"edition-{today}.json")))
            with open(output_path, encoding="utf-8") as handle:
                outputs = handle.read()
        self.assertFalse(result)
        self.assertIn("archive_found=false", outputs)
        self.assertIn("delivery_sent=false", outputs)

    def test_force_regeneration_skips_old_archive_and_sqlite_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "github-output.txt")
            sqlite_path = os.path.join(directory, "world-shards-fallback.sqlite3")
            with patch.dict(os.environ, {
                "GH_TOKEN": "test-token",
                "SUPABASE_SECRET_KEY": "test-secret",
                "GITHUB_REPOSITORY": "JayB951/Synapse",
                "GITHUB_REF_NAME": "main",
                "GITHUB_RUN_ID": "101",
                "WORLD_SHARDS_FORCE_REGENERATE": "true",
                "WORLD_SHARDS_ARCHIVE_DIR": directory,
                "WORLD_SHARDS_SQLITE_PATH": sqlite_path,
                "GITHUB_OUTPUT": output_path,
            }), patch.object(
                restore_edition_archive,
                "api_get",
            ) as api_get:
                result = restore_edition_archive.restore_today_archive()

            with open(output_path, encoding="utf-8") as handle:
                outputs = handle.read()
            api_get.assert_not_called()
            today = datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
            self.assertFalse(os.path.exists(os.path.join(directory, f"edition-{today}.json")))
            self.assertFalse(os.path.isfile(sqlite_path))
            self.assertIn("archive_found=false", outputs)
            self.assertIn("delivery_sent=false", outputs)
            self.assertIn("force_regenerate=true", outputs)
            self.assertIn("sqlite_found=false", outputs)
            self.assertFalse(result)


    def test_restores_sqlite_state_from_previous_day_without_an_edition_archive(self):
        today = datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
        previous_day = (datetime.now(ZoneInfo("Europe/Budapest")).date() - timedelta(days=1)).isoformat()
        sqlite_bytes = encrypt_bytes(
            b"SQLite format 3\x00previous-day-cache", "test-secret"
        )
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as bundle:
            bundle.writestr("world-shards-fallback.sqlite3.gpg", sqlite_bytes)

        runs_response = json.dumps({
            "workflow_runs": [{"id": 100, "created_at": f"{previous_day}T07:00:00Z"}]
        }).encode("utf-8")
        artifacts_response = json.dumps({
            "artifacts": [{
                "name": "world-shards-edition-100",
                "expired": False,
                "archive_download_url": "https://example.test/previous.zip",
            }]
        }).encode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "github-output.txt")
            with patch.dict(os.environ, {
                "GH_TOKEN": "test-token",
                "SUPABASE_SECRET_KEY": "test-secret",
                "GITHUB_REPOSITORY": "JayB951/Synapse",
                "GITHUB_REF_NAME": "main",
                "GITHUB_RUN_ID": "101",
                "WORLD_SHARDS_FORCE_REGENERATE": "false",
                "WORLD_SHARDS_ARCHIVE_DIR": directory,
                "WORLD_SHARDS_SQLITE_PATH": os.path.join(directory, "world-shards-fallback.sqlite3"),
                "GITHUB_OUTPUT": output_path,
            }), patch.object(
                restore_edition_archive,
                "api_get",
                side_effect=[
                    runs_response,
                    artifacts_response,
                    buffer.getvalue(),
                ],
            ):
                result = restore_edition_archive.restore_today_archive()
            with open(output_path, encoding="utf-8") as handle:
                outputs = handle.read()
            with open(os.path.join(directory, "world-shards-fallback.sqlite3"), "rb") as handle:
                restored_sqlite = handle.read()

        self.assertFalse(result)
        self.assertTrue(restored_sqlite.startswith(b"SQLite format 3\x00"))
        self.assertIn("archive_found=false", outputs)
        self.assertIn("sqlite_found=true", outputs)


if __name__ == "__main__":
    unittest.main()
