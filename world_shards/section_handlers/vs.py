"""VS. pre-edited scenario preservation gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated, allow_editorial_rewrite=False):
    metadata = source.get("metadata") or {}
    required = ("fighter_a", "fighter_b", "arena")
    if any(not metadata.get(key) for key in required):
        raise QualityGateError("VS. rekordból hiányzik a párosítás vagy a helyszín.")
    for field in ("title", "summary", "body"):
        value = str(generated.get(field) or "").strip()
        if not value:
            raise QualityGateError("VS. generált tartalma üres: " + field)
        if not allow_editorial_rewrite and value != str(source.get(field) or ""):
            raise QualityGateError("VS. előállított tartalma módosult: " + field)
    return True
