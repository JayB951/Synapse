"""Team UP game-data integrity and same-universe quality gate."""
from world_shards.quality_policy import QualityGateError


QUALITY_FIELDS = (
    "universe_identity_valid",
    "fifteen_unique_characters",
    "five_token_tiers_balanced",
    "same_universe_threat",
    "five_character_ten_token_rules",
    "open_ended_no_solution",
    "source_content_preserved",
)


def validate(source, generated):
    metadata = source.get("metadata") or {}
    payload = metadata.get("team_up") or {}
    try:
        from team_up_collector import validate_payload
        validate_payload(payload)
    except Exception as exc:
        raise QualityGateError("Team UP játékadat-integritás: " + str(exc)) from exc

    if metadata.get("content_type") != "team_up" or metadata.get("preedited_record") is not True:
        raise QualityGateError("Team UP: hibás vagy nem előreszerkesztett forrásrekord.")
    for field in ("title", "summary", "body"):
        if str(generated.get(field) or "") != str(source.get(field) or ""):
            raise QualityGateError("Team UP forrástartalma módosult: " + field)
    if not str(source.get("body") or "").strip():
        raise QualityGateError("Team UP küldetésleírása üres.")
    return True
