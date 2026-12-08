"""Export the two-voice AGORA edition as separate Hungarian and international records."""
import argparse
import json
import sys
from pathlib import Path

import requests

ADAPTER_VERSION = "AGORA_WORLD_SHARDS_ADAPTER_M7.2"
REQUIRED_SCOPES = ("hungary", "international")

EDITORIAL_BOILERPLATE_PATTERNS = (
    r"^a hír szerint\b",
    r"folyamatosan frissülő cikkben",
    r"számol be az elhangzottakról",
    r"gondolkodásának egyik dokumentált kiindulópontja",
    r"az alábbi utasítás",
    r"írj magyarul",
)


def _clean_agora_prose(value):
    """Strip source-feed boilerplate and model-instruction leakage from prose."""
    import re
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if any(re.search(pattern, sentence, flags=re.IGNORECASE)
               for pattern in EDITORIAL_BOILERPLATE_PATTERNS):
            continue
        kept.append(sentence)
    return " ".join(kept).strip()


def _clean_agora_title(value):
    """Remove live-blog/editorial suffixes from headlines only, never from prose."""
    import re
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return re.sub(
        r"\s*[-–|]\s*(?:élőben(?:\s+az?\s+\w+)?|percről percre|folyamatosan frissülő).*?$",
        "", text, flags=re.IGNORECASE,
    ).strip()



