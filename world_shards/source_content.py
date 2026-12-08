"""Canonical access and normalization for collected World Shards source records.

This module deliberately does not know about AI providers, prompts, edition state,
or editorial quality gates. It reads a candidate record and turns its stored
fields into a bounded, normalized source text payload.
"""

import html
import re


def clean_source_text(value):
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def clean_multiline_source_text(value):
    """Normalize transcript whitespace without flattening speaker turns."""
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def clean_display_text(value):
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p\s*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def get_source_content(supabase, content_item_id):
    response = (
        supabase
        .table("shard_content_items")
        .select(
            "id,section_code,title,summary,body,"
            "source_name,source_url,source_language,image_url,metadata"
        )
        .eq("id", content_item_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise RuntimeError(f"A forrástartalom nem található: {content_item_id}")
    return response.data[0]


def build_source_text(source, max_length=12000):
    parts = []
    fields = [
        ("Eredeti cím", source.get("title")),
        ("Eredeti összefoglaló", source.get("summary")),
        ("Eredeti tartalom", source.get("body")),
        ("Forrás neve", source.get("source_name")),
        ("Forrás nyelve", source.get("source_language")),
    ]
    for label, value in fields:
        cleaned = clean_source_text(value)
        if cleaned:
            parts.append(f"{label}: {cleaned}")

    metadata = source.get("metadata") or {}
    metadata_fields = [
        "artist", "artist_name", "date_display", "place_of_origin",
        "style_title", "classification_title", "dimensions", "album_name",
        "release_date", "genre", "related_content_title", "date", "medium",
        "description", "alt", "transcript", "category", "type", "setup",
        "delivery",
    ]
    for key in metadata_fields:
        value = metadata.get(key)
        if value:
            cleaned = clean_source_text(value)
            if cleaned:
                parts.append(f"{key}: {cleaned}")

    if source.get("section_code") == "world_explorer":
        coordinates = metadata.get("coordinates")
        if isinstance(coordinates, dict):
            latitude = coordinates.get("latitude")
            longitude = coordinates.get("longitude")
            if latitude is not None and longitude is not None:
                parts.append(
                    f"Koordináták (forrásmetaadat): szélesség {latitude}, hosszúság {longitude}"
                )

    if source.get("section_code") == "research_frontier":
        publication_fields = [
            ("DOI", metadata.get("doi")),
            ("Megjelenés éve", metadata.get("publication_year")),
            ("Publikáció típusa", metadata.get("publication_type")),
            ("Folyóirat", metadata.get("journal")),
            ("Kiadó", metadata.get("publisher")),
        ]
        for label, value in publication_fields:
            cleaned = clean_source_text(value)
            if cleaned:
                parts.append(f"{label}: {cleaned}")

        synapse_metadata = metadata.get("synapse_metadata") or {}
        if isinstance(synapse_metadata, dict):
            author_records = synapse_metadata.get("author_source_ids") or []
            author_names = []
            if isinstance(author_records, list):
                ordered_authors = sorted(
                    (
                        author for author in author_records
                        if isinstance(author, dict) and author.get("name")
                    ),
                    key=lambda author: int(author.get("position") or 999999),
                )
                author_names = [
                    clean_source_text(author.get("name"))
                    for author in ordered_authors
                ]
            if author_names:
                parts.append("Szerzők: " + "; ".join(author_names))

            for key, label in (
                ("topics", "Tudományterületi témák"),
                ("subjects", "Tárgyszavak"),
                ("topic_terms", "Témaköri kifejezések"),
            ):
                values = synapse_metadata.get(key) or []
                if isinstance(values, list):
                    names = []
                    for value in values:
                        if isinstance(value, dict):
                            value = value.get("display_name") or value.get("name") or value.get("term")
                        cleaned = clean_source_text(value)
                        if cleaned and cleaned not in names:
                            names.append(cleaned)
                    if names:
                        parts.append(f"{label}: " + "; ".join(names[:20]))

    source_text = "\n\n".join(parts)
    if len(source_text) > max_length:
        source_text = source_text[:max_length]
    if not source_text.strip():
        raise RuntimeError("A forrástartalom üres, nincs feldolgozható szöveg.")
    return source_text
