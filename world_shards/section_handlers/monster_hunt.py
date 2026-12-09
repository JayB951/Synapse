"""Daily Monster Hunt game-data and minimum-content integrity gate."""
from world_shards.quality_policy import QualityGateError


def validate(source, generated):
    metadata = source.get("metadata") or {}
    if metadata.get("content_type") != "monster_hunt":
        raise QualityGateError("Napi szörnyvadászat: hibás tartalomtípus.")
    for field in ("title", "summary", "body"):
        if not str(generated.get(field) or "").strip():
            raise QualityGateError("Napi szörnyvadászat tartalmi minimum hiányzik: " + field)
    if not str(source.get("body") or "").strip():
        raise QualityGateError("Napi szörnyvadászat eredeti története üres.")
    return True
