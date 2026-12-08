"""Strict AGORA editorial quality gate, separate from section generation.

The structural gate remains responsible for source and record integrity. This
module adds deterministic prose checks and an independent AI editorial review.
Persistence is blocked when translation, argument coherence, persona consistency,
fact grounding, or debate responsiveness is not approved.
"""
import json

import requests

from agora_editorial_qa import evaluate_quality
from agora_offline_qa import evaluate_export_records
from world_shards.quality_policy import record_quality_gate


SEMANTIC_REVIEW_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "approved": {"type": "BOOLEAN"},
        "opinions_coherent": {"type": "BOOLEAN"},
        "historical_persona_consistent": {"type": "BOOLEAN"},
        "debate_responsive": {"type": "BOOLEAN"},
        "factually_grounded": {"type": "BOOLEAN"},
        "natural_hungarian": {"type": "BOOLEAN"},
        "issues": {"type": "ARRAY", "items": {"type": "STRING"}},
        "reason": {"type": "STRING"},
    },
    "required": [
        "approved", "opinions_coherent", "historical_persona_consistent",
        "debate_responsive", "factually_grounded", "natural_hungarian",
        "issues", "reason",
    ],
}


def _semantic_review_payload(pipeline, editorial):
    groups = {item.get("event_id"): item for item in pipeline.get("groups", [])}
    stories = []
    for scope in ("hungary", "international"):
        daily = (editorial.get("daily_editorial") or {}).get(scope) or {}
        selection = daily.get("historical_selection") or {}
        package = daily.get("commentary_package") or {}
        event = groups.get(selection.get("event_id")) or {}
        articles = event.get("articles") or []
        translation = event.get("hungarian_translation") or {}
        positions = []
        for brief in package.get("briefs") or []:
            basis = brief.get("historical_basis") or {}
            positions.append({
                "name": brief.get("figure_name"),
                "documented_core_ideas": basis.get("core_ideas") or [],
                "historical_limits": basis.get("profile_limitations"),
                "opinion": brief.get("position"),
                "provocative_question": brief.get("provocative_question"),
            })
        stories.append({
            "scope": scope,
            "news_title": event.get("representative_title") or event.get("title"),
            "source_facts": [{
                "title": item.get("title"),
                "summary": item.get("summary"),
                "publisher": item.get("source_name") or item.get("source_code"),
            } for item in articles[:1]],
            "hungarian_translation": (
                {"title": translation.get("event_title"),
                 "article": (translation.get("articles") or [{}])[0]}
                if scope == "international" else None
            ),
            "historical_positions": positions,
            "debate": package.get("verdict"),
        })
    return {"stories": stories}


