import unittest
from urllib.parse import urlparse, parse_qs
import uuid
import os
import json
import tempfile
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone
import send_edition_email
from send_edition_email import build_email_bodies, build_rating_links, validate_edition, send_email, load_local_archive, load_published_edition, save_delivery_receipt, email_content_status

class EditionEmailTests(unittest.TestCase):
    def setUp(self):
        self.edition = {
            "edition_date": "2026-11-26",
            "status": "published",
            "introduction": "Napi bevezető",
        }
        counts = {
            "research_frontier": 5,
            "art_of_the_day": 1,
            "the_thinker": 1,
            "fundamentals": 1,
            "battlefield": 1,
            "what_if": 1,
            "world_explorer": 3,
            "unsolved": 1,
            "music_of_the_day": 1,
            "monster_hunt": 1,
            "closing": 2,
            "vs": 1,
            "captain_bridge": 1,
        }
        self.items = []
        position = 1
        for section, count in counts.items():
            for index in range(count):
                self.items.append({
                    "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"world-shards-item-{position}")),
                    "content_item_id": f"content-{position}",
                    "section_code": section,
                    "position": position,
                    "editor_note": (
                        "MAGYAR AGORA" if position == 1 else
                        "WORLD AGORA" if position == 2 else None
                    ),
                    "processing_status": "completed",
                    "display_title": f"Cím {position}",
                    "display_summary": f"Összefoglaló {position}",
                    "display_body": f"Teljes szöveg {position}",
                })
                position += 1

    def test_email_content_status_reports_missing_agora_blocks_truthfully(self):
        items = [{"section_code": "research_frontier", "editor_note": "MAGYAR AGORA"}]
        self.assertEqual(email_content_status(items), "hiányzó AGORA-részek: WORLD AGORA")

    def test_email_content_status_reports_both_agora_blocks_when_present(self):
        items = [
            {"section_code": "research_frontier", "editor_note": "MAGYAR AGORA"},
            {"section_code": "research_frontier", "editor_note": "WORLD AGORA"},
        ]
        self.assertEqual(email_content_status(items), "mindkét AGORA-rovat benne")

    def test_world_explorer_exoplanet_email_renders_schematic_without_external_image(self):
        edition = {
            "edition_date": "2026-12-09",
            "status": "published",
            "introduction": "Napi bevezető",
            "metadata": {"publication_mode": "full"},
        }
        item = {
            "content_item_id": "planet-content",
            "section_code": "world_explorer",
            "position": 13,
            "processing_status": "completed",
            "display_title": "HD 8535 b",
            "display_summary": "Egy távoli exobolygó bemutatása.",
            "display_body": "A NASA adatai alapján készült részletes leírás.",
        }
        sources = {
            "planet-content": {
                "metadata": {
                    "world_explorer_type": "exoplanet",
                    "image_source": "WORLD SHARDS sematikus illusztráció; nem tényleges bolygófelvétel",
                },
            },
        }
        plain, rendered, _ = build_email_bodies(edition, [item], sources)
        self.assertIn("SEMATIKUS ILLUSZTRÁCIÓ", plain)
        self.assertIn("nem tényleges bolygófelvétel", plain)
        self.assertIn("SEMATIKUS ILLUSZTRÁCIÓ", rendered)
        self.assertIn("border-radius:50%", rendered)
        self.assertIn("background-color:#0b1423", rendered)
        self.assertNotIn('<img src=', rendered)

    def test_validates_and_renders_the_new_seventeen_item_roster(self):
        sections = (
            ["research_frontier"] * 5
            + ["art_of_the_day", "what_if", "vs", "music_of_the_day",
               "world_explorer", "language_of_the_day", "cisa_daily_challenge",
               "the_thinker", "unsolved", "team_up", "closing", "editorial_oracle"]
        )
        items = []
        for position, section in enumerate(sections, start=1):
            items.append({
                "id": str(uuid.uuid4()),
                "content_item_id": str(uuid.uuid4()),
                "section_code": section,
                "editor_note": "MAGYAR AGORA" if position == 1 else "WORLD AGORA" if position == 2 else None,
                "position": position,
                "processing_status": "completed",
                "display_title": f"Daily {section} {position}",
                "display_summary": "A date-specific summary.",
                "display_body": "A complete date-specific editorial body.",
            })
        edition = {
            "edition_date": "2026-12-08",
            "status": "published",
            "introduction": "Napi bevezető",
            "metadata": {"publication_mode": "full"},
        }
        validate_edition(edition, items)
        plain, html_body, _ = build_email_bodies(edition, items, {})
        self.assertIn("17/17 szerkesztett tartalom", html_body)
        self.assertIn("CISA DAILY CHALLENGE", plain)
        self.assertIn("LANGUAGE OF THE DAY", plain)
        self.assertIn("TEAM UP – CSAPATÉPÍTŐ KÜLDETÉS", plain)
        self.assertIn("SZERKESZTŐI JÓSDA", plain)

    def test_accepts_complete_published_edition(self):
        validate_edition(self.edition, self.items)

    def test_accepts_manual_partial_published_edition_and_labels_it(self):
        partial_edition = dict(self.edition, metadata={
            "publication_mode": "partial",
            "completed_count": 16,
            "expected_count": 20,
            "missing_positions": [4, 8, 12, 19],
        })
        partial_items = [dict(item) for item in self.items if item["position"] not in {4, 8, 12, 19}]
        validate_edition(partial_edition, partial_items)
        plain, rendered, _ = build_email_bodies(partial_edition, partial_items, {})
        self.assertIn("16/20 elkészült tartalom", plain)
        self.assertIn("A hiányzó rovatok nem készültek el", plain)

    def test_manual_section_email_can_load_a_draft_that_is_not_yet_publishable(self):
        edition_table = MagicMock()
        items_table = MagicMock()
        sources_table = MagicMock()
        edition_query = edition_table.select.return_value.eq.return_value
        edition_query.in_.return_value = edition_query
        edition_query.limit.return_value.execute.return_value.data = [{
            "id": "edition-draft",
            "edition_date": "2026-11-26",
            "title": "WORLD SHARDS",
            "introduction": "Napi bevezető",
            "status": "draft",
            "metadata": {"publication_mode": "partial"},
        }]
        partial_rows = [dict(item) for item in self.items]
        partial_rows[-1]["processing_status"] = "failed"
        partial_rows[-1]["display_title"] = None
        partial_rows[-1]["display_summary"] = None
        partial_rows[-1]["display_body"] = None
        items_table.select.return_value.eq.return_value.order.return_value.execute.return_value.data = partial_rows
        sources_table.select.return_value.in_.return_value.execute.return_value.data = []
        supabase = MagicMock()
        supabase.table.side_effect = [edition_table, items_table, sources_table]

        with patch.dict(os.environ, {
            "EMAIL_SECTION_CODE": "battlefield",
            "EDITION_DATE": "2026-11-26",
        }):
            edition, items, sources = load_published_edition(supabase)

        self.assertEqual(edition["status"], "draft")
        self.assertEqual(len(items), 19)
        self.assertEqual(sources, {})

    def test_rejects_draft_edition(self):
        draft = dict(self.edition, status="draft")
        with self.assertRaises(RuntimeError):
            validate_edition(draft, self.items)

    def test_accepts_complete_draft_for_local_archive_delivery(self):
        draft = dict(self.edition, status="draft")
        validate_edition(draft, self.items, require_published=False)

    def test_loads_complete_local_archive_without_supabase(self):
        today = "2026-11-26"  # Legacy archive must retain its original twenty-item contract.
        archive = {
            "schema_version": 1,
            "archive_type": "world_shards_edition",
            "edition": dict(self.edition, edition_date=today, status="published"),
            "items": self.items,
            "source_by_id": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            archive_path = os.path.join(directory, f"edition-{today}.json")
            with open(archive_path, "w", encoding="utf-8") as handle:
                json.dump(archive, handle)
            with patch.dict(os.environ, {"WORLD_SHARDS_ARCHIVE_DIR": directory, "EDITION_DATE": today}):
                edition, items, sources = load_local_archive()
        self.assertEqual(edition["edition_date"], today)
        self.assertEqual(len(items), 20)
        self.assertEqual(sources, {})

    def test_rejects_unpublished_local_archive(self):
        today = "2026-11-26"
        archive = {
            "schema_version": 1,
            "archive_type": "world_shards_edition",
            "edition": dict(self.edition, edition_date=today, status="draft"),
            "items": self.items,
            "source_by_id": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            archive_path = os.path.join(directory, f"edition-{today}.json")
            with open(archive_path, "w", encoding="utf-8") as handle:
                json.dump(archive, handle)
            with patch.dict(os.environ, {"WORLD_SHARDS_ARCHIVE_DIR": directory, "EDITION_DATE": today}):
                with self.assertRaises(RuntimeError):
                    load_local_archive()

    def test_draft_local_archive_falls_back_to_published_supabase_edition(self):
        with patch.dict(os.environ, {"EMAIL_SECTION_CODE": "", "GITHUB_OUTPUT": ""}, clear=False), \
             patch("send_edition_email.load_local_archive", side_effect=RuntimeError("draft archive is not deliverable")), \
             patch("send_edition_email.get_supabase_client", return_value=MagicMock()), \
             patch("send_edition_email.load_published_edition", return_value=(self.edition, self.items, {})) as load_published, \
             patch("send_edition_email.build_email_bodies", return_value=("plain", "<p>html</p>", "2026. 11. 26.")), \
             patch("send_edition_email.send_email", return_value=True) as send, \
             patch("send_edition_email.save_delivery_receipt"):
            send_edition_email.main()
        load_published.assert_called_once()
        send.assert_called_once()

    def test_delivery_receipt_is_written_after_success(self):
        from send_edition_email import TIMEZONE
        today = datetime.now(TIMEZONE).date().isoformat()
        edition = dict(self.edition, edition_date=today)
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"WORLD_SHARDS_ARCHIVE_DIR": directory}
        ):
            save_delivery_receipt(edition)
            with open(os.path.join(directory, "delivery-receipt.json"), encoding="utf-8") as handle:
                receipt = json.load(handle)
        self.assertEqual(receipt["edition_date"], today)
        self.assertEqual(receipt["status"], "sent")

    def test_retries_transient_smtp_connection_failure(self):
        class FakeSMTP:
            def __enter__(self):
                return self
            def __exit__(self, exc_type, exc, tb):
                return False
            def login(self, sender, password):
                return None
            def send_message(self, message):
                return None

        with patch.dict(os.environ, {
            "MAIL_USERNAME": "sender@example.org",
            "MAIL_PASSWORD": "test-password",
            "NOTIFY_EMAIL": "reader@example.org",
        }), patch("send_edition_email.smtplib.SMTP_SSL",
                 side_effect=[OSError("temporary network issue"), FakeSMTP()]) as smtp, \
             patch("send_edition_email.time.sleep"):
            self.assertTrue(send_email("plain", "<p>html</p>", "2026. 11. 28."))
            self.assertEqual(smtp.call_count, 2)

    def test_rejects_missing_article(self):
        with self.assertRaises(RuntimeError):
            validate_edition(self.edition, self.items[:-1])

    def test_rejects_incomplete_article(self):
        broken = [dict(item) for item in self.items]
        broken[0]["display_body"] = ""
        with self.assertRaises(RuntimeError):
            validate_edition(self.edition, broken)

    def test_email_contains_all_twenty_full_bodies(self):
        plain, rendered, date_label = build_email_bodies(self.edition, self.items, {})
        self.assertEqual(date_label, "2026. 11. 26.")
        for number in range(1, 21):
            self.assertIn(f"Teljes szöveg {number}", plain)
            self.assertIn(f"Teljes szöveg {number}", rendered)

    def test_email_opens_with_hungarian_then_world_agora(self):
        plain, rendered, _ = build_email_bodies(self.edition, self.items, {})
        self.assertLess(plain.index("MAGYAR AGORA"), plain.index("WORLD AGORA"))
        self.assertLess(plain.index("WORLD AGORA"), plain.index("Cím 3"))
        self.assertLess(rendered.index("Magyar AGORA"), rendered.index("WORLD AGORA"))
        self.assertLess(rendered.index("WORLD AGORA"), rendered.index("Cím 3"))

    def test_email_separates_both_agora_sections(self):
        plain, rendered, _ = build_email_bodies(self.edition, self.items, {})
        self.assertIn("MAGYAR AGORA", plain)
        self.assertIn("WORLD AGORA", plain)
        self.assertIn("Magyar AGORA", rendered)
        self.assertIn("WORLD AGORA", rendered)

    def test_agora_email_uses_two_structured_positions_and_primary_source_lead(self):
        sources = {
            "content-1": {
                "source_name": "MAGYAR AGORA",
                "source_url": "https://news.example/primary",
                "metadata": {
                    "news_items": [{"title": "Az árrésstop kivezetése",
                        "article_summaries": [{"summary": "A hír tényszerű magyar összefoglalója."}]}],
                    "historical_figures": [
                        {"name": "Első gondolkodó", "role": "politikai gondolkodó",
                         "position": "Az intézkedés konkrét piaci hatása az árrésekben mérhető."},
                        {"name": "Második gondolkodó", "role": "jogfilozófus",
                         "position": "A verseny tényleges működését kell vizsgálni."},
                    ],
                    "agora_verdict": "Az első érvelés helyesen nevezi meg a piaci mechanizmust, de túl messzire megy a bizonyítatlan szándékok feltételezésével. A második álláspont erősebb, mert mérhető fogyasztói eredményeket kér számon.",
                    "source_references": [
                        {"publisher": "Elsődleges hírforrás", "url": "https://news.example/primary"},
                        {"publisher": "Megerősítő forrás", "url": "https://other.example/confirm"},
                    ],
                },
            },
        }
        plain, rendered, _ = build_email_bodies(self.edition, self.items, sources)
        self.assertIn("Az árrésstop kivezetése", plain)
        self.assertIn("Első gondolkodó", plain)
        self.assertIn("Második gondolkodó", plain)
        self.assertIn("VITA", plain)
        self.assertLess(plain.index("Elsődleges hírforrás"), plain.index("Első gondolkodó"))
        self.assertIn("Megerősítő forrás: https://other.example/confirm", plain)
        self.assertIn("Az árrésstop kivezetése", rendered)
        self.assertIn("https://news.example/primary", rendered)
        self.assertIn("https://other.example/confirm", rendered)

    def test_agora_historical_portraits_are_rendered_in_email(self):
        sources = {
            "content-1": {
                "source_name": "ÖT",
                "source_url": "https://ot.hu/story",
                "metadata": {
                    "historical_figures": [
                        {
                            "name": "Deák Ferenc",
                            "role": "magyar államférfi",
                            "lifespan": "1803–1876",
                            "position": "A jogbiztonság és a felelős intézményi működés alapján kell megítélni a döntést.",
                            "provocative_question": "Ki vállalja a felelősséget a döntés következményeiért?",
                            "image_url": "https://images.example.org/deak.jpg",
                        }
                    ],
                    "news_items": [{"title": "Mai közéleti esemény",
                        "article_summaries": [{"summary": "A hír rövid magyar összefoglalója."}]}],
                    "source_references": [{"publisher": "ÖT", "url": "https://ot.hu/story"}],
                    "agora_verdict": "Az első érvelés az intézményi felelősséget hangsúlyozza. A második a következmények ellenőrzését kéri számon.",
                },
            }
        }
        plain, rendered, _ = build_email_bodies(self.edition, self.items, sources)
        self.assertIn("Portré: https://images.example.org/deak.jpg", plain)
        self.assertIn('src="https://images.example.org/deak.jpg"', rendered)
        self.assertIn("Deák Ferenc", rendered)
        self.assertIn("1803–1876", rendered)
        self.assertIn("1803–1876", plain)

    def test_agora_email_uses_neutral_50_50_graphic_and_edition_specific_links(self):
        sources = {
            "content-1": {"metadata": {"content_type": "agora_hungary"}},
            "content-2": {"metadata": {"content_type": "agora_world"}},
        }
        plain, rendered, _ = build_email_bodies(self.edition, self.items, sources)
        self.assertIn("50% – 50%", plain)
        self.assertIn("?edition=2026-11-26#agora-hungary", plain)
        self.assertIn("?edition=2026-11-26#agora-world", plain)
        self.assertIn("Az eredmény még nyitott", rendered)
        self.assertIn("width:50%", rendered)
        self.assertIn("#agora-hungary", rendered)
        self.assertIn("#agora-world", rendered)

    def test_monster_hunt_attacks_are_rendered_as_a_table(self):
        sources = {
            "content-16": {
                "metadata": {
                    "monster_hunt": {
                        "classes": {
                            "warrior": {"name": "Harcos", "attacks": [
                                {"id": "a1", "name": "Pajzscsapás", "description": "A pajzs erejével félrelöki az ellenfelet."}
                            ]},
                            "mage": {"name": "Mágus", "attacks": [
                                {"id": "a2", "name": "Jégnyíl", "description": "Dermesztő lövedéket indít."}
                            ]},
                            "thief": {"name": "Tolvaj", "attacks": [
                                {"id": "a3", "name": "Árnyékjárás", "description": "Lopakodva kerüli meg a szörnyet."}
                            ]},
                        },
                        "winners": {
                            "warrior": {"roll": 4, "attack_id": "a1"},
                            "mage": {"roll": 2, "attack_id": "a2"},
                            "thief": {"roll": 6, "attack_id": "a3"},
                        },
                    }
                }
            }
        }
        plain, rendered, _ = build_email_bodies(self.edition, self.items, sources)
        self.assertIn("KASZT | TÁMADÁS | LEÍRÁS", plain)
        self.assertIn("Pajzscsapás", plain)
        self.assertIn("<table", rendered)
        self.assertIn("Jégnyíl", rendered)
        self.assertIn("Dermesztő lövedéket indít.", rendered)

    def test_image_is_rendered_in_html_and_linked_in_plain_text(self):
        sources = {
            "content-6": {
                "source_name": "Art Institute",
                "source_url": "https://example.org/art",
                "image_url": "https://images.example.org/artwork.jpg",
                "metadata": {"alt_text": "Festmény részlete"},
            }
        }
        plain, rendered, _ = build_email_bodies(self.edition, self.items, sources)
        self.assertIn("Kép: https://images.example.org/artwork.jpg", plain)
        self.assertIn('src="https://images.example.org/artwork.jpg"', rendered)
        self.assertIn('alt="Festmény részlete"', rendered)

    def test_rejects_non_http_image_urls(self):
        from send_edition_email import get_image_details
        image, _ = get_image_details({"image_url": "javascript:alert(1)"})
        self.assertIsNone(image)

    def test_signed_rating_links_cover_all_five_scores(self):
        secret = "test-signing-secret-that-is-long-enough-123456"
        voter = str(uuid.uuid4())
        now = datetime(2026, 11, 26, tzinfo=timezone.utc)
        links = build_rating_links(
            self.items[2:3],
            "https://example.supabase.co",
            secret,
            voter,
            now=now,
        )
        item_id = self.items[2]["id"]
        self.assertEqual(set(links[item_id]), {1, 2, 3, 4, 5})
        query = parse_qs(urlparse(links[item_id][4]).query)
        self.assertEqual(query["rating"], ["4"])
        self.assertEqual(query["item_id"], [item_id])
        self.assertEqual(query["voter_token"], [voter])
        self.assertTrue(query["sig"][0])

    def test_email_renders_five_rating_links(self):
        secret = "test-signing-secret-that-is-long-enough-123456"
        links = build_rating_links(
            self.items[2:3],
            "https://example.supabase.co",
            secret,
            str(uuid.uuid4()),
            now=datetime(2026, 11, 26, tzinfo=timezone.utc),
        )
        _, rendered, _ = build_email_bodies(
            self.edition, self.items[2:3], {}, links
        )
        self.assertEqual(rendered.count('aria-label="1 csillag"'), 1)
        self.assertIn("A választás a megnyíló oldalon külön megerősítést igényel.", rendered)

if __name__ == "__main__":
    unittest.main()
