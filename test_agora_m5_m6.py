import unittest
from unittest.mock import patch

from agora_world_shards_adapter import build_content_item, build_content_items


def make_scope(scope, event_id, figure_prefix):
    people = [
        {"figure_id": figure_prefix + "_one", "figure_name": "Első történelmi szereplő",
         "figure_role": "politikai gondolkodó", "figure_lifespan": "1803–1876", "figure_nationality": "magyar",
         "position": "Az intézkedés konkrét mechanizmusa megmutatja, hogy a szabályozó mely piaci szereplők mozgásterét változtatja meg. "
           "A döntés tényleges hatása attól függ, hogyan reagálnak a beszállítók, a kereskedelmi láncok és a fogyasztók. "
           "A közölt indokokat el kell választani azoktól a következményektől, amelyeket még nem támaszt alá adat.",
         "provocative_question": "Ki viseli a költséget, ha a szabályozás módosítása után az árak mégsem csökkennek?", "relevance_check": {"news_connection": "A konkrét szabályozási döntés közvetlenül érinti a piaci szereplők ösztönzőit és az intézményi felelősséget.", "opinion_angle": "A döntést a politikai hatalom és a piaci ösztönzők tényleges következményei alapján ítélné meg.", "supporting_profile_fields": ["core_ideas", "decision_lens"]}},
        {"figure_id": figure_prefix + "_two", "figure_name": "Második történelmi szereplő",
         "figure_role": "jogfilozófus", "figure_lifespan": "1689–1755", "figure_nationality": "francia",
         "position": "A piaci szabadság csak akkor védhető, ha a verseny ténylegesen korlátozza a legerősebb szereplőket. "
           "A kiskereskedelmi láncok nagyobb árképzési mozgástere nem garantálja, hogy a fogyasztók alacsonyabb árakat kapnak. "
           "A döntés eredményét ezért a tényleges árrések és a beszállítói feltételek alapján kell megítélni.",
         "provocative_question": "Milyen bizonyíték igazolja, hogy a kivezetés valóban erősíti a fogyasztók helyzetét?", "relevance_check": {"news_connection": "A hír szabályozási változása felveti a végrehajtó hatalom és az intézményi kontroll kapcsolatát.", "opinion_angle": "A döntés hitelességét a jogi korlátok és a tényleges intézményi ellenőrzés alapján mérné.", "supporting_profile_fields": ["core_ideas", "decision_lens"]}}
    ]
    return {
        "status": "generated",
        "historical_selection": {"event_id": event_id, "figures": [
            {"figure_id": x["figure_id"], "name": x["figure_name"]} for x in people]},
        "commentary_package": {"figure_count": 2, "commentary_count": 2, "debate_count": 1,
            "briefs": people, "verdict": "Az első álláspont helyesen mutat rá a szabályozás közvetlen piaci hatására, de bizonyíték nélkül túl messzire megy a szereplők szándékainak megítélésében. "
              "A második érvelés erősebb abban, hogy a fogyasztói eredményt mérhető árakon és tényleges versenyen kéri számon."}
    }


def fixture():
    groups = []
    daily = {}
    for scope, event_id, prefix, title in (
        ("hungary", "hu1", "hu", "Magyar intézkedés"),
        ("international", "int1", "world", "Nemzetközi esemény"),
    ):
        articles = [
            {"source_code": "source_a", "source_name": "Elsődleges forrás", "title": title,
             "url": "https://example.org/primary", "published_at": "2026-12-02T05:10:00Z",
             "summary": "Az intézkedés és a döntéshozók tényei."},
            {"source_code": "source_b", "source_name": "Másik RSS-jelölt", "title": "Másik RSS-cikkjelölt",
             "url": "https://example.net/secondary", "published_at": "2026-12-02T05:00:00Z",
             "summary": "Külön RSS-jelölt, amelyet nem választunk ki a publikált cikkhez."},
        ]
        event = {"event_id": event_id, "scope": scope, "representative_title": title,
            "summary": "A hír rövid, magyar nyelvű összefoglalója.", "articles": articles}
        if scope == "international":
            event["hungarian_translation"] = {"language": "hu", "event_title": "Lefordított nemzetközi hír",
                "event_summary": "A nemzetközi esemény magyar összefoglalója.",
                "articles": [{"title": "Magyar cím", "summary": "Magyar összefoglaló."}] * 2}
        groups.append(event)
        daily[scope] = make_scope(scope, event_id, prefix)
    return {"groups": groups, "generated_at": "2026-12-02T05:30:00Z"}, {"daily_editorial": daily}