def _publication_lifespan(value):
    """Show only reliable birth/death year ranges; omit vague century-only dates."""
    import re

    text = str(value or "").strip()
    match = re.fullmatch(
        r"(?:(Kr\.\s*e\.)\s*)?(\d{1,4})\s*[–-]\s*(?:(Kr\.\s*u\.)\s*)?(\d{1,4})",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        born = re.fullmatch(r"(\d{4})\s*[–-]\s*(?:élő|él|present)?", text, flags=re.IGNORECASE)
        return f"{born.group(1)}–" if born else ""
    era_start, born, era_end, died = match.groups()
    if era_start and era_end:
        return f"{era_start} {born}–{era_end} {died}"
    if era_start:
        return f"{era_start} {born}–{died}"
    if era_end:
        return f"{born}–{era_end} {died}"
    return f"{born}–{died}"


def _portrait_url(name, nationality=None):
    """Resolve a historical portrait with Wikipedia and Commons fallbacks."""
    import re
    import unicodedata
    from urllib.parse import quote

    def normalized(value):
        value = unicodedata.normalize("NFKD", str(value or ""))
        value = "".join(ch for ch in value if not unicodedata.combining(ch))
        return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

    # Verified Commons files for the current edition; used if Wikipedia's
    # pageimages endpoint is unavailable or has no thumbnail for the title.
    verified_files = {
        "montesquieu": "Charles_Montesquieu.jpg",
        "clara barton": "Portrait_of_Clara_Barton.jpg",
        "winston churchill": "Portrait_of_Winston_Churchill.jpg",
        "niccolo machiavelli": "Niccolo_Machiavelli.jpg",
    }
    fallback_file = verified_files.get(normalized(name))

    languages = ["hu", "en"] if nationality == "magyar" else ["en", "hu"]
    for language in languages:
        try:
            response = requests.get(
                f"https://{language}.wikipedia.org/w/api.php",
                params={"action": "query", "titles": name, "prop": "pageimages",
                        "format": "json", "pithumbsize": 320},
                timeout=8,
                headers={"User-Agent": "WorldShards/1.1 (AGORA editorial portraits)"},
            )
            response.raise_for_status()
            pages = response.json().get("query", {}).get("pages", {})
            for page in pages.values():
                url = (page.get("thumbnail") or {}).get("source")
                if url and url.startswith("https://"):
                    return url
        except Exception:
            continue

    # Commons' Special:FilePath endpoint resolves the canonical file and
    # redirects to its current CDN URL, avoiding fragile hand-built thumb URLs.
    if fallback_file:
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(fallback_file)}?width=320"

    # General fallback for other historical figures: search Commons for a
    # portrait file and use its generated thumbnail URL.
    try:
        response = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query", "generator": "search",
                "gsrsearch": f'filetype:bitmap "{name}" portrait',
                "gsrnamespace": 6, "gsrlimit": 8, "prop": "imageinfo",
                "iiprop": "url", "iiurlwidth": 320, "format": "json",
            },
            timeout=10,
            headers={"User-Agent": "WorldShards/1.1 (AGORA editorial portraits)"},
        )
        response.raise_for_status()
        pages = response.json().get("query", {}).get("pages", {})
        for page in pages.values():
            info = (page.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if url and url.startswith("https://"):
                return url
    except Exception:
        pass
    return None


def build_content_items(pipeline, editorial, qa_report, edition_date):
    if not qa_report.get("approved") or qa_report.get("status") != "approved":
        raise ValueError("AGORA export blocked: a fully approved QA report is required.")
    daily = editorial.get("daily_editorial", {})
    groups = {item.get("event_id"): item for item in pipeline.get("groups", [])}
    records = []
    for scope, section_code, label in (
        ("hungary", "agora_hungary", "MAGYAR AGORA"),
        ("international", "agora_world", "WORLD AGORA"),
    ):
        data = daily.get(scope) or {}
        selection = data.get("historical_selection") or {}
        package = data.get("commentary_package") or {}
        event_id = selection.get("event_id")
        event = groups.get(event_id)
        if not event:
            raise ValueError(f"Missing event payload for {scope}: {event_id}")
        briefs = package.get("briefs") or []
        if package.get("figure_count") != 2 or len(briefs) != 2:
            raise ValueError(f"{label}: exactly two historical positions are required.")
        if len({item.get("figure_id") for item in briefs}) != 2:
            raise ValueError(f"{label}: duplicate historical figure.")
        articles = event.get("articles") or []
        verified_sources = []
        seen_verified_publishers = set()
        seen_verified_urls = set()
        for article in articles:
            url = str(article.get("url") or "").strip()
            publisher = str(article.get("source_code") or article.get("source_name") or "").strip()
            publisher_key = publisher.casefold()
            if not publisher or not url.startswith(("https://", "http://")):
                continue
            if publisher_key in seen_verified_publishers or url in seen_verified_urls:
                continue
            seen_verified_publishers.add(publisher_key)
            seen_verified_urls.add(url)
            verified_sources.append({
                "publisher": article.get("source_name") or article.get("source_code"),
                "source_code": article.get("source_code") or article.get("source_name"),
                "title": article.get("title") or "",
                "url": url,
                "published_at": article.get("published_at"),
            })
        if len(verified_sources) < 2:
            raise ValueError(f"{label}: at least two independently published, verifiable source URLs are required.")
        display_article_indices = [
            index for index, article in enumerate(articles)
            if str(article.get("url") or "").startswith(("https://", "http://"))
            and (article.get("source_code") or article.get("source_name"))
        ][:1]
        display_articles = [articles[index] for index in display_article_indices]
        translation = event.get("hungarian_translation") if scope == "international" else None
        if scope == "international":
            translated_articles = (translation or {}).get("articles") or []
            if not translation or translation.get("language") != "hu":
                raise ValueError("WORLD AGORA: complete Hungarian translation is mandatory; English fallback is forbidden.")
            for source_index in display_article_indices:
                translated = translated_articles[source_index] if source_index < len(translated_articles) else {}
                original = articles[source_index]
                if not translated.get("title") or (original.get("summary") and not translated.get("summary")):
                    raise ValueError("WORLD AGORA: the displayed source article is missing its Hungarian title or summary.")
        else:
            translated_articles = []
        sources = []
        for output_index, article in enumerate(display_articles):
            index = display_article_indices[output_index]
            url = article.get("url")
            if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                continue
            translated = translated_articles[index] if index < len(translated_articles) else {}
            sources.append({
                "publisher": article.get("source_name") or article.get("source_code") or "Hírforrás",
                "source_code": article.get("source_code") or article.get("source_name"),
                "title": translated.get("title") or article.get("title") or "",
                "url": url,
                "published_at": article.get("published_at"),
            })
        unique_sources = []
        seen_publishers = set()
        for source in sources:
            publisher_key = source.get("source_code") or source.get("publisher") or source.get("url")
            if publisher_key not in seen_publishers:
                seen_publishers.add(publisher_key)
                unique_sources.append(source)
        sources = unique_sources
        if not sources:
            raise ValueError(f"{label}: no verified news source URL.")
        title = _clean_agora_title(
            (translation or {}).get("event_title") or event.get("representative_title")
            or data.get("news_selection", {}).get("selected_title") or "Cím nélküli esemény"
        )
        article_summaries = []
        for output_index, article in enumerate(display_articles):
            index = display_article_indices[output_index]
            translated = translated_articles[index] if index < len(translated_articles) else {}
            article_summaries.append({
                "publisher": article.get("source_name") or article.get("source_code") or "Hírforrás",
                "title": translated.get("title") or article.get("title") or title,
                "summary": _clean_agora_prose(translated.get("summary") or article.get("summary") or ""),
            })
        summary = _clean_agora_prose(
            (article_summaries[0].get("summary") if article_summaries else None)
            or event.get("summary") or title
        ) or title
        body = [f"## {title}", _clean_agora_prose(summary)]
        for article_summary in article_summaries[1:]:
            if article_summary.get("summary"):
                body.extend([f"**{article_summary['publisher']}: {article_summary['title']}**",
                             article_summary["summary"]])

        historical_figures = []
        for brief in briefs:
            name = str(brief.get("figure_name") or "").strip()
            role = str(brief.get("figure_role") or "").strip()
            lifespan = _publication_lifespan(brief.get("figure_lifespan") or brief.get("lifespan"))
            position = _clean_agora_prose(brief.get("position"))
            question = _clean_agora_prose(brief.get("provocative_question"))
            if not name or not position:
                raise ValueError(f"{label}: a historical opinion record must have a name and non-empty text.")
            # Persona selection is deterministic and intentionally has no AI relevance/quality gate.
            # Keep any available explanation as metadata, but never block publication on it.
            relevance = brief.get("relevance_check") or {}
            _portrait = _portrait_url(name, brief.get("figure_nationality"))
            historical_figures.append({
                "scope": scope, "figure_id": brief.get("figure_id"),
                "relevance_check": brief.get("relevance_check") or {},
                "name": name, "role": role, "lifespan": lifespan, "nationality": brief.get("figure_nationality"),
                "image_url": _portrait, "position": position, "provocative_question": question,
                "evidence_notes": brief.get("evidence_notes") or [],
                "historical_source_urls": brief.get("historical_source_urls") or [],
                "news_source_urls": brief.get("news_source_urls") or [],
                "historical_disclosure": brief.get("historical_disclosure"),
            })
            body.extend([
                f"### {name} – vélemény",
                f"**{role}**" if role else "",
                f"**{lifespan}**" if lifespan else "",
                position,
                f"**Kérdés:** {question}",
                "A megszólalás dokumentált történelmi nézetek alapján készült hipotetikus rekonstrukció.",
                "",
            ])
        verdict = _clean_agora_prose(package.get("verdict"))
        if not verdict:
            raise ValueError(f"{label}: missing VITA verdict.")
        body.extend(["### VITA", verdict])

        event_record = {
            "scope": scope, "event_id": event_id, "title": title,
            "score": event.get("score"), "source_count": len(verified_sources),
            "sources": sources, "verified_sources": verified_sources,
            "article_summaries": article_summaries,
            "translation_language": (translation or {}).get("language") if scope == "international" else "hu",
            "source_summary_available": bool(display_articles and display_articles[0].get("summary")),
        }
        records.append({
            "section_code": "research_frontier",
            "title": title,
            "summary": str(summary)[:1000],
            "body": "\n\n".join(part for part in body if part is not None and str(part).strip()),
            "source_name": label,
            "source_url": sources[0]["url"],
            "source_published_at": max((x.get("published_at") for x in sources if x.get("published_at")), default=None),
            "collected_at": pipeline.get("generated_at"),
            "status": "candidate",
            "relevance_score": int(event.get("score") or 0),
            "metadata": {
                "adapter": ADAPTER_VERSION, "edition_date": edition_date,
                "content_type": section_code, "news_items": [event_record],
                "historical_figures": historical_figures, "source_references": sources,
                "verified_sources": verified_sources, "agora_verdict": verdict,
                "qa_status": "approved", "qa_engine": qa_report.get("qa_engine"),
                "qa_summary": qa_report.get("summary"),
                "qa_editorial_engine": qa_report.get("editorial_qa_engine"),
                "publishing_performed": False,
            },
        })
    return records


def build_content_item(pipeline, editorial, qa_report, edition_date):
    records = build_content_items(pipeline, editorial, qa_report, edition_date)
    return {
        "section_code": "research_frontier",
        "title": f"AGORA – {edition_date}",
        "summary": " | ".join(item["summary"] for item in records)[:1000],
        "body": "\n\n".join(item["body"] for item in records),
        "source_name": "WORLD SHARDS AGORA",
        "source_url": records[0]["source_url"],
        "source_published_at": max((item["source_published_at"] for item in records if item["source_published_at"]), default=None),
        "collected_at": pipeline.get("generated_at"), "status": "candidate",
        "relevance_score": round(sum(item["relevance_score"] for item in records) / len(records)),
        "metadata": {
            "adapter": ADAPTER_VERSION, "edition_date": edition_date,
            "content_type": "agora_daily_editorial",
            "news_items": [news for item in records for news in item["metadata"]["news_items"]],
            "historical_figures": [figure for item in records for figure in item["metadata"]["historical_figures"]],
            "source_references": [source for item in records for source in item["metadata"]["source_references"]],
            "qa_status": "approved", "qa_engine": qa_report.get("qa_engine"),
            "publishing_performed": False,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--editorial", required=True)
    parser.add_argument("--qa", required=True)
    parser.add_argument("--edition-date", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    pipeline = json.loads(Path(args.input).read_text(encoding="utf-8"))
    editorial = json.loads(Path(args.editorial).read_text(encoding="utf-8"))
    qa_report = json.loads(Path(args.qa).read_text(encoding="utf-8"))
    records = build_content_items(pipeline, editorial, qa_report, args.edition_date)
    Path(args.output).write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
