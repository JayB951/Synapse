"""Daily Monster Hunt identity, story and first-pass length gate."""
import re
from world_shards.quality_policy import QualityGateError, SectionFormatError

def validate(source, generated, allow_editorial_rewrite=False):
    metadata = source.get("metadata") or {}
    if metadata.get("content_type") != "monster_hunt":
        raise QualityGateError("Napi szörnyvadászat: hibás tartalomtípus.")
    for field in ("title", "summary", "body"):
        value = str(generated.get(field) or "").strip()
        if not value:
            raise QualityGateError("Napi szörnyvadászat generált tartalma üres: " + field)
        if not allow_editorial_rewrite and value != str(source.get(field) or "").strip():
            raise QualityGateError("Napi szörnyvadászat játékadata módosult: " + field)
    if not allow_editorial_rewrite:
        words = re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű'-]+\b", str(generated.get("body") or ""), flags=re.UNICODE)
        if len(words) < 90 or len(words) > 130:
            raise SectionFormatError(f"Napi szörnyvadászat első generálása {len(words)} szó; az első kör elvárt tartománya 90–130.")
    return True
