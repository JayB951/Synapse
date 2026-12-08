"""Content generation and structured-output retry policy.

Provider selection remains in processing_orchestrator; this module handles only
prompt dispatch, schema selection, JSON parsing and bounded format retries.
"""

from ai_usage_telemetry import mark_last_usage_outcome

def generate_content_with_retries(section_code, source, *, build_prompt, call_gemini, parse_generated_content, logger, research_frontier_schema, joke_twopart_schema, json_retry_limit):

    prompt = build_prompt(
        section_code,
        source
    )

    metadata = source.get("metadata") or {}
    joke_twopart = (
        section_code == "closing"
        and (metadata.get("source_provider") == "JokeAPI" or metadata.get("joke_id") is not None)
        and metadata.get("joke_type") == "twopart"
    )
    response_schema = (
        research_frontier_schema
        if section_code == "research_frontier"
        else joke_twopart_schema
        if joke_twopart
        else None
    )

    last_error = None
    retry_limit = 0 if section_code == "unsolved" else json_retry_limit

    for attempt in range(1, retry_limit + 2):

        logger.info(
            f"Gemini generálás: {attempt}. próbálkozás."
        )

        generated_text = call_gemini(
            prompt,
            response_schema=response_schema
        )

        try:

            parsed = parse_generated_content(
                generated_text,
                section_code=section_code,
                source=source,
            )
            mark_last_usage_outcome("accepted_by_parser")
            return parsed

        except RuntimeError as error:

            last_error = error
            mark_last_usage_outcome("rejected_by_parser", error)

            logger.warning(
                f"Hibás Gemini-kimenet: {error}"
            )

            if attempt <= retry_limit:

                prompt += (
                    "\n\nJAVÍTSD A KIMENETET. Az előző válasz konkrét validációs hibája: "
                    + str(error) + ". Kizárólag érvényes JSON-t adj vissza. "
                    "Research Frontier esetén a summary pontosan EGY teljes magyar mondat legyen; "
                    "a novelty 4–5, a challenge 1–3, a synthesis pontosan 1 mondat. "
                    "Pontosan title, summary, novelty, challenge és synthesis mezőket használj. "
                    "Kétrészes JokeAPI-viccnél pontosan title, summary, setup és delivery mezőket adj vissza. "
                    "Más rovatnál maradjon a title, summary, body struktúra. "
                    "Ne írj a JSON elé vagy mögé semmit."
                )

    raise RuntimeError(
        f"A Gemini többszöri próbálkozás után sem adott "
        f"érvényes JSON-t: {last_error}"
    )
