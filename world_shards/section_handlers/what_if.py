"""WHAT IF source-preservation gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated):
    for field in ("title", "summary", "body"):
        if str(generated.get(field) or "") != str(source.get(field) or ""):
            raise QualityGateError("WHAT IF előállított története módosult: " + field)
    metadata = source.get("metadata") or {}
    if not metadata.get("what_if_film_title") or not metadata.get("what_if_film_year"):
        raise QualityGateError("WHAT IF rekordból hiányzik az eredeti film azonosítója.")
    return True
