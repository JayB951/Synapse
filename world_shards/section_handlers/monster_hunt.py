"""Daily Monster Hunt offline game-data integrity gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated):
    metadata = source.get("metadata") or {}
    if metadata.get("content_type") != "monster_hunt":
        raise QualityGateError("Napi szörnyvadászat: hibás tartalomtípus.")
    for field in ("title", "summary", "body"):
        if str(generated.get(field) or "") != str(source.get(field) or ""):
            raise QualityGateError("Napi szörnyvadászat játékadata módosult: " + field)
    if not str(source.get("body") or "").strip():
        raise QualityGateError("Napi szörnyvadászat története üres.")
    return True
