"""Strict answer-key and independent-review gate for CISA Daily Challenge."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated):
    metadata = source.get("metadata") or {}
    if metadata.get("preedited_record") is not True:
        raise QualityGateError("CISA challenge nem előzetesen ellenőrzött rekord.")
    review = metadata.get("cisa_independent_review") or {}
    answer = str(metadata.get("cisa_answer") or "").strip().upper()
    options = metadata.get("cisa_options") or {}
    body = str(generated.get("body") or "")
    if review.get("approved") is not True or str(review.get("best_answer") or "").strip().upper() != answer:
        raise QualityGateError("A független CISA válaszkulcs-ellenőrzés hiányzik vagy eltér.")
    if answer not in {"A", "B", "C", "D"} or set(options) != {"A", "B", "C", "D"}:
        raise QualityGateError("A CISA kérdés négy válaszlehetősége vagy válaszkulcsa hibás.")
    if len({str(value).strip().casefold() for value in options.values()}) != 4:
        raise QualityGateError("A CISA válaszlehetőségek nem egyediek.")
    if not metadata.get("cisa_domain") or not metadata.get("cisa_topic"):
        raise QualityGateError("A CISA domain vagy témakör nincs megadva.")
    if str(options[answer]) not in body or "HELYES VÁLASZ" not in body:
        raise QualityGateError("A CISA helyes válasz nem egyezik a megjelenített magyarázattal.")
    for field in ("title", "summary", "body"):
        if str(source.get(field) or "") != str(generated.get(field) or ""):
            raise QualityGateError("A CISA ellenőrzött kérdésszövege módosult: " + field)
    return True
