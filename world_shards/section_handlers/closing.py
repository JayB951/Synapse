"""Closing section's joke and comic completeness gate."""
from world_shards.quality_policy import QualityGateError

QUALITY_FIELDS = ("original_content_complete", "translation_structure_valid")

def validate(source, generated, *, is_xkcd, validate_xkcd, is_jokeapi, validate_jokeapi):
    if is_xkcd(source):
        validate_xkcd(source, generated)
        return True
    if is_jokeapi(source):
        validate_jokeapi(source, generated)
        return True
    if len(str(generated.get("body") or "").strip()) < 20:
        raise QualityGateError("Closing minőségi kapu: hiányzó vagy túl rövid vicc/képregény-tartalom.")
    return True
