import unittest
from unittest.mock import patch

from agora_offline_qa import evaluate_export_records
from agora_quality_gate import enforce_export_quality


def _position(topic, angle):
    return (
        f"{topic} esetében a {angle} nem pusztán elméleti kérdés, hanem a döntés következményeit "
        "közvetlenül meghatározó intézményi probléma. A történelmi tapasztalat arra figyelmeztet, "
        "hogy a hatalom gyakorlásának módját mindig a felelősség és az ellenőrizhetőség felől is "
        "vizsgálni kell. A döntéshozó szándéka önmagában nem bizonyítja az intézkedés helyességét, "
        "ezért a nyilvános indokokat és a tényleges következményeket külön kell mérlegelni. "
        "A közösség érdeke csak akkor érvényesülhet, ha a szabályok mindenkire következetesen "
        "vonatkoznak, és a hibás döntések korrigálhatók."
    )


def _figure(name, figure_id, topic, angle, question):
    return {
        "name": name,
        "figure_id": figure_id,
        "position": _position(topic, angle),
        "provocative_question": question,
        "evidence_notes": ["A történeti álláspont a dokumentált alapelvek hipotetikus alkalmazása."],
        "historical_source_urls": ["https://history.example/source"],
        "news_source_urls": ["https://news.example/article"],
    }


def _record(content_type, scope, event_id, figures, status="candidate"):
    verdict = (
        "A központosítás valóban gyorsíthatja a döntéshozatalt, viszont a független ellenőrzés "
        "nélkül a hatalom korlátlanná válhat, és sérülhetnek az érintettek jogai. "
        "Ezért a döntés sikerét nemcsak a gyorsaság, hanem a hatalom ellenőrizhetősége is meghatározza."
    )
    body = "\n\n".join(
        [f"### {item['name']} – vélemény" + "\n" + item["position"] + "\n**Kérdés:** " + item["provocative_question"] for item in figures]
        + ["### VITA", verdict]
    )
    return {
        "title": f"{scope} hír",
        "body": body,
        "source_url": "https://news.example/article",
        "status": status,
        "metadata": {
            "edition_date": "2026-12-08",
            "content_type": content_type,
            "source_references": [{"url": "https://news.example/article", "publisher": "Example"}],
            "verified_sources": [
                {"url": "https://news.example/article", "publisher": "Example", "source_code": "example"},
                {"url": "https://second.example/article", "publisher": "Second Example", "source_code": "second_example"},
            ],
            "news_items": [{
                "event_id": event_id, "scope": scope,
                "article_summaries": [{"title": "Magyarított hírcím", "summary": "A hír magyar összefoglalója."}],
                "translation_language": "hu", "source_summary_available": True,
                "verified_sources": [
                    {"url": "https://news.example/article", "publisher": "Example", "source_code": "example"},
                    {"url": "https://second.example/article", "publisher": "Second Example", "source_code": "second_example"},
                ],
            }],
            "historical_figures": figures,
            "agora_verdict": verdict,
        },
    }


def valid_records():
    return [
        _record("agora_hungary", "hungary", "hu-event", [
            _figure("Károlyi Mihály", "karolyi", "A központosítás", "az intézményi felelősség", "Ki vállalja a felelősséget, ha a központosított döntés kudarcot vall?"),
            _figure("Széchenyi István", "szechenyi", "A független ellenőrzés", "a nyilvános elszámoltathatóság", "Milyen biztosíték védi a közösséget a rosszul előkészített reformoktól?"),
        ]),
        _record("agora_world", "international", "world-event", [
            _figure("Montesquieu", "montesquieu", "A központosítás", "a hatalmi ágak elválasztása", "Ki ellenőrzi a döntéshozót, amikor a rendkívüli jogkör állandósul?"),
            _figure("Niccolò Machiavelli", "machiavelli", "A független ellenőrzés", "a következmények vállalása", "Meddig igazolható a politikai cél, ha az eszközök rombolják az intézményeket?"),
        ]),
    ]


class AgoraOfflineQualityTests(unittest.TestCase):
    def test_valid_export_records_pass_without_ai(self):
        report = evaluate_export_records(valid_records(), edition_date="2026-12-08")
        self.assertTrue(report["approved"], report["errors"])
        self.assertEqual(report["ai_calls"], 0)
        self.assertFalse(report["content_modified"])

    def test_duplicate_question_is_rejected(self):
        records = valid_records()
        records[1]["metadata"]["historical_figures"][0]["provocative_question"] = (
            records[0]["metadata"]["historical_figures"][0]["provocative_question"]
        )
        report = evaluate_export_records(records)
        self.assertFalse(report["approved"])
        self.assertTrue(any(item["code"] == "all_four_questions_unique" for item in report["checks"]))

    def test_more_than_one_displayed_source_is_rejected(self):
        records = valid_records()
        records[0]["metadata"]["source_references"].append(
            {"url": "https://other.example/story", "publisher": "Other"}
        )
        report = evaluate_export_records(records)
        self.assertFalse(report["approved"])
        self.assertTrue(any(item["code"] == "hungary_exactly_one_displayed_source" for item in report["checks"]))

    def test_missing_historical_evidence_url_is_rejected(self):
        records = valid_records()
        records[0]["metadata"]["historical_figures"][0]["historical_source_urls"] = []
        report = evaluate_export_records(records)
        self.assertFalse(report["approved"])
        self.assertTrue(any(item["code"] == "hungary_figure_1_historical_evidence" for item in report["checks"]))

    def test_post_publication_audit_requires_published_records(self):
        report = evaluate_export_records(valid_records(), require_published=True)
        self.assertFalse(report["approved"])
        self.assertEqual(report["summary"]["error_count"], 2)

    def test_shared_offline_validator_is_part_of_pre_persistence_quality_gate(self):
        with patch("agora_quality_gate.record_quality_gate") as record_gate:
            result = enforce_export_quality(
                valid_records(),
                {"approved": True, "status": "approved", "summary": {}},
                edition_date="2026-12-08",
            )
        self.assertTrue(result["approved"])
        self.assertTrue(result["offline_export_qa"]["approved"])
        self.assertEqual(result["offline_export_qa_engine"], "AGORA_OFFLINE_EXPORT_QA_M1")
        record_gate.assert_called_once()

    def test_pre_persistence_quality_gate_blocks_invalid_export_records(self):
        records = valid_records()
        records[0]["metadata"]["source_references"] = []
        with patch("agora_quality_gate.record_quality_gate"):
            with self.assertRaises(RuntimeError):
                enforce_export_quality(
                    records,
                    {"approved": True, "status": "approved", "summary": {}},
                    edition_date="2026-12-08",
                )

    def test_malformed_persisted_metadata_is_reported_not_crashed(self):
        report = evaluate_export_records([None, {"metadata": ["not", "an", "object"]}])
        self.assertFalse(report["approved"])
        self.assertTrue(any(item["code"] == "export_records_are_objects" for item in report["checks"]))

    def test_same_event_cannot_fill_both_agora_columns(self):
        records = valid_records()
        records[1]["metadata"]["news_items"][0]["event_id"] = "hu-event"
        report = evaluate_export_records(records)
        self.assertFalse(report["approved"])
        self.assertTrue(any(item["code"] == "hungary_and_world_events_distinct" for item in report["checks"]))


if __name__ == "__main__":
    unittest.main()
