"""Captain on the Bridge scenario preservation gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated):
    metadata = source.get("metadata") or {}
    if not metadata.get("scenario_key") or not metadata.get("vessel_or_station"):
        raise QualityGateError("Kapitány a hídon rekordból hiányzik a forgatókönyv vagy a hajó/állomás.")
    for field in ("title", "summary", "body"):
        if str(generated.get(field) or "") != str(source.get(field) or ""):
            raise QualityGateError("Kapitány a hídon előállított tartalma módosult: " + field)
    return True
