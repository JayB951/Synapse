"""VS. matchup identity and first-pass scene structure gate."""
import re
from world_shards.quality_policy import QualityGateError, SectionFormatError

def validate(source, generated, allow_editorial_rewrite=False):
    metadata = source.get("metadata") or {}
    required = ("fighter_a", "fighter_b", "arena")
    if any(not metadata.get(key) for key in required):
        raise QualityGateError("VS. rekordból hiányzik a párosítás vagy a helyszín.")
    for field in ("title", "summary", "body"):
        value = str(generated.get(field) or "").strip()
        if not value:
            raise QualityGateError("VS. generált tartalma üres: " + field)
        if not allow_editorial_rewrite and value != str(source.get(field) or "").strip():
            raise QualityGateError("VS. előállított tartalma módosult: " + field)
    body = str(generated.get("body") or "")
    winner_claim = re.search(r"\b(a győztes|a nyertes|egyértelműen nyer|legyőzi|legyőzte|győzelme)\b", body.casefold())
    if winner_claim:
        raise QualityGateError("VS. kimenet győztest nevez meg.")
    if not allow_editorial_rewrite and "NYITOTT KÉRDÉS" not in body:
        raise QualityGateError("VS. első generálásából hiányzik a NYITOTT KÉRDÉS lezárás.")
    if allow_editorial_rewrite and "?" not in body:
        raise QualityGateError("VS. második generálása nem hagyja nyitva a kimenetelt.")
    if not allow_editorial_rewrite:
        encounter = body.split("AZ ÖSSZECSAPÁS", 1)[-1].split("NYITOTT KÉRDÉS", 1)[0]
        beats = [part for part in encounter.split("\n\n") if part.strip()]
        if len(beats) < 4 or len(beats) > 6:
            raise SectionFormatError(
                f"VS. első generálásában {len(beats)} jelenetütem található; az elvárás 4–6."
            )
        opening = body.split("FELTÉTELEK", 1)[0]
        closing = body.split("NYITOTT KÉRDÉS", 1)[-1]
        narrative = opening + " " + encounter + " " + closing
        word_count = len(re.findall(r"\b[\wÁÉÍÓÖŐÚÜŰáéíóöőúüű'-]+\b", narrative, flags=re.UNICODE))
        if word_count > 220:
            raise SectionFormatError(
                f"VS. első generálásának prózája {word_count} szó; a cél legfeljebb 220."
            )
    return True
