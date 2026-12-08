import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import encrypt_fallback_artifacts
from artifact_crypto import decrypt_bytes, encrypt_bytes


class ArtifactCryptoTests(unittest.TestCase):
    def test_encrypted_artifact_round_trip(self):
        original = b"WORLD SHARDS private daily edition archive"
        encrypted = encrypt_bytes(original, "test-secret-key")
        self.assertNotEqual(encrypted, original)
        self.assertEqual(decrypt_bytes(encrypted, "test-secret-key"), original)

    def test_wrong_key_fails_closed(self):
        encrypted = encrypt_bytes(b"private sqlite cache", "correct-secret")
        with self.assertRaises(RuntimeError):
            decrypt_bytes(encrypted, "wrong-secret")

    def test_ai_usage_fallback_is_encrypted_and_preserved_with_private_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            archive.mkdir()
            archive_file = archive / "edition.json"
            archive_file.write_text('{"edition":"test"}', encoding="utf-8")
            sqlite_file = root / "fallback.sqlite3"
            sqlite_file.write_bytes(b"sqlite-state")
            usage_file = root / "world_shards_ai_usage_fallback.jsonl"
            usage_file.write_text('{"provider":"gemini","section_code":"agora"}\n', encoding="utf-8")

            with patch.dict(os.environ, {
                "WORLD_SHARDS_FALLBACK_ENCRYPTION_KEY": "test-key",
                "WORLD_SHARDS_ARCHIVE_DIR": str(archive),
                "WORLD_SHARDS_SQLITE_PATH": str(sqlite_file),
                "WORLD_SHARDS_AI_USAGE_FALLBACK_PATH": str(usage_file),
            }), patch.object(
                encrypt_fallback_artifacts, "encrypt_bytes",
                side_effect=lambda content, secret: b"encrypted:" + content,
            ):
                encrypt_fallback_artifacts.main()

            for source in (archive_file, sqlite_file, usage_file):
                encrypted = Path(str(source) + ".gpg")
                self.assertTrue(encrypted.is_file())
                self.assertTrue(encrypted.read_bytes().startswith(b"encrypted:"))
                self.assertFalse(source.exists())


if __name__ == "__main__":
    unittest.main()
