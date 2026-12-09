"""WHAT IF source-preservation gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated, allow_editorial_rewrite=False):
    for field in ("title", "summary", "body"):
        value = str(generated.get(field) or "").strip()
        if not value:
            raise QualityGateError("WHAT IF generált tartalma üres: " + field)
        if not allow_editorial_rewrite and value != str(source.get(field) or ""):
            raise QualityGateError("WHAT IF előállított története módosult: " + field)
    metadata = source.get("metadata") or {}
    if not metadata.get("what_if_film_title") or not metadata.get("what_if_film_year"):
        raise QualityGateError("WHAT IF rekordból hiányzik az eredeti film azonosítója.")
    return True
