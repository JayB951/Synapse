"""WHAT IF metadata and minimum-content integrity gate."""
from world_shards.quality_policy import QualityGateError


def validate(source, generated):
    metadata = source.get("metadata") or {}
    if not metadata.get("what_if_film_title") or not metadata.get("what_if_film_year"):
        raise QualityGateError("WHAT IF rekordból hiányzik az eredeti film azonosítója.")
    for field in ("title", "summary", "body"):
        if not str(generated.get(field) or "").strip():
            raise QualityGateError("WHAT IF tartalmi minimum hiányzik: " + field)
    return True
