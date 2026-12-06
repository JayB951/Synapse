import unittest
from unittest.mock import patch

from world_shards import collector_gateway


class CollectorGatewayTests(unittest.TestCase):
    def test_unsolved_discovery_delegates_scope_and_storage_client(self):
        client = object()
        expected = {"saved": 3, "skipped": 1}
        with patch("shards_collector_m14.collect_unsolved", return_value=expected) as collect:
            result = collector_gateway.collect_unsolved_candidates(
                client,
                scope_level=2,
            )
        self.assertIs(result, expected)
        collect.assert_called_once_with(client, scope_level=2)

    def test_default_scope_preserves_existing_collector_contract(self):
        client = object()
        with patch("shards_collector_m14.collect_unsolved", return_value=None) as collect:
            self.assertIsNone(collector_gateway.collect_unsolved_candidates(client))
        collect.assert_called_once_with(client, scope_level=0)


if __name__ == "__main__":
    unittest.main()
