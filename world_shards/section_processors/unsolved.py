"""Unsolved section deterministic quality gate."""
import re
from world_shards.quality_policy import QualityGateError

def validate(source, generated, logger):
    body = str(generated.get("body") or "").strip()
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    words = len(body.split())
    source_title = str(source.get("title") or "").casefold()
    article_text = (str(generated.get("title") or "") + " " + body).casefold()
    case_tokens = [
        token for token in re.findall(r"[a-z0-9]+", source_title)
        if len(token) >= 4 and token not in {"the", "case", "mystery"}
    ]
    case_identified = not case_tokens or any(token in article_text for token in case_tokens)
    has_open_question = "?" in body
    if not 1 <= len(paragraphs) <= 4 or not 80 <= words <= 200 or not case_identified or not has_open_question:
        raise QualityGateError(
            "Unsolved helyi minőségi kapu: "
            f"{len(paragraphs)} bekezdés, {words} szó, "
            f"konkrét eset azonosítva={case_identified}, "
            f"nyitott kérdés={has_open_question}. "
            "Másik forrásjelölt szükséges; újabb AI-javító hívás nem indul."
        )
    logger.info(
        "Unsolved determinisztikus minőségi ellenőrzése sikeres: "
        "%s bekezdés, %s szó; további AI-bírálati/javítási hívás nélkül.",
        len(paragraphs), words,
    )
