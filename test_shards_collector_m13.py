import unittest
from types import SimpleNamespace

import shards_collector_m13


class FakeQuery:
    def __init__(self):
        self.operations = []
    def select(self, value):
        self.operations.append(("select", value)); return self
    def eq(self, key, value):
        self.operations.append(("eq", key, value)); return self
    def gte(self, key, value):
        self.operations.append(("gte", key, value)); return self
    def order(self, key, desc=False):
        self.operations.append(("order", key, desc)); return self
    def limit(self, value):
        self.operations.append(("limit", value)); return self
    def execute(self):
        return SimpleNamespace(data=[])


class FakeSupabase:
    def __init__(self):
        self.query = FakeQuery()
    def table(self, name):
        self.table_name = name
        return self.query


class M13BackfillScopeTests(unittest.TestCase):
    def test_world_explorer_backfill_only_scans_recent_candidate_records(self):
        client = FakeSupabase()
        shards_collector_m13.backfill_world_explorer_images(client)
        self.assertIn(("eq", "status", "candidate"), client.query.operations)
        self.assertTrue(any(op[0] == "gte" and op[1] == "collected_at" for op in client.query.operations))
        self.assertIn(("order", "collected_at", True), client.query.operations)
        self.assertIn(("limit", 12), client.query.operations)

    def test_battlefield_backfill_uses_bounded_recent_candidates(self):
        client = FakeSupabase()
        shards_collector_m13.backfill_battlefield_images(client)
        self.assertIn(("eq", "status", "candidate"), client.query.operations)
        self.assertTrue(any(op[0] == "gte" and op[1] == "collected_at" for op in client.query.operations))
        self.assertIn(("limit", 100), client.query.operations)


if __name__ == "__main__":
    unittest.main()