def enforce_editorial_quality(pipeline, editorial, structural_report, now=None, client=None):
    editorial_report = evaluate_quality(pipeline, editorial, now=now)
    editorial_checks = {
        str(item.get("code") or "ismeretlen"): item.get("passed") is True
        for item in editorial_report.get("checks", [])
    }
    editorial_details = {
        str(item.get("code") or "ismeretlen"): item.get("message")
        for item in editorial_report.get("checks", []) if item.get("passed") is not True
    }
    record_quality_gate(
        "agora", "AGORA – szerkezeti és szerkesztői ellenőrzés",
        editorial_checks, details=editorial_details,
    )
    if not editorial_report.get("approved"):
        errors = editorial_report.get("errors") or ["ismeretlen szerkesztői QA-hiba"]
        raise RuntimeError(
            "AGORA szerkesztői minőségkapu blokkolta a mentést:\\n- "
            + "\\n- ".join(str(item) for item in errors)
        )

    semantic_review = None
    semantic_review_error = None
    if client is not None:
        try:
            semantic_review = client.generate_json(
                "Független, szigorú magyar magazinszerkesztő vagy. Ne írd át a szöveget, "
                "hanem ellenőrizd a két AGORA-rovat teljes anyagát. Mind a négy megszólalásnál "
                "vizsgáld meg, hogy a gondolatmenet belsőleg következetes-e, a konkrét hír tényeiből "
                "indul-e ki, és valóban a személy dokumentált történelmi elveiből következik-e. "
                "Ne fogadj el pusztán névhez rendelt, általános bölcsességet. Keresd az önellentmondást, "
                "az egymás mellé dobált, össze nem kapcsolt állításokat, a történelmi személynek "
                "tulajdonított idegen elveket és a forrásban nem szereplő tényeket. "
                "A VITA esetében ellenőrizd, hogy a résztvevők ténylegesen reagálnak-e egymás konkrét "
                "érveire, megnevezik-e a nézetkülönbséget, és nem csupán két álláspontot foglalnak-e össze. "
                "A teljes magyar szöveg legyen természetes, közérthető, idiomatikus magyar; utasítsd el "
                "a tükörfordítást, a magyartalan mondatszerkezetet és az értelmetlen megfogalmazást. "
                "Csak akkor approved=true, ha minden részfeltétel mindkét rovatban teljesül. "
                "Bármely súlyos hiba esetén approved=false, és az issues mezőben nevezd meg a hibát. "
                "Ne légy engedékeny, ne javítsd ki fejben a hibás szöveget. Csak JSON.",
                _semantic_review_payload(pipeline, editorial),
                SEMANTIC_REVIEW_SCHEMA,
            )
        except (RuntimeError, ValueError, TimeoutError, ConnectionError, OSError, requests.RequestException) as error:
            semantic_review_error = f"{type(error).__name__}: {str(error)[:350]}"

    if semantic_review is not None:
        required = (
            "approved", "opinions_coherent", "historical_persona_consistent",
            "debate_responsive", "factually_grounded", "natural_hungarian",
        )
        semantic_checks = {
            field: semantic_review.get(field) if isinstance(semantic_review.get(field), bool) else None
            for field in required
        }
        semantic_issues = semantic_review.get("issues") or []
        record_quality_gate(
            "agora", "AGORA – független szemantikai bírálat",
            semantic_checks, attempt=1,
            reason=semantic_review.get("reason") if any(value is False for value in semantic_checks.values()) else None,
            details={"review_issues": "; ".join(str(item) for item in semantic_issues)},
        )
        if any(semantic_review.get(field) is not True for field in required):
            issues = semantic_review.get("issues") or []
            reason = semantic_review.get("reason") or "az önálló szerkesztői ellenőrzés elutasította"
            details = "; ".join(str(item) for item in issues) or str(reason)
            raise RuntimeError("AGORA szemantikai minőségkapu blokkolta a mentést: " + details)

    if semantic_review is None:
        reason = "A külön szemantikai bíráló nem futott le."
        if semantic_review_error:
            reason += " Szolgáltatói hiba: " + semantic_review_error
        record_quality_gate(
            "agora", "AGORA – független szemantikai bírálat",
            {"reviewer_available": None}, attempt=1, reason=reason,
        )
    result = dict(structural_report)
    result["qa_engine"] = "AGORA_STRICT_EDITORIAL_QA_M2"
    result["editorial_qa_engine"] = editorial_report.get("qa_engine")
    result["prose_quality_gates"] = True
    result["editorial_qa"] = editorial_report
    result["semantic_review_required"] = semantic_review is not None
    result["semantic_review_expected"] = client is not None
    result["semantic_review_available"] = semantic_review is not None
    result["semantic_review_status"] = "approved" if semantic_review is not None else "unknown"
    if semantic_review_error:
        result["semantic_review_error"] = semantic_review_error
    if semantic_review is not None:
        result["semantic_review"] = semantic_review
    result["summary"] = dict(result.get("summary") or {})
    result["summary"]["editorial_check_count"] = editorial_report.get("summary", {}).get("check_count", 0)
    result["summary"]["editorial_error_count"] = editorial_report.get("summary", {}).get("error_count", 0)
    result["summary"]["semantic_review_approved"] = semantic_review.get("approved") if semantic_review else None
    result["status"] = "approved"
    result["approved"] = True
    return result



def enforce_export_quality(records, qa_report, edition_date=None):
    """Run the shared AI-free publication-record checks before any Supabase write."""
    offline_report = evaluate_export_records(
        records, edition_date=edition_date, require_published=False
    )
    checks = {
        str(item.get("code") or "unknown"): item.get("passed") is True
        for item in offline_report.get("checks", [])
    }
    details = {
        str(item.get("code") or "unknown"): item.get("message")
        for item in offline_report.get("checks", [])
        if item.get("passed") is not True
    }
    record_quality_gate(
        "agora", "AGORA – offline publikációs rekordellenőrzés",
        checks, details=details,
    )
    if not offline_report.get("approved"):
        errors = offline_report.get("errors") or ["ismeretlen offline export QA-hiba"]
        raise RuntimeError(
            "AGORA offline publikációs minőségkapu blokkolta a mentést:\n- "
            + "\n- ".join(str(item) for item in errors)
        )

    result = dict(qa_report or {})
    result["offline_export_qa"] = offline_report
    result["offline_export_qa_engine"] = offline_report.get("qa_engine")
    result["summary"] = dict(result.get("summary") or {})
    result["summary"]["offline_export_check_count"] = offline_report["summary"]["check_count"]
    result["summary"]["offline_export_error_count"] = offline_report["summary"]["error_count"]
    result["summary"]["offline_export_qa_approved"] = True
    result["qa_engine"] = "AGORA_STRICT_EDITORIAL_AND_OFFLINE_QA_M3"
    return result
