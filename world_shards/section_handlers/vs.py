"""VS. matchup integrity gate; content may be repaired without changing the matchup."""
from world_shards.quality_policy import QualityGateError


def validate(source, generated):
    metadata = source.get("metadata") or {}
    required = ("fighter_a", "fighter_b", "arena")
    if any(not metadata.get(key) for key in required):
        raise QualityGateError("VS. rekordból hiányzik a párosítás vagy a helyszín.")
    for field in ("title", "summary", "body"):
        if not str(generated.get(field) or "").strip():
            raise QualityGateError("VS. tartalmi minimum hiányzik: " + field)
    combined = " ".join(str(generated.get(field) or "") for field in ("title", "summary", "body")).casefold()
    if str(metadata["fighter_a"]).casefold() not in combined or str(metadata["fighter_b"]).casefold() not in combined:
        raise QualityGateError("VS. javított tartalmából hiányzik az egyik résztvevő.")
    return True
