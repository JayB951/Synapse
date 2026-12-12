"""Section-aware provider ordering for free-tier manual article generation."""
import os

DEFAULT_ORDER = ("gemini_primary", "gemini_secondary", "cloudflare", "groq")
AGORA_ORDER = ("gemini_primary", "gemini_secondary", "groq", "cloudflare")
ALLOWED_PROVIDERS = frozenset(DEFAULT_ORDER)


def provider_order_for_section(section_code):
    """Return a safe provider order; no paid or unknown providers are accepted."""
    is_agora = str(section_code).startswith("agora_")
    default = AGORA_ORDER if is_agora else DEFAULT_ORDER
    env_name = "WS_AGORA_PROVIDER_ORDER" if is_agora else "WS_DEFAULT_PROVIDER_ORDER"
    configured = os.getenv(env_name, "").strip()
    if not configured:
        return default
    requested = tuple(item.strip() for item in configured.split(",") if item.strip())
    if not requested or any(item not in ALLOWED_PROVIDERS for item in requested):
        raise ValueError(f"Érvénytelen ingyenes AI-szolgáltatói sorrend: {env_name}")
    # Append any omitted supported fallbacks in the canonical default order.
    return requested + tuple(item for item in default if item not in requested)
