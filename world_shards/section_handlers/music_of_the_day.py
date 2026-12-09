"""Music of the Day catalogue and editorial quality gate."""
from world_shards.quality_policy import QualityGateError, SectionFormatError

QUALITY_FIELDS = ("track_and_artist_identified", "catalogue_link_valid",
                  "music_record_facts_preserved", "substantive_editorial_text")

def validate(source, generated, allow_format_deviation=False):
    metadata = source.get("metadata") or {}
    track = str(metadata.get("track_name") or "").strip()
    artist = str(metadata.get("artist_name") or "").strip()
    url = str(source.get("source_url") or "").strip()
    if not track or not artist or not url.startswith(("https://music.apple.com/", "https://itunes.apple.com/")):
        raise QualityGateError("A nap zenéje minőségi kapu: hiányos vagy nem ellenőrzött katalógusrekord.")
    text = " ".join((str(generated.get("title") or "") + " " + str(generated.get("summary") or "") + " " + str(generated.get("body") or "")).casefold().split())
    if artist.casefold() not in text or track.casefold() not in text:
        raise QualityGateError("A nap zenéje minőségi kapu: az előadó vagy a zeneszám nem azonosítható a megjelenített tartalomban.")
    body_length = len(str(generated.get("body") or "").strip())
    if allow_format_deviation:
        if body_length < 60:
            raise QualityGateError("A nap zenéje második generálása: az ajánló tartalmilag túl rövid.")
    elif body_length < 120:
        raise SectionFormatError("A nap zenéje formai kapu: az ajánló nem éri el a 120 karakteres célt.")
    return True
