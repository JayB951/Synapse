import unittest

from edition_stage_checkpoint import (
    draft_is_complete,
    readiness_from_rows,
    readiness_from_draft_links,
)


def record(section, metadata=None, image_url=None, body="A saved daily item", source_url=None):
    return {
        "section_code": section,
        "status": "candidate",
        "body": body,
        "image_url": image_url,
        "source_url": source_url,
        "metadata": metadata or {},
    }


def links_for_even_day():
    sections = (
        ["research_frontier"] * 5
        + ["art_of_the_day", "what_if", "vs", "music_of_the_day",
           "world_explorer", "language_of_the_day", "cisa_daily_challenge",
           "the_thinker", "unsolved", "team_up", "closing", "editorial_oracle"]
    )
    links = [
        {"section_code": section, "editor_note": "Automatikusan kiválasztva.", "position": index,
         "content_item_id": f"content-{index}"}
        for index, section in enumerate(sections, start=1)
    ]
    links[0]["editor_note"] = "MAGYAR AGORA"
    links[1]["editor_note"] = "WORLD AGORA"
    return links


class EditionStageCheckpointTests(unittest.TestCase):
    def test_exact_even_day_seventeen_item_draft_is_complete(self):
        links = links_for_even_day()
        self.assertEqual(len(links), 17)
        self.assertTrue(draft_is_complete(links, "2026-12-08"))

    def test_old_twenty_item_composition_is_not_treated_as_complete(self):
        links = links_for_even_day() + [
            {"section_code": "closing", "editor_note": "Automatikusan kiválasztva.", "position": 18},
            {"section_code": "closing", "editor_note": "Automatikusan kiválasztva.", "position": 19},
            {"section_code": "closing", "editor_note": "Automatikusan kiválasztva.", "position": 20},
        ]
        self.assertFalse(draft_is_complete(links, "2026-12-08"))

    def test_even_day_requires_unsolved_and_comic_not_two_jokes(self):
        links = links_for_even_day()
        links = [row for row in links if row["section_code"] != "unsolved"]
        metadata = {
            str(row["content_item_id"]): ({"joke_id": 123} if row["section_code"] == "closing" else {})
            for row in links
        }
        readiness = readiness_from_draft_links(links, metadata, "2026-12-08")
        self.assertFalse(readiness["m14"])

    def test_even_day_m14_is_ready_with_unsolved_and_comic(self):
        links = links_for_even_day()
        metadata = {
            str(row["content_item_id"]): ({"comic_number": 3332} if row["section_code"] == "closing" else {})
            for row in links
        }
        readiness = readiness_from_draft_links(links, metadata, "2026-12-08")
        self.assertTrue(readiness["m14"])

    def test_odd_day_requires_joke_but_not_unsolved(self):
        rows = [record("closing", {"joke_id": 42})]
        readiness = readiness_from_rows(rows, "2026-12-09")
        self.assertTrue(readiness["m14"])

    def test_even_day_candidate_readiness_uses_selected_world_explorer_source(self):
        rows = (
            [record("research_frontier") for _ in range(3)]
            + [record("art_of_the_day")]
            + [record("the_thinker")]
            + [record("unsolved")]
            + [record("closing", {"comic_number": 3332})]
            + [record("world_explorer", {"edition_date": "2026-12-08", "world_explorer_type": "exoplanet"})]
            + [record("music_of_the_day", {"edition_date": "2026-12-08", "track_name": "Song", "artist_name": "Artist"}, source_url="https://music.example/song")]
            + [record("research_frontier", {"edition_date": "2026-12-08", "content_type": "agora_hungary"})]
            + [record("research_frontier", {"edition_date": "2026-12-08", "content_type": "agora_world"})]
            + [record("what_if", {"edition_date": "2026-12-08"})]
            + [record("vs", {"edition_date": "2026-12-08"})]
            + [record("team_up", {"edition_date": "2026-12-08", "content_type": "team_up"})]
        )
        readiness = readiness_from_rows(rows, "2026-12-08")
        self.assertTrue(readiness["core"])
        self.assertTrue(readiness["m13"])
        self.assertTrue(readiness["m14"])
        self.assertTrue(readiness["world_explorer_space"])
        self.assertTrue(readiness["agora"])
        self.assertTrue(readiness["music"])


if __name__ == "__main__":
    unittest.main()
