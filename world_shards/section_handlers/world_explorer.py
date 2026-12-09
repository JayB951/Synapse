"""World Explorer quality and source-preservation gate."""
from world_shards.quality_policy import QualityGateError, SectionFormatError

QUALITY_FIELDS = ("specific_place_identified", "source_grounded", "substantive_description",
                  "preedited_record_preserved")

def validate(source, generated, allow_format_deviation=False):
    metadata = source.get("metadata") or {}
    kind = metadata.get("world_explorer_type")
    if kind in {"life", "exoplanet"}:
        if len(str(source.get("body") or "").strip()) < 900 or len(str(source.get("summary") or "").strip()) < 25:
            raise QualityGateError("World Explorer élőlény/exobolygó leírása nem éri el a minimum terjedelmet.")
        for field in ("title", "summary", "body"):
            if str(generated.get(field) or "") != str(source.get(field) or ""):
                raise QualityGateError("World Explorer előreszerkesztett rekordja módosult: " + field)
        return True
    title = str(generated.get("title") or "").strip()
    summary = str(generated.get("summary") or "").strip()
    body = str(generated.get("body") or "").strip()
    source_title = str(source.get("title") or "").casefold()
    # The source title is the canonical place/entity identifier. Requiring at least
    # one meaningful token avoids accepting a generic travelogue as a place article.
    tokens = [x for x in source_title.replace(",", " ").split() if len(x) >= 4]
    article = (title + " " + body).casefold()
    anchored = not tokens or any(token in article for token in tokens)
    if not title or not anchored:
        raise QualityGateError(
            "World Explorer minőségi kapu: a konkrét helyszín/entitás nem azonosítható."
        )
    if allow_format_deviation:
        if len(summary) < 15 or len(body) < 420:
            raise QualityGateError("World Explorer második generálása: a helyszínleírás tartalmilag túl rövid.")
        return True
    if len(summary) < 25 or len(body) < 900:
        raise SectionFormatError(
            "World Explorer formai kapu: az első generálás összefoglalója vagy "
            "900 karakteres leírása nem érte el a célértéket."
        )
    return True
