import unittest
from types import SimpleNamespace
from unittest.mock import patch

import edition_processor


class FakeSupabase:
    def __init__(self, readback_rows):
        self.readback_rows = list(readback_rows)
        self.update_calls = 0
        self.select_calls = 0

    def table(self, _name):
        return FakeQuery(self)


class FakeQuery:
    def __init__(self, client):
        self.client = client
        self.operation = None
        self.payload = None

    def update(self, payload):
        self.operation = "update"
        self.payload = payload
        return self

    def select(self, _fields):
        self.operation = "select"
        return self

    def eq(self, *_args):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        if self.operation == "update":
            self.client.update_calls += 1
            return SimpleNamespace(data=[])
        self.client.select_calls += 1
        if not self.client.readback_rows:
            return SimpleNamespace(data=[])
        row = self.client.readback_rows.pop(0)
        return SimpleNamespace(data=[row])


class PersistenceRetryTests(unittest.TestCase):
    def setUp(self):
        self.content = {
            "title": "Elfogadott cím",
            "summary": "Elfogadott összefoglaló.",
            "body": "Elfogadott, teljes törzsszöveg.",
        }

    @patch("edition_processor.ai_gateway.get_active_model", return_value="gemini-test")
    @patch("edition_processor.time.sleep")
    def test_readback_failure_retries_save_without_regenerating_content(self, _sleep, _model):
        client = FakeSupabase([
            {
                "processing_status": "pending",
                "display_title": "Elfogadott cím",
                "display_summary": "Elfogadott összefoglaló.",
                "display_body": "Elfogadott, teljes törzsszöveg.",
            },
            {
                "processing_status": "completed",
                "display_title": "Elfogadott cím",
                "display_summary": "Elfogadott összefoglaló.",
                "display_body": "Elfogadott, teljes törzsszöveg.",
            },
        ])

        result = edition_processor.save_processed_content(client, "item-1", self.content)

        self.assertIsNone(result)
        self.assertEqual(client.update_calls, 2)
        self.assertEqual(client.select_calls, 2)
        self.assertEqual(self.content["title"], "Elfogadott cím")

    @patch("edition_processor.ai_gateway.get_active_model", return_value="gemini-test")
    @patch("edition_processor.time.sleep")
    def test_three_failed_readbacks_leave_item_uncompleted(self, _sleep, _model):
        pending = {
            "processing_status": "pending",
            "display_title": "Elfogadott cím",
            "display_summary": "Elfogadott összefoglaló.",
            "display_body": "Elfogadott, teljes törzsszöveg.",
        }
        client = FakeSupabase([pending, pending, pending])

        with self.assertRaisesRegex(RuntimeError, "3 próbálkozás után"):
            edition_processor.save_processed_content(client, "item-2", self.content)

        self.assertEqual(client.update_calls, 3)
        self.assertEqual(client.select_calls, 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
