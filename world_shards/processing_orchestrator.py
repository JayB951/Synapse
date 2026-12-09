"""Provider-level orchestration for one World Shards section.

This module owns provider ordering, availability checks, quota-aware fallback
selection, and provider-state cleanup. Editorial generation and quality rules
remain in the section processor.
"""

import logging
import os

from world_shards import ai_gateway
from ai_usage_telemetry import set_usage_context, mark_last_usage_outcome

logger = logging.getLogger("world_shards_processor")


def process_with_provider_fallback(item, process_once, primary_model, fallback_model, editorial_round=1):
    """Run one complete editorial round through Gemini/Gemini/Cloudflare/Groq."""
    providers = (
        ("gemini_primary", primary_model),
        ("gemini_secondary", fallback_model),
        ("cloudflare", os.getenv(
            "CLOUDFLARE_TEXT_MODEL", ai_gateway.CLOUDFLARE_DEFAULT_MODEL
        ).strip()),
        ("groq", os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()),
    )
    last_error = None
    set_usage_context(
        section_code=item.get("section_code") or "unclassified",
        edition_date=os.getenv("EDITION_DATE"),
        operation=f"section_generation_round_{int(editorial_round)}",
    )
    try:
        for provider, model in providers:
            available, reason = ai_gateway.provider_available(provider, model)
            if not available:
                logger.warning("%s; szolgáltatói szint kihagyva: %s", reason, provider)
                continue
            if provider == "groq" and item.get("section_code") == "unsolved":
                model = ai_gateway.UNSOLVED_GROQ_MODEL
                logger.info("Unsolved takarékos Groq-modell kiválasztva: %s", model)
            ai_gateway.set_active_provider(provider, model, item.get("section_code"))
            logger.warning(
                "ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS: round=%s | %s | %s | %s",
                editorial_round, item.get("section_code"), provider, model,
            )
            try:
                process_once(item)
                logger.info(
                    "A rovat sikeresen elkészült ezzel a szolgáltatóval: %s (%s).",
                    provider, model,
                )
                return
            except Exception as error:
                # A quality gate is a content rejection, not a provider outage.
                from world_shards.quality_policy import QualityGateError
                if isinstance(error, QualityGateError):
                    mark_last_usage_outcome("rejected_by_quality_gate", error)
                    logger.exception(
                        "A rovat minőségi kapun bukott el (%s / %s, teljes kör %s); "
                        "azonos körben nem indítunk szolgáltatói failovert.",
                        provider, model, editorial_round,
                    )
                    raise
                last_error = error
                mark_last_usage_outcome("provider_or_generation_error", error)
                logger.exception(
                    "A teljes rovatpróbálkozás technikai vagy generálási hibával "
                    "elbukott (%s / %s): %s", provider, model, error,
                )
        raise RuntimeError(
            f"A(z) {item.get('section_code')} rovat egyik AI-szolgáltatóval sem "
            f"készült el. Utolsó hiba: {last_error}"
        ) from last_error
    finally:
        ai_gateway.reset_active_provider()
