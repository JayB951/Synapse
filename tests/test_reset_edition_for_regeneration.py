import unittest
from types import SimpleNamespace
from unittest.mock import patch

import reset_edition_for_regeneration as reset


class FakeQuery:
    def __init__(self, client, table):
        self.client = client
        self.table = table
        self.filters = []
        self.operation = "select"
        self.limit_value = None

    def select(self, fields):
        self.operation = "select"
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def eq(self, field, value):
        self.filters.append(("eq", field, value))
        return self

    def in_(self, field, values):
        self.filters.append(("in", field, list(values)))
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def order(self, field):
        return self

    def execute(self):
        rows = list(self.client.tables.get(self.table, []))
        for operation, field, expected in self.filters:
            if operation == "eq":
                rows = [row for row in rows if row.get(field) == expected]
            else:
                rows = [row for row in rows if row.get(field) in expected]
        if self.limit_value is not None:
            rows = rows[:self.limit_value]
        if self.operation == "delete":
            ids = {row.get("id") for row in rows}
            self.client.tables[self.table] = [
                row for row in self.client.tables.get(self.table, [])
                if row.get("id") not in ids
            ]
            if self.table == "shard_editions":
                self.client.tables["shard_edition_items"] = [
                    row for row in self.client.tables.get("shard_edition_items", [])
                    if row.get("edition_id") not in ids
                ]
            return SimpleNamespace(data=rows)
        return SimpleNamespace(data=rows)


class FakeClient:
    def __init__(self, edition_id=reset.SUPERSEDED_EDITION_ID, item_count=17, monster=False):
        self.remote = self
        self.tables = {
            "shard_editions": [{
                "id": edition_id,
                "edition_date": reset.TARGET_DATE,
                "status": "published",
            }],
            "shard_edition_items": [
                {
                    "id": f"item-{index}",
                    "edition_id": reset.SUPERSEDED_EDITION_ID,
                    "position": index,
                    "section_code": "monster_hunt" if monster and index == 1 else "closing",
                    "content_item_id": f"content-{index}",
                }
                for index in range(1, item_count + 1)
            ],
            "shard_article_feedback": [],
            "shard_article_ratings": [],
            "shard_agora_votes": [],
        }

    def table(self, name):
        return FakeQuery(self, name)


class ResetEditionTests(unittest.TestCase):
    def test_deletes_only_the_exact_superseded_edition_and_cascaded_items(self):
        client = FakeClient()
        with patch.object(reset, "get_client", return_value=client), patch.dict(
            "os.environ", {"EDITION_DATE": reset.TARGET_DATE}
        ):
            reset.main()
        self.assertEqual(client.tables["shard_editions"], [])
        self.assertEqual(client.tables["shard_edition_items"], [])

    def test_preserves_any_replacement_edition_with_a_different_id(self):
        client = FakeClient(edition_id="new-edition-id", item_count=18, monster=True)
        removed = reset.reset_superseded_edition(client, reset.TARGET_DATE)
        self.assertFalse(removed)
        self.assertEqual(len(client.tables["shard_editions"]), 1)
        self.assertEqual(len(client.tables["shard_edition_items"]), 18)

    def test_refuses_to_delete_if_old_edition_item_count_changed(self):
        client = FakeClient(item_count=16)
        with self.assertRaisesRegex(RuntimeError, "elemszáma megváltozott"):
            reset.reset_superseded_edition(client, reset.TARGET_DATE)
        self.assertEqual(len(client.tables["shard_editions"]), 1)

    def test_refuses_to_delete_if_monster_hunt_is_already_present(self):
        client = FakeClient(monster=True)
        with self.assertRaisesRegex(RuntimeError, "már tartalmaz szörnyvadászatot"):
            reset.reset_superseded_edition(client, reset.TARGET_DATE)
        self.assertEqual(len(client.tables["shard_editions"]), 1)

    def test_refuses_to_delete_if_user_interactions_exist(self):
        client = FakeClient()
        client.tables["shard_article_ratings"] = [{
            "id": "rating-1", "edition_item_id": "item-1"
        }]
        with self.assertRaisesRegex(RuntimeError, "shard_article_ratings"):
            reset.reset_superseded_edition(client, reset.TARGET_DATE)
        self.assertEqual(len(client.tables["shard_editions"]), 1)


if __name__ == "__main__":
    unittest.main()
