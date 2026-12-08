"""Strict AGORA editorial quality gate, separate from section generation.

The structural gate remains responsible for source and record integrity. This
module adds the editorial QA report and blocks persistence when prose, evidence,
freshness, translation, or debate structure is incomplete.
"""
from agora_editorial_qa import evaluate_quality


def enforce_editorial_quality(pipeline, editorial, structural_report, now=None):
    editorial_report = evaluate_quality(pipeline, editorial, now=now)
    if not editorial_report.get("approved"):
        errors = editorial_report.get("errors") or ["ismeretlen szerkesztői QA-hiba"]
        raise RuntimeError(
            "AGORA szerkesztői minőségkapu blokkolta a mentést:\n- "
            + "\n- ".join(str(item) for item in errors)
        )
    result = dict(structural_report)
    result["qa_engine"] = "AGORA_STRICT_EDITORIAL_QA_M2"
    result["editorial_qa_engine"] = editorial_report.get("qa_engine")
    result["prose_quality_gates"] = True
    result["editorial_qa"] = editorial_report
    result["summary"] = dict(result.get("summary") or {})
    result["summary"]["editorial_check_count"] = editorial_report.get("summary", {}).get("check_count", 0)
    result["summary"]["editorial_error_count"] = editorial_report.get("summary", {}).get("error_count", 0)
    result["status"] = "approved"
    result["approved"] = True
    return result
