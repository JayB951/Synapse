import unittest

from edition_stage_checkpoint import (
    draft_is_complete,
    readiness_from_rows,
    readiness_from_draft_links,
)


def record(section, metadata=None, image_url=None, body="A saved daily item", source_url=None,
           title="Saved daily item", summary="A saved daily item"):
    return {
        "section_code": section,
        "status": "candidate",
        "title": title,
        "summary": summary,
        "body": body,
        "image_url": image_url,
        "source_url": source_url,
        "metadata": metadata or {},
    }


def valid_unsolved_record():
    return record(
        "unsolved",
        title="Mary Celeste",
        summary="The evidence remains inconclusive about why the crew left the vessel.",
        body=(
            "The Mary Celeste was discovered abandoned in the Atlantic Ocean. "
            "The crew was missing, and the evidence remains inconclusive about why "
            "the crew left the vessel. Several explanations have been proposed, but "
            "none has been established as definitive."
        ),
    )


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
            str(row["content_item_id"]): ({"comic_number": 3332} if row["section_code"] == "closing" else {})
            for row in links
        }
        readiness = readiness_from_draft_links(links, metadata, "2026-12-08")
        self.assertFalse(readiness["m14"])

    def test_even_day_draft_rejects_generic_unsolved_candidate(self):
        links = links_for_even_day()
        metadata = {
            str(row["content_item_id"]): ({"comic_number": 3332} if row["section_code"] == "closing" else {})
            for row in links
        }
        content = {
            str(row["content_item_id"]): (
                record("unsolved", title="The Unexplained Files",
                       summary="A television series about unexplained phenomena.")
                if row["section_code"] == "unsolved" else {}
            )
            for row in links
        }
        readiness = readiness_from_draft_links(
            links, metadata, "2026-12-08", content_by_id=content
        )
        self.assertFalse(readiness["m14"])

    def test_even_day_m14_is_ready_only_with_usable_unsolved_case_and_comic(self):
        links = links_for_even_day()
        metadata = {
            str(row["content_item_id"]): ({"comic_number": 3332} if row["section_code"] == "closing" else {})
            for row in links
        }
        content = {
            str(row["content_item_id"]): (
                valid_unsolved_record() if row["section_code"] == "unsolved" else {}
            )
            for row in links
        }
        readiness = readiness_from_draft_links(
            links, metadata, "2026-12-08", content_by_id=content
        )
        self.assertTrue(readiness["m14"])

    def test_odd_day_requires_joke_but_not_unsolved(self):
        rows = [record("closing", {"joke_id": 42})]
        readiness = readiness_from_rows(rows, "2026-12-09")
        self.assertTrue(readiness["m14"])

    def test_even_day_candidate_readiness_rejects_generic_unsolved_candidates(self):
        rows = (
            [record("research_frontier") for _ in range(3)]
            + [record("art_of_the_day")]
            + [record("the_thinker")]
            + [record("unsolved", title="The Unexplained Files",
                      summary="A television series about unexplained phenomena.")]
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
        self.assertFalse(readiness["m14"])
        self.assertTrue(readiness["world_explorer_space"])
        self.assertTrue(readiness["agora"])
        self.assertTrue(readiness["music"])

    def test_even_day_candidate_readiness_accepts_usable_named_unsolved_case(self):
        rows = (
            [record("unsolved", title=valid_unsolved_record()["title"],
                    summary=valid_unsolved_record()["summary"],
                    body=valid_unsolved_record()["body"])]
            + [record("closing", {"comic_number": 3332})]
        )
        readiness = readiness_from_rows(rows, "2026-12-08")
        self.assertTrue(readiness["m14"])


if __name__ == "__main__":
    unittest.main()
