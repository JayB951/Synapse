"""VS. pre-edited scenario preservation gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated):
    metadata = source.get("metadata") or {}
    required = ("fighter_a", "fighter_b", "arena")
    if any(not metadata.get(key) for key in required):
        raise QualityGateError("VS. rekordból hiányzik a párosítás vagy a helyszín.")
    for field in ("title", "summary", "body"):
        if str(generated.get(field) or "") != str(source.get(field) or ""):
            raise QualityGateError("VS. előállított tartalma módosult: " + field)
    return True
