"""Language of the Day preservation and editorial integrity gate."""
from world_shards.quality_policy import QualityGateError

def validate(source, generated):
    metadata = source.get("metadata") or {}
    if metadata.get("preedited_record") is not True:
        raise QualityGateError("Language of the Day csak előzetesen ellenőrzött rekordot fogadhat.")
    for field in ("title", "summary", "body"):
        if str(source.get(field) or "") != str(generated.get(field) or ""):
            raise QualityGateError("Language of the Day előreszerkesztett tartalma módosult: " + field)
    if not metadata.get("language_of_day") or not source.get("image_url"):
        raise QualityGateError("Hiányzik a nyelvazonosító vagy a hiteles írásrendszer-kép.")
    return True
