"""Deterministic, AI-free validation of the AGORA records prepared for publication.

The same validator is used immediately before persistence and by the
post-publication diagnostic workflow. It never generates or rewrites content.
"""
import re
import unicodedata

from agora_editorial_qa import _debate_engages_both, _position_ok, _sentences

EXPECTED_TYPES = ("agora_hungary", "agora_world")


def _normalise(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _valid_urls(values):
    return isinstance(values, list) and bool(values) and all(
        isinstance(value, str) and value.startswith(("https://", "http://"))
        for value in values
    )


def evaluate_export_records(records, edition_date=None, require_published=False):
    """Validate the exact two records that the adapter sends to WORLD SHARDS."""
    input_records = list(records or [])
    records = [item for item in input_records if isinstance(item, dict)]
    checks = []
    errors = []

    def check(code, passed, message, scope=None):
        row = {
            "code": code,
            "passed": bool(passed),
            "severity": "error",
            "scope": scope,
            "message": message,
        }
        checks.append(row)
        if not passed:
            errors.append(row)

    check(
        "export_records_are_objects",
        len(records) == len(input_records),
        "Minden exportrekordnak objektumként olvasható adatnak kell lennie.",
    )
    actual_types = [
        (item.get("metadata") or {}).get("content_type")
        if isinstance(item.get("metadata"), dict) else None
        for item in records
    ]
    valid_types = all(isinstance(value, str) for value in actual_types)
    check(
        "export_exactly_two_agora_records",
        len(records) == 2 and valid_types and set(actual_types) == set(EXPECTED_TYPES),
        "Pontosan egy magyar és egy nemzetközi AGORA-rekord készülhet.",
    )

    by_type = {}
    for record in records:
        record_metadata = record.get("metadata")
        content_type = record_metadata.get("content_type") if isinstance(record_metadata, dict) else None
        if content_type in EXPECTED_TYPES and content_type not in by_type:
            by_type[content_type] = record

    all_figure_ids = set()
    all_figure_names = set()
    all_positions = []
    all_questions = []
    event_ids = set()
    scope_summaries = {}

    for content_type, scope in (("agora_hungary", "hungary"), ("agora_world", "international")):
        record = by_type.get(content_type)
        if not record:
            check(f"{scope}_record_present", False, "Az AGORA-rekord hiányzik.", scope)
            continue

        metadata = record.get("metadata")
        check(
            f"{scope}_metadata_object",
            isinstance(metadata, dict),
            "A rekord metaadatának JSON-objektumnak kell lennie.",
            scope,
        )
        if not isinstance(metadata, dict):
            metadata = {}
        check(f"{scope}_title_present", bool(str(record.get("title") or "").strip()), "A rekord címe nem lehet üres.", scope)
        check(f"{scope}_body_present", bool(str(record.get("body") or "").strip()), "A rekord törzse nem lehet üres.", scope)

        if edition_date:
            check(
                f"{scope}_edition_date",
                metadata.get("edition_date") == edition_date,
                "A rekord kiadási dátuma megegyezik az ellenőrzött kiadás dátumával.",
                scope,
            )
        if require_published:
            check(
                f"{scope}_published_status",
                record.get("status") == "published",
                "Az utólagos audit csak publikált AGORA-rekordot fogad el.",
                scope,
            )

        source_values = metadata.get("source_references")
        sources = [item for item in source_values if isinstance(item, dict)] if isinstance(source_values, list) else []
        check(
            f"{scope}_exactly_one_displayed_source",
            isinstance(source_values, list) and len(source_values) == 1
            and len(sources) == 1 and _valid_urls([item.get("url") for item in sources])
            and bool(sources[0].get("publisher") or sources[0].get("source_code")),
            "Pontosan egy érvényes forráshivatkozás jelenik meg a publikált AGORA-cikkben.",
            scope,
        )
        if len(sources) == 1:
            check(
                f"{scope}_source_url_consistent",
                record.get("source_url") == sources[0].get("url"),
                "A rekord fő forrás-URL-je megegyezik a megjelenített forrással.",
                scope,
            )

        news_values = metadata.get("news_items")
        news_items = [item for item in news_values if isinstance(item, dict)] if isinstance(news_values, list) else []
        check(
            f"{scope}_one_news_event",
            isinstance(news_values, list) and len(news_values) == 1
            and len(news_items) == 1 and bool(news_items[0].get("event_id")),
            "A rovat pontosan egy azonosítható híreseményt dolgoz fel.",
            scope,
        )
        if news_items:
            news_sources_value = news_items[0].get("sources")
            news_sources = (
                [item for item in news_sources_value if isinstance(item, dict)]
                if isinstance(news_sources_value, list) else []
            )
            check(
                f"{scope}_news_item_exactly_one_source",
                isinstance(news_sources_value, list) and len(news_sources_value) == 1
                and len(news_sources) == 1
                and _valid_urls([item.get("url") for item in news_sources])
                and bool(news_sources[0].get("publisher") or news_sources[0].get("source_code")),
                "A híresemény metaadata pontosan egy kiadót és egy érvényes eredeti cikk-URL-t őriz.",
                scope,
            )
            if len(sources) == 1 and len(news_sources) == 1:
                check(
                    f"{scope}_single_source_consistency",
                    sources[0].get("url") == news_sources[0].get("url")
                    and (sources[0].get("publisher") or sources[0].get("source_code"))
                    == (news_sources[0].get("publisher") or news_sources[0].get("source_code")),
                    "A cikk egyetlen hivatkozása és a híresemény metaadata ugyanazt az egy forrást tartalmazza.",
                    scope,
                )
            event_id = news_items[0].get("event_id")
            if isinstance(event_id, str) and event_id.strip():
                event_ids.add(event_id)
            check(
                f"{scope}_event_scope",
                news_items[0].get("scope") == scope,
                "A mentett hír scope-ja megegyezik az AGORA-blokk típusával.",
                scope,
            )
        if scope == "international":
            translated_values = news_items[0].get("article_summaries") if news_items else []
            translated_articles = (
                [item for item in translated_values if isinstance(item, dict)]
                if isinstance(translated_values, list) else []
            )
            translation_language = news_items[0].get("translation_language") if news_items else None
            summary_required = bool(news_items and news_items[0].get("source_summary_available"))
            check(
                "international_hungarian_news_text",
                bool(translation_language == "hu" and translated_articles
                     and translated_articles[0].get("title")
                     and (not summary_required or translated_articles[0].get("summary"))),
                "A World AGORA mentett hírcíme és – ha az eredeti forrás tartalmazott ilyet – összefoglalója magyar szöveggel rendelkezik.",
                scope,
            )

        figure_values = metadata.get("historical_figures")
        figures = [item for item in figure_values if isinstance(item, dict)] if isinstance(figure_values, list) else []
        check(
            f"{scope}_two_historical_figures",
            isinstance(figure_values, list) and len(figure_values) == 2
            and len(figures) == 2 and len({
                item.get("figure_id") for item in figures if item.get("figure_id")
            }) == 2,
            "A rovatban pontosan két különböző történelmi személy szerepel.",
            scope,
        )

        names = []
        positions = []
        for index, figure in enumerate(figures):
            name = str(figure.get("name") or "").strip()
            figure_id = figure.get("figure_id")
            position = str(figure.get("position") or "").strip()
            question = str(figure.get("provocative_question") or "").strip()
            prefix = f"{scope}_figure_{index + 1}"

            check(f"{prefix}_identity", bool(name and figure_id), "A történelmi személy neve és azonosítója kötelező.", scope)
            check(f"{prefix}_position_quality", _position_ok(position), "A vélemény 4–5 mondatos és 60–150 szavas.", scope)
            check(
                f"{prefix}_provocative_question",
                question.endswith("?") and len(question.split()) >= 6,
                "A személyhez legalább hat szavas, kérdőjellel záruló kérdés tartozik.",
                scope,
            )
            check(
                f"{prefix}_historical_evidence",
                bool(figure.get("evidence_notes")) and _valid_urls(figure.get("historical_source_urls") or []),
                "A történelmi állításokhoz bizonyítékjegyzet és érvényes történeti forrás szükséges.",
                scope,
            )
            check(
                f"{prefix}_news_evidence",
                _valid_urls(figure.get("news_source_urls") or []),
                "A véleményhez legalább egy érvényes hírforrás-URL szükséges.",
                scope,
            )

            normalized_name = _normalise(name)
            if normalized_name:
                names.append(normalized_name)
                all_figure_names.add(normalized_name)
            if figure_id:
                all_figure_ids.add(str(figure_id))
            if position:
                positions.append(position)
                all_positions.append(position)
            if question:
                all_questions.append(_normalise(question))

            body = str(record.get("body") or "")
            check(
                f"{prefix}_rendered_in_body",
                bool(name and f"### {name} – vélemény" in body and question in body),
                "A személy véleménye és kérdése ténylegesen bekerült a publikációs törzsbe.",
                scope,
            )

        check(
            f"{scope}_unique_figure_names",
            len(names) == len(set(names)),
            "A két személy neve nem ismétlődhet a rovaton belül.",
            scope,
        )

        verdict = str(metadata.get("agora_verdict") or "").strip()
        verdict_sentences = _sentences(verdict)
        verdict_words = len(verdict.split())
        check(
            f"{scope}_verdict_length",
            2 <= len(verdict_sentences) <= 3 and 25 <= verdict_words <= 70,
            "A VITA 2–3 mondatos és 25–70 szavas.",
            scope,
        )
        check(
            f"{scope}_verdict_engages_both_positions",
            _debate_engages_both(verdict, [{"position": value} for value in positions]),
            "A VITA mindkét konkrét álláspontra reagál és megnevezi a nézetkülönbséget.",
            scope,
        )
        check(
            f"{scope}_verdict_rendered",
            "### VITA" in str(record.get("body") or "") and verdict in str(record.get("body") or ""),
            "A VITA ténylegesen bekerült a publikációs törzsbe.",
            scope,
        )

        scope_summaries[scope] = {
            "content_type": content_type,
            "figure_count": len(figures),
            "source_count": len(sources),
            "event_id": news_items[0].get("event_id") if news_items else None,
        }

    check(
        "all_four_historical_figures_unique",
        len(all_figure_ids) == 4 and len(all_figure_names) == 4,
        "A négy történelmi személy azonosítója és neve a két rovat között is egyedi.",
    )
    check(
        "all_four_positions_unique",
        len({_normalise(value) for value in all_positions}) == len(all_positions),
        "A négy történelmi vélemény között nincs teljes szöveges ismétlés.",
    )
    check(
        "all_four_questions_unique",
        len(set(all_questions)) == len(all_questions),
        "A négy provokatív kérdés nem ismétlődhet.",
    )
    check(
        "hungary_and_world_events_distinct",
        len(event_ids) == 2,
        "A magyar és a nemzetközi rovat külön híreseményt dolgoz fel.",
    )

    approved = not errors
    return {
        "qa_engine": "AGORA_OFFLINE_EXPORT_QA_M1",
        "status": "approved" if approved else "blocked",
        "approved": approved,
        "summary": {
            "check_count": len(checks),
            "passed_count": sum(1 for item in checks if item["passed"]),
            "error_count": len(errors),
        },
        "scopes": scope_summaries,
        "checks": checks,
        "errors": [item["message"] for item in errors],
        "ai_calls": 0,
        "content_modified": False,
    }