class AgoraPortraitFallbackTests(unittest.TestCase):
    def test_verified_current_edition_portraits_survive_wikipedia_failure(self):
        from agora_world_shards_adapter import _portrait_url

        expected = {
            "Montesquieu": "Charles_Montesquieu.jpg",
            "Clara Barton": "Portrait_of_Clara_Barton.jpg",
            "Winston Churchill": "Portrait_of_Winston_Churchill.jpg",
            "Niccolò Machiavelli": "Niccolo_Machiavelli.jpg",
        }
        with patch("agora_world_shards_adapter.requests.get", side_effect=RuntimeError("network unavailable")):
            for name, filename in expected.items():
                with self.subTest(name=name):
                    self.assertEqual(
                        _portrait_url(name),
                        f"https://commons.wikimedia.org/wiki/Special:FilePath/{filename}?width=320",
                    )


class AgoraAdapterTwoColumnTests(unittest.TestCase):
    def test_adapter_emits_two_separate_two_person_records(self):
        pipeline, editorial = fixture()
        with patch("agora_world_shards_adapter._portrait_url", return_value="https://upload.wikimedia.org/example.jpg"):
            records = build_content_items(pipeline, editorial, {"approved": True, "status": "approved"}, "2026-12-02")
        self.assertEqual(len(records), 2)
        self.assertEqual([x["metadata"]["content_type"] for x in records], ["agora_hungary", "agora_world"])
        for record in records:
            self.assertEqual(len(record["metadata"]["historical_figures"]), 2)
            self.assertEqual(len(record["metadata"]["source_references"]), 1)
            self.assertEqual(record["metadata"]["historical_figures"][0]["lifespan"], "1803–1876")
            self.assertEqual(record["metadata"]["historical_figures"][1]["lifespan"], "1689–1755")
            self.assertEqual(record["source_url"], "https://example.org/primary")
            self.assertIn("### VITA", record["body"])
            self.assertIn("Első történelmi szereplő", record["body"])
            self.assertEqual(record["metadata"]["historical_figures"][0]["image_url"], "https://upload.wikimedia.org/example.jpg")
        self.assertIn("Lefordított nemzetközi hír", records[1]["title"])
        self.assertNotIn("Másik RSS-cikkjelölt", records[0]["body"])

    def test_legacy_single_record_builder_preserves_two_scopes(self):
        pipeline, editorial = fixture()
        with patch("agora_world_shards_adapter._portrait_url", return_value=None):
            record = build_content_item(pipeline, editorial, {"approved": True, "status": "approved"}, "2026-12-02")
        self.assertEqual(len(record["metadata"]["news_items"]), 2)
        self.assertEqual(len(record["metadata"]["historical_figures"]), 4)

    def test_adapter_accepts_deterministic_person_without_ai_relevance_gate(self):
        pipeline, editorial = fixture()
        editorial["daily_editorial"]["hungary"]["commentary_package"]["briefs"][0].pop("relevance_check")
        records = build_content_items(
            pipeline, editorial, {"approved": True, "status": "approved"}, "2026-12-02"
        )
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["metadata"]["content_type"], "agora_hungary")

    def test_adapter_refuses_to_publish_world_agora_without_full_hungarian_translation(self):
        pipeline, editorial = fixture()
        pipeline["groups"][1].pop("hungarian_translation")
        with self.assertRaisesRegex(ValueError, "Hungarian translation is mandatory"):
            build_content_items(pipeline, editorial, {"approved": True, "status": "approved"}, "2026-12-02")

    def test_adapter_rejects_three_person_package(self):
        pipeline, editorial = fixture()
        editorial["daily_editorial"]["hungary"]["commentary_package"]["briefs"].append(
            editorial["daily_editorial"]["hungary"]["commentary_package"]["briefs"][0])
        with self.assertRaises(ValueError):
            build_content_items(pipeline, editorial, {"approved": True, "status": "approved"}, "2026-12-02")


if __name__ == "__main__":
    unittest.main()
