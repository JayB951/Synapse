import logging

import pytest

from world_shards.section_handlers import (
    art_of_the_day, battlefield, fundamentals, the_thinker, unsolved,
)
from world_shards.quality_policy import QualityGateError
from world_shards.content_generation import generate_content_with_retries


@pytest.mark.parametrize(
    ("module", "section", "expected_fields"),
    [
        (battlefield, "battlefield", "military_analysis_substantive"),
        (fundamentals, "fundamentals", "worked_example_present"),
        (the_thinker, "the_thinker", "reasoning_reconstructed"),
        (art_of_the_day, "art_of_the_day", "visual_analysis_responsible"),
    ],
)
def test_section_review_uses_its_own_quality_contract(module, section, expected_fields):
    seen = {}

    def reviewer(source, generated):
        return {"ok": True}

    def reconcile(actual_section, source, generated, verdict, fields):
        seen.update(section=actual_section, fields=fields)
        return verdict

    result = module.review(
        {"title": "source"}, {"title": "generated"},
        reviewer=reviewer, reconcile=reconcile,
    )
    assert result == {"ok": True}
    assert seen["section"] == section
    assert expected_fields in seen["fields"]


def test_unsolved_deterministic_gate_accepts_a_grounded_open_case():
    body = (
        "The case remains unresolved because investigators never established "
        "what happened to the missing expedition. Several witnesses described "
        "different events, and the surviving records do not resolve those "
        "contradictions. The available evidence supports more than one account, "
        "but none can be confirmed. Researchers continue to examine the records "
        "and the physical evidence. The central question is still open: what "
        "happened to the expedition, and why did it disappear?"
    )
    unsolved.validate(
        {"title": "Missing expedition"},
        {"title": "The missing expedition", "body": body},
        logging.getLogger("test"),
    )


def test_unsolved_deterministic_gate_rejects_missing_open_question():
    with pytest.raises(QualityGateError):
        unsolved.validate(
            {"title": "Missing expedition"},
            {"title": "The missing expedition", "body": "A short summary."},
            logging.getLogger("test"),
        )


def test_content_generation_keeps_schema_and_bounded_parse_retry():
    calls = {"model": 0, "parse": 0}

    def call_gemini(prompt, response_schema=None):
        calls["model"] += 1
        assert response_schema == {"schema": "research"}
        return "response"

    def parse(text, section_code=None, source=None):
        calls["parse"] += 1
        if calls["parse"] == 1:
            raise RuntimeError("invalid json")
        return {"title": "ok", "summary": "ok", "body": "ok"}

    result = generate_content_with_retries(
        "research_frontier", {"metadata": {}},
        build_prompt=lambda section, source: "prompt",
        call_gemini=call_gemini,
        parse_generated_content=parse,
        logger=logging.getLogger("test"),
        research_frontier_schema={"schema": "research"},
        joke_twopart_schema={"schema": "joke"},
        json_retry_limit=1,
    )
    assert result["title"] == "ok"
    assert calls == {"model": 2, "parse": 2}
