"""WHAT IF source identity and first-pass presentation gate."""
import re
from world_shards.quality_policy import QualityGateError, SectionFormatError

def validate(source, generated, allow_editorial_rewrite=False):
    metadata = source.get("metadata") or {}
    if not metadata.get("what_if_film_title") or not metadata.get("what_if_film_year"):
        raise QualityGateError("WHAT IF rekordból hiányzik az eredeti film azonosítója.")
    for field in ("title", "summary", "body"):
        value = str(generated.get(field) or "").strip()
        if not value:
            raise QualityGateError("WHAT IF generált tartalma üres: " + field)
        if not allow_editorial_rewrite and value != str(source.get(field) or "").strip():
            raise QualityGateError("WHAT IF előállított története módosult: " + field)
    if not allow_editorial_rewrite:
        body = str(generated.get("body") or "")
        story = body.split("MI LETT VOLNA", 1)[-1]
        words = re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű'-]+\b", story, flags=re.UNICODE)
        if len(words) < 300 or len(words) > 420:
            raise SectionFormatError(
                f"WHAT IF első generálásának története {len(words)} szó; az első kör célja 300–360, felső határa 420."
            )
    return True
