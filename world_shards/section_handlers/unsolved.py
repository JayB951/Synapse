"""Unsolved section deterministic quality gate."""
import re
from world_shards.quality_policy import QualityGateError, SectionFormatError

def validate(source, generated, logger, allow_format_deviation=False):
    body = str(generated.get("body") or "").strip()
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    words = len(body.split())
    from shards_collector_m14 import unsolved_candidate_rejection_reason

    source_extract = "\\n".join(
        str(source.get(field) or "")
        for field in ("summary", "body")
        if str(source.get(field) or "").strip()
    )
    rejection = unsolved_candidate_rejection_reason({
        "title": str(source.get("title") or ""),
        "extract": source_extract,
    })
    article_text = (str(generated.get("title") or "") + " " + body).casefold()
    source_title = str(source.get("title") or "").casefold()
    case_tokens = [
        token for token in re.findall(r"[a-z0-9]+", source_title)
        if len(token) >= 4 and token not in {"the", "case", "mystery"}
    ]
    case_identified = not case_tokens or any(token in article_text for token in case_tokens)
    has_open_question = "?" in body
    if rejection or not case_identified or not has_open_question:
        raise QualityGateError(
            "Unsolved tartalmi minimum nem teljesült: "
            f"forrásbizonyíték-elutasítás={rejection or 'nincs'}, "
            f"konkrét eset azonosítva={case_identified}, "
            f"nyitott kérdés={has_open_question}. "
            "Ezek a második generálásban sem engedhetők el."
        )
    if not allow_format_deviation and (
        not 1 <= len(paragraphs) <= 4 or not 80 <= words <= 200
    ):
        raise SectionFormatError(
            "Unsolved formai eltérés: "
            f"{len(paragraphs)} bekezdés, {words} szó; "
            "a második generálásban a hossz és tagolás lazítható."
        )
    logger.info(
        "Unsolved determinisztikus minőségi ellenőrzése sikeres: "
        "%s bekezdés, %s szó; további AI-bírálati/javítási hívás nélkül.",
        len(paragraphs), words,
    )
