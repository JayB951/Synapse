"""Daily Monster Hunt offline game-data integrity gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated, allow_editorial_rewrite=False):
    metadata = source.get("metadata") or {}
    if metadata.get("content_type") != "monster_hunt":
        raise QualityGateError("Napi szörnyvadászat: hibás tartalomtípus.")
    for field in ("title", "summary", "body"):
        value = str(generated.get(field) or "").strip()
        if not value:
            raise QualityGateError("Napi szörnyvadászat generált tartalma üres: " + field)
        if not allow_editorial_rewrite and value != str(source.get(field) or ""):
            raise QualityGateError("Napi szörnyvadászat játékadata módosult: " + field)
    return True
