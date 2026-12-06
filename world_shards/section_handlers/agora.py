"""AGORA handoff boundary.

AGORA is generated and strictly reviewed by its dedicated pipeline. The daily
edition processor must preserve that approved package verbatim and must never
send it through the generic Research Frontier generator or reviewer.
"""
from world_shards.quality_policy import QualityGateError

AGORA_CONTENT_TYPES = frozenset({"agora_hungary", "agora_world"})


def is_agora_source(source):
    return (source.get("metadata") or {}).get("content_type") in AGORA_CONTENT_TYPES


def preserve_approved_content(source):
    metadata = source.get("metadata") or {}
    content_type = metadata.get("content_type")
    if content_type not in AGORA_CONTENT_TYPES:
        raise QualityGateError("AGORA handoff: ismeretlen tartalomtípus.")
    if metadata.get("qa_status") != "approved" or not metadata.get("qa_engine"):
        raise QualityGateError("AGORA handoff: csak igazoltan jóváhagyott QA-csomag vehető át.")
    result = {}
    for field in ("title", "summary", "body"):
        value = str(source.get(field) or "").strip()
        if not value:
            raise QualityGateError("AGORA handoff: hiányzó mező: " + field)
        result[field] = value
    figures = metadata.get("historical_figures") or []
    if len(figures) != 2 or len({item.get("figure_id") for item in figures}) != 2:
        raise QualityGateError("AGORA handoff: pontosan két különböző, ellenőrzött történelmi személy szükséges.")
    return result
