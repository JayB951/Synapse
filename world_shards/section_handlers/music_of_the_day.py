"""Music of the Day catalogue and editorial quality gate."""
from world_shards.quality_policy import QualityGateError

QUALITY_FIELDS = ("track_and_artist_identified", "catalogue_link_valid",
                  "music_record_facts_preserved", "substantive_editorial_text")

def validate(source, generated):
    metadata = source.get("metadata") or {}
    track = str(metadata.get("track_name") or "").strip()
    artist = str(metadata.get("artist_name") or "").strip()
    url = str(source.get("source_url") or "").strip()
    if not track or not artist or not url.startswith(("https://music.apple.com/", "https://itunes.apple.com/")):
        raise QualityGateError("A nap zenéje minőségi kapu: hiányos vagy nem ellenőrzött katalógusrekord.")
    text = " ".join((str(generated.get("title") or "") + " " + str(generated.get("summary") or "") + " " + str(generated.get("body") or "")).casefold().split())
    if artist.casefold() not in text or track.casefold() not in text:
        raise QualityGateError("A nap zenéje minőségi kapu: az előadó vagy a zeneszám nem azonosítható a megjelenített tartalomban.")
    if len(str(generated.get("body") or "").strip()) < 120:
        raise QualityGateError("A nap zenéje minőségi kapu: túl rövid ajánló.")
    return True
