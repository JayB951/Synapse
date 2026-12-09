"""Automatic AGORA QA for the two-person historical debate format."""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from agora_event_clustering import primary_source_article

from agora_pipeline import parse_datetime

QA_VERSION = "AGORA_TWO_VOICE_QA_M2"
REQUIRED_SCOPES = ("hungary", "international")


def _sentences(text):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if len(x.strip().split()) >= 4]


def _position_ok(text):
    words = len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű-]+\b", str(text or "")))
    return 4 <= len(_sentences(text)) <= 5 and 60 <= words <= 150


_HU_STOPWORDS = {
    "hogy", "mint", "mert", "ezért", "azonban", "szerint", "lehet", "kell",
    "ezzel", "annak", "ennek", "amely", "amelyet", "amelyik", "minden",
    "ilyen", "olyan", "között", "miatt", "alapján", "továbbá", "valóban",
    "döntés", "döntést", "döntése", "döntések", "következmény", "következmények",
    "politikai", "történelmi", "álláspont", "álláspontok", "esetében", "számára", "valamint",
}


def _argument_terms(text):
    return {
        token.casefold()
        for token in re.findall(r"[a-záéíóöőúüű0-9-]+", str(text or ""), flags=re.IGNORECASE)
        if len(token) >= 5 and token.casefold() not in _HU_STOPWORDS
    }


def _matching_terms(source_terms, target_terms):
    return {
        left for left in source_terms
        if any(
            left == right or (
                len(left) >= 7 and len(right) >= 7 and left[:7] == right[:7]
            )
            for right in target_terms
        )
    }


def _debate_engages_both(verdict, briefs):
    """Require the debate to engage at least two substantive terms from each position."""
    if len(briefs) != 2:
        return False
    verdict_terms = _argument_terms(verdict)
    first_terms = _argument_terms(briefs[0].get("position"))
    second_terms = _argument_terms(briefs[1].get("position"))
    first_overlap = _matching_terms(first_terms, verdict_terms)
    second_overlap = _matching_terms(second_terms, verdict_terms)
    contrast = re.search(
        r"\b(viszont|ugyanakkor|ezzel szemben|csakhogy|ám|noha|miközben|ellentét|ellenvetés|ellentmond|ütközik)\b",
        str(verdict or ""), flags=re.IGNORECASE,
    )
    return len(first_overlap) >= 2 and len(second_overlap) >= 2 and bool(contrast)


def _positions_are_distinct(briefs):
    if len(briefs) != 2:
        return False
    first = _argument_terms(briefs[0].get("position"))
    second = _argument_terms(briefs[1].get("position"))
    if not first or not second:
        return False
    similarity = len(first & second) / max(1, len(first | second))
    return similarity < 0.82


def _question_is_specific(question, position):
    question_terms = _argument_terms(question)
    position_terms = _argument_terms(position)
    return bool(_matching_terms(question_terms, position_terms))


def _questions_are_distinct(questions):
    normalized = [re.sub(r"\s+", " ", str(item or "").strip().casefold()) for item in questions]
    if len(normalized) != len(set(normalized)):
        return False
    token_sets = [_argument_terms(item) for item in normalized]
    for index, first in enumerate(token_sets):
        for second in token_sets[index + 1:]:
            if first and second and len(first & second) / max(1, len(first | second)) >= 0.82:
                return False
    return True


