"""Cross-run daily free-provider budget with dynamic, priority-protected borrowing.

Provider caps are optional repository variables; never guess vendor free-tier limits.
All sections share each provider's total daily pool. AGORA and Research Frontier
have small protected floors, while unused allocations can be borrowed by any
section. No individual section has a hard token cap.
"""
import logging
import os
from datetime import datetime
import requests
from zoneinfo import ZoneInfo

LOGGER = logging.getLogger("world-shards-quota-policy")
TZ = ZoneInfo("Europe/Budapest")
BUDGET_ENV = {
    "gemini": "WS_GEMINI_DAILY_TOKEN_BUDGET",
    "cloudflare": "WS_CLOUDFLARE_DAILY_TOKEN_BUDGET",
    "groq": "WS_GROQ_DAILY_TOKEN_BUDGET",
}


def _share(name, default):
    raw = os.getenv(name, "").strip()
    if not raw:
        return float(default)
    try:
        value = float(raw)
    except ValueError as error:
        raise ValueError(f"Érvénytelen kvótamegosztás: {name}") from error
    if not 0 <= value < 1:
        raise ValueError(f"A kvótamegosztás 0 és 1 közötti legyen: {name}")
    return value


def configured_budget(provider):
    name = BUDGET_ENV.get(str(provider))
    if not name:
        return None
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"Érvénytelen napi tokenkeret: {name}") from error
    if value < 0:
        raise ValueError(f"A napi tokenkeret nem lehet negatív: {name}")
    return value if value > 0 else None


def daily_usage_by_section(provider, edition_date=None):
    base = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
           or os.getenv("SUPABASE_SECRET_KEY", "").strip())
    if not base or not key:
        raise RuntimeError("A napi tokenkeret ellenőrzéséhez hiányzik a Supabase szerveroldali kapcsolat.")
    day = edition_date or datetime.now(TZ).date().isoformat()
    response = requests.get(
        base + "/rest/v1/shard_ai_usage_daily_summary",
        params={"select": "section_code,total_tokens,unknown_usage_calls",
                "edition_date": "eq." + day, "provider": "eq." + str(provider)},
        headers={"apikey": key, "Authorization": "Bearer " + key, "Accept": "application/json"},
        timeout=8,
    )
    response.raise_for_status()
    rows = response.json()
    reserve = max(0, int(os.getenv("WS_UNKNOWN_USAGE_TOKEN_RESERVE", "1500")))
    usage = {}
    for row in rows:
        section = str(row.get("section_code") or "unclassified")
        usage[section] = usage.get(section, 0) + int(row.get("total_tokens") or 0) + int(row.get("unknown_usage_calls") or 0) * reserve
    return usage


def _section_bucket(section_code):
    section = str(section_code or "")
    if section.startswith("agora_"):
        return "agora"
    if section == "research_frontier":
        return "research"
    return "general"


def _bucket_usage(usage):
    return {
        "agora": sum(value for section, value in usage.items() if section.startswith("agora_")),
        "research": usage.get("research_frontier", 0),
        "general": sum(value for section, value in usage.items()
                       if not section.startswith("agora_") and section != "research_frontier"),
    }


def provider_budget_status(provider, section_code=None, minimum_required=0):
    """Return shared-pool headroom; only priority floors are protected."""
    budget = configured_budget(provider)
    if budget is None:
        return {
            "configured": False, "budget": None, "section_budget": None,
            "used": None, "bucket_used": None, "remaining": None,
            "allowed": True,
            "reason": "Nincs külön beállított alkalmazásszintű keret; a szolgáltató saját free-tier limitje érvényes.",
        }
    try:
        shares = {
            "agora": _share("WS_AGORA_DAILY_TOKEN_SHARE", 0.35),
            "research": _share("WS_RESEARCH_DAILY_TOKEN_SHARE", 0.25),
        }
        if sum(shares.values()) >= 1:
            raise ValueError("Az alap kvótamegosztások összege nem érheti el a 100%-ot.")
        floors = {
            "agora": _share("WS_AGORA_PROTECTED_FLOOR_SHARE", 0.15),
            "research": _share("WS_RESEARCH_PROTECTED_FLOOR_SHARE", 0.08),
        }
        if sum(floors.values()) >= 1:
            raise ValueError("A védett prioritási tartalékok összege nem érheti el a 100%-ot.")
        usage = daily_usage_by_section(provider)
    except Exception as error:
        LOGGER.warning("Napi %s tokenkeret nem ellenőrizhető: %s", provider, error)
        return {
            "configured": True, "budget": budget, "section_budget": None,
            "used": None, "bucket_used": None, "remaining": None,
            "allowed": False,
            "reason": "A napi tokenfelhasználás vagy kvótabeállítás nem ellenőrizhető; a beállított keret védelmében a szolgáltató kihagyva.",
        }

    bucket = _section_bucket(section_code)
    buckets = _bucket_usage(usage)
    total_used = sum(buckets.values())
    total_remaining = max(0, budget - total_used)
    bucket_used = buckets[bucket]
    base_share = shares.get(bucket, 1 - sum(shares.values()))
    base_remaining = max(0, int(budget * base_share) - bucket_used)

    agora_floor_remaining = max(0, int(budget * floors["agora"]) - buckets["agora"])
    research_floor_remaining = max(0, int(budget * floors["research"]) - buckets["research"])
    if bucket == "agora":
        protected_for_others = 0
    elif bucket == "research":
        protected_for_others = agora_floor_remaining
    else:
        protected_for_others = agora_floor_remaining + research_floor_remaining

    # A section may use its own base share plus any pool not needed for the
    # remaining priority floors. This makes allocations soft, not hard caps.
    accessible_remaining = min(
        total_remaining,
        max(base_remaining, total_remaining - protected_for_others),
    )
    required = max(0, int(minimum_required or 0))
    allowed = accessible_remaining > 0 and accessible_remaining >= required
    reason = "" if allowed else (
        f"A szolgáltató teljes napi keretéből jelenleg {total_remaining} token maradt, "
        f"ebből {accessible_remaining} használható ehhez a rovatcsoporthoz."
        if accessible_remaining <= 0 else
        f"A rovat számára jelenleg elérhető {accessible_remaining} token kevesebb a következő kérés becsült igényénél ({required})."
    )
    return {
        "configured": True,
        "budget": budget,
        "section_budget": total_used + accessible_remaining,
        "used": total_used,
        "bucket_used": bucket_used,
        "remaining": accessible_remaining,
        "total_remaining": total_remaining,
        "minimum_required": required,
        "allowed": allowed,
        "bucket": bucket,
        "share": base_share,
        "protected_reserve_remaining": protected_for_others,
    }
