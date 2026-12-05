import unittest

from edition_stage_checkpoint import draft_is_complete, readiness_from_rows, readiness_from_draft_links


def record(section, metadata=None, image_url=None, body="A saved daily item"):
    return {
        "section_code": section,
        "status": "candidate",
        "body": body,
        "image_url": image_url,
        "source_url": "https://source.example/item" if section == "music_of_the_day" else None,
        "metadata": metadata or {},
    }


class EditionStageCheckpointTests(unittest.TestCase):
    def test_incomplete_draft_does_not_skip_collectors(self):
        sections = [
            "research_frontier", "research_frontier", "research_frontier",
            "research_frontier", "research_frontier", "art_of_the_day",
            "the_thinker", "fundamentals", "what_if", "world_explorer",
            "world_explorer", "world_explorer", "unsolved", "music_of_the_day",
            "monster_hunt", "vs", "captain_bridge", "closing", "closing",
        ]
        links = [
            {"section_code": section, "editor_note": "Automatikusan kiválasztva.", "position": index}
            for index, section in enumerate(sections, start=1)
        ]
        links[0]["editor_note"] = "MAGYAR AGORA"
        links[1]["editor_note"] = "WORLD AGORA"
        self.assertFalse(draft_is_complete(links))

    def test_incomplete_draft_forces_only_missing_m13_and_m14_collectors(self):
        sections = (
            ["research_frontier"] * 5
            + ["art_of_the_day", "the_thinker"]
            + ["world_explorer"] * 3
            + ["what_if", "music_of_the_day", "monster_hunt", "vs", "captain_bridge"]
            + ["closing"] * 2
        )
        links = [
            {
                "content_item_id": f"content-{index}",
                "section_code": section,
                "editor_note": (
                    "MAGYAR AGORA" if index == 0 else
                    "WORLD AGORA" if index == 1 else
                    "Automatikusan kiválasztva."
                ),
            }
            for index, section in enumerate(sections)
        ]
        metadata = {
            "content-7": {"world_explorer_type": "life"},
            "content-8": {"world_explorer_type": "exoplanet"},
        }
        readiness = readiness_from_draft_links(links, metadata)
        self.assertTrue(readiness["core"])
        self.assertFalse(readiness["m13"])
        self.assertFalse(readiness["m14"])
        self.assertTrue(readiness["music"])
        self.assertTrue(readiness["agora"])
        self.assertTrue(readiness["world_explorer_space"])
        self.assertTrue(readiness["what_if"])
        self.assertTrue(readiness["monster_hunt"])
        self.assertTrue(readiness["vs"])
        self.assertTrue(readiness["captain_bridge"])

    def test_only_exact_twenty_item_draft_with_two_agora_notes_is_complete(self):
        sections = [
            "research_frontier"] * 5 + [
            "art_of_the_day", "the_thinker", "fundamentals", "battlefield",
            "what_if", "world_explorer", "world_explorer", "world_explorer",
            "unsolved", "music_of_the_day", "monster_hunt", "vs",
            "captain_bridge", "closing", "closing",
        ]
        links = [
            {"section_code": section, "editor_note": "Automatikusan kiválasztva.", "position": index}
            for index, section in enumerate(sections, start=1)
        ]
        links[0]["editor_note"] = "MAGYAR AGORA"
        links[1]["editor_note"] = "WORLD AGORA"
        self.assertTrue(draft_is_complete(links))

    def test_complete_saved_sections_are_reusable_without_regeneration(self):
        rows = [
            record("research_frontier") for _ in range(3)
        ] + [
            record("art_of_the_day"),
        ]
        for section in ("the_thinker", "battlefield", "fundamentals"):
            rows.extend(record(section, image_url="https://img.example/battle.jpg" if section == "battlefield" else None) for _ in range(5))
        rows.extend(record("world_explorer", image_url="https://img.example/place.jpg") for _ in range(5))
        rows.extend([
            record("unsolved"),
            record("closing", {"comic_number": 3332}),
            record("closing", {"joke_id": 123}),
            record("music_of_the_day", {"edition_date": "2026-12-03", "track_name": "Song", "artist_name": "Artist"}),
            record("research_frontier", {"edition_date": "2026-12-03", "content_type": "agora_hungary"}),
            record("research_frontier", {"edition_date": "2026-12-03", "content_type": "agora_world"}),
            record("world_explorer", {"edition_date": "2026-12-03", "world_explorer_type": "life"}),
            record("world_explorer", {"edition_date": "2026-12-03", "world_explorer_type": "exoplanet"}),
            record("what_if", {"edition_date": "2026-12-03"}),
            record("monster_hunt", {"edition_date": "2026-12-03"}),
            record("vs", {"edition_date": "2026-12-03"}),
            record("captain_bridge", {"edition_date": "2026-12-03"}),
        ])
        readiness = readiness_from_rows(rows, "2026-12-03")
        self.assertTrue(all(readiness.values()))

    def test_missing_agora_scope_and_music_are_the_only_daily_gaps(self):
        rows = [
            record("research_frontier") for _ in range(3)
        ] + [record("art_of_the_day")]
        for section in ("the_thinker", "battlefield", "fundamentals"):
            rows.extend(record(section, image_url="https://img.example/battle.jpg" if section == "battlefield" else None) for _ in range(5))
        rows.extend(record("world_explorer", image_url="https://img.example/place.jpg") for _ in range(5))
        rows.extend([
            record("unsolved"),
            record("closing", {"comic_number": 3332}),
            record("closing", {"joke_id": 123}),
            record("research_frontier", {"edition_date": "2026-12-03", "content_type": "agora_hungary"}),
            record("world_explorer", {"edition_date": "2026-12-03", "world_explorer_type": "life"}),
            record("world_explorer", {"edition_date": "2026-12-03", "world_explorer_type": "exoplanet"}),
            record("what_if", {"edition_date": "2026-12-03"}),
            record("monster_hunt", {"edition_date": "2026-12-03"}),
            record("vs", {"edition_date": "2026-12-03"}),
            record("captain_bridge", {"edition_date": "2026-12-03"}),
        ])
        readiness = readiness_from_rows(rows, "2026-12-03")
        self.assertTrue(readiness["core"])
        self.assertTrue(readiness["m13"])
        self.assertTrue(readiness["m14"])
        self.assertFalse(readiness["music"])
        self.assertFalse(readiness["agora"])
        self.assertTrue(readiness["world_explorer_space"])


if __name__ == "__main__":
    unittest.main()