def evaluate_quality(pipeline, editorial, review=None, now=None):
    """No human-review dependency: approve only complete, source-grounded two-position packages."""
    now = now or datetime.now(timezone.utc)
    groups = {item.get("event_id"): item for item in pipeline.get("groups", [])}
    checks = []
    errors = []
    summaries = {}
    seen_figures = set()
    seen_questions = []

    def check(code, passed, message, scope=None):
        row = {"code": code, "passed": bool(passed), "severity": "error",
               "scope": scope, "message": message}
        checks.append(row)
        if not passed:
            errors.append(row)

    for scope in REQUIRED_SCOPES:
        item = editorial.get("daily_editorial", {}).get(scope) or {}
        selection = item.get("historical_selection") or {}
        package = item.get("commentary_package") or {}
        event_id = selection.get("event_id")
        event = groups.get(event_id)
        check(f"{scope}_event_selected", bool(event and event.get("scope") == scope),
              "A rovat saját, azonosítható híreseményt kapott.", scope)
        if not event:
            summaries[scope] = {"event_id": event_id, "figure_count": 0}
            continue

        latest = parse_datetime(event.get("latest_published_at"))
        age = (now - latest).total_seconds() / 3600 if latest else None
        check(f"{scope}_freshness", age is not None and -1 <= age <= 72,
              "A hír dátuma értelmezhető és legfeljebb 72 órás.", scope)
        articles = event.get("articles") or []
        primary_source = primary_source_article(event)
        primary_source_index = articles.index(primary_source) if primary_source in articles else None
        check(
            f"{scope}_one_verified_source",
            bool(primary_source),
            "A hírhez egy ellenőrizhető kiadó és egy érvényes eredeti cikk-URL szükséges.",
            scope,
        )

        if scope == "international":
            translated = event.get("hungarian_translation") or {}
            translated_articles = translated.get("articles") or []
            check("international_hungarian_translation",
                  translated.get("language") == "hu"
                  and translated.get("translation_mode") != "source_preserving_fallback"
                  and bool(translated.get("event_title"))
                  and primary_source_index is not None
                  and len(translated_articles) > primary_source_index
                  and bool(translated_articles[primary_source_index].get("title"))
                  and (not primary_source.get("summary")
                       or bool(translated_articles[primary_source_index].get("summary"))),
                  "A nemzetközi főhír címe és kiemelt cikkösszefoglalója magyarul elérhető.", scope)
            translation_review = translated.get("translation_review") or {}
            check("international_translation_editorial_review",
                  translation_review.get("approved") is True
                  and translation_review.get("factual_fidelity") is True
                  and translation_review.get("natural_hungarian") is True
                  and translation_review.get("complete_translation") is True,
                  "A fordítás független tényhűségi és magyar nyelvi ellenőrzése sikeres.", scope)

        figures = selection.get("figures") or []
        briefs = package.get("briefs") or []
        check(f"{scope}_exactly_two_figures",
              len(figures) == 2 and len({x.get("figure_id") for x in figures}) == 2,
              "Pontosan két különböző történelmi személy szükséges.", scope)
        check(f"{scope}_exactly_two_positions",
              len(briefs) == 2 and len({x.get("figure_id") for x in briefs}) == 2,
              "Pontosan két különálló történelmi álláspont szükséges.", scope)
        for figure in figures:
            fid = figure.get("figure_id")
            check(f"{scope}_{fid}_daily_unique", fid not in seen_figures,
                  "A személy nem ismétlődhet a magyar és nemzetközi AGORA között.", scope)
            if fid:
                seen_figures.add(fid)
        selected_figure_ids = {str(figure.get("figure_id") or "") for figure in figures}
        for brief in briefs:
            name = brief.get("figure_name") or brief.get("figure_id") or "Ismeretlen"
            figure_id = str(brief.get("figure_id") or "")
            check(f"{scope}_{name}_identity",
                  bool(figure_id and figure_id in selected_figure_ids
                       and brief.get("event_id") == event_id),
                  f"{name}: a véleménynek a kiválasztott személyhez és a saját hírhez kell tartoznia.", scope)
            check(f"{scope}_{name}_position",
                  _position_ok(brief.get("position")) and brief.get("deterministic_fallback") is not True,
                  f"{name}: 4–5 mondatos, legalább 60 szavas, valódi szerkesztői vélemény szükséges; helyi sablonpótlás nem publikálható.", scope)
            question = str(brief.get("provocative_question") or "").strip()
            check(f"{scope}_{name}_question",
                  question.endswith("?") and len(question.split()) >= 6
                  and _question_is_specific(question, brief.get("position"))
                  and brief.get("deterministic_question_fallback") is not True,
                  f"{name}: egyedi, az adott személy tényleges érveléséhez kapcsolódó kérdés szükséges.", scope)
            seen_questions.append(question)
            check(f"{scope}_{name}_evidence",
                  bool(brief.get("evidence_notes") and brief.get("historical_source_urls")
                       and brief.get("news_source_urls")),
                  f"{name}: történeti és hírforrás-alap szükséges.", scope)
        check(f"{scope}_positions_are_distinct", _positions_are_distinct(briefs),
              "A két személy álláspontja tartalmilag különbözzön, ne ugyanazt a sablonszöveget ismételje.", scope)
        check(f"{scope}_debate_not_fallback",
              package.get("deterministic_verdict_fallback") is not True
              and package.get("status") != "generated_with_fallback",
              "A VITA nem lehet automatikus helyettesítő összefoglaló; valódi, a két érvet ütköztető szöveg szükséges.", scope)
        verdict = str(package.get("verdict") or "").strip()
        verdict_sentences = [x for x in _sentences(verdict)]
        verdict_words = len(verdict.split())
        check(f"{scope}_verdict",
              2 <= len(verdict_sentences) <= 3 and 25 <= verdict_words <= 70,
              "A VITA 2–3 mondatos és 25–70 szavas.", scope)
        check(f"{scope}_verdict_engages_both_positions",
              _debate_engages_both(verdict, briefs),
              "A VITA mindkét konkrét álláspontra reagál, és kimondja az érvek közötti ellentétet.", scope)
        check(f"{scope}_package_counts",
              package.get("figure_count") == 2 and package.get("commentary_count") == 2
              and package.get("debate_count") == 1,
              "A csomag két álláspontot és egy VITA-zárást tartalmaz.", scope)
        summaries[scope] = {"event_id": event_id, "title": event.get("representative_title"),
                            "source_count": 1 if primary_source else 0, "figure_count": len(figures),
                            "position_count": len(briefs)}

    check("four_unique_personalized_questions", len(seen_questions) == 4 and _questions_are_distinct(seen_questions),
          "A négy provokatív kérdés legyen egymástól különböző és személyre szabott.")
    hu_id = (editorial.get("daily_editorial", {}).get("hungary", {}).get("historical_selection") or {}).get("event_id")
    world_id = (editorial.get("daily_editorial", {}).get("international", {}).get("historical_selection") or {}).get("event_id")
    check("distinct_hungarian_and_world_events", bool(hu_id and world_id and hu_id != world_id),
          "A magyar és a nemzetközi AGORA külön híreseményt dolgoz fel.")
    approved = not errors
    return {
        "qa_engine": QA_VERSION, "status": "approved" if approved else "blocked",
        "approved": approved, "generated_at": now.astimezone(timezone.utc).isoformat(),
        "summary": {"check_count": len(checks), "passed_count": sum(x["passed"] for x in checks),
                    "error_count": len(errors)},
        "scopes": summaries, "checks": checks, "errors": [x["message"] for x in errors],
        "human_review_required": False, "publishing_performed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--editorial", required=True)
    parser.add_argument("--output")
    parser.add_argument("--allow-pending", action="store_true")
    args = parser.parse_args()
    pipeline = json.loads(Path(args.input).read_text(encoding="utf-8"))
    editorial = json.loads(Path(args.editorial).read_text(encoding="utf-8"))
    result = evaluate_quality(pipeline, editorial)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    if not result["approved"] and not args.allow_pending:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
