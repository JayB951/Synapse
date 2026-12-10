import unittest

from manual_section_recovery import agora_insertion_position, select_missing_agora_parts


class ManualAgoraRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.hungary = {
            "id": "agora-hu",
            "metadata": {"content_type": "agora_hungary"},
        }
        self.world = {
            "id": "agora-world",
            "metadata": {"content_type": "agora_world"},
        }

    def test_missing_draft_links_require_both_agora_parts(self):
        selected = select_missing_agora_parts(
            [],
            {
                "agora_hungary": [self.hungary],
                "agora_world": [self.world],
            },
        )
        self.assertEqual(selected, {
            "agora_hungary": self.hungary,
            "agora_world": self.world,
        })

    def test_existing_hungarian_part_only_inserts_missing_world_part(self):
        existing = [{
            "section_code": "research_frontier",
            "editor_note": "MAGYAR AGORA",
            "content_item_id": "already-linked-hu",
        }]
        selected = select_missing_agora_parts(
            existing,
            {
                "agora_hungary": [self.hungary],
                "agora_world": [self.world],
            },
        )
        self.assertEqual(selected, {"agora_world": self.world})

    def test_existing_two_agora_parts_do_not_create_more_links(self):
        existing = [
            {"section_code": "research_frontier", "editor_note": "MAGYAR AGORA", "content_item_id": "hu"},
            {"section_code": "research_frontier", "editor_note": "WORLD AGORA", "content_item_id": "world"},
        ]
        selected = select_missing_agora_parts(
            existing,
            {
                "agora_hungary": [self.hungary],
                "agora_world": [self.world],
            },
        )
        self.assertEqual(selected, {})

    def test_both_missing_parts_are_inserted_at_the_front(self):
        self.assertEqual(agora_insertion_position([], ["agora_hungary", "agora_world"]), 1)

    def test_missing_world_part_is_inserted_immediately_after_hungary(self):
        existing = [{
            "section_code": "research_frontier",
            "editor_note": "MAGYAR AGORA",
            "position": 1,
        }]
        self.assertEqual(agora_insertion_position(existing, ["agora_world"]), 2)

    def test_missing_hungarian_part_is_inserted_before_world(self):
        existing = [{
            "section_code": "research_frontier",
            "editor_note": "WORLD AGORA",
            "position": 1,
        }]
        self.assertEqual(agora_insertion_position(existing, ["agora_hungary"]), 1)

    def test_already_linked_candidate_is_not_reused_for_missing_part(self):
        existing = [{
            "section_code": "research_frontier",
            "editor_note": "MAGYAR AGORA",
            "content_item_id": "agora-world",
        }]
        selected = select_missing_agora_parts(
            existing,
            {"agora_world": [self.world]},
        )
        self.assertEqual(selected, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
