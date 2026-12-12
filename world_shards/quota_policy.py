"""Cross-run daily free-provider budget guard.

Limits are repository variables, not guessed vendor quotas. A value of zero or
an unset variable leaves the vendor-native quota/circuit breaker authoritative.
When a budget is configured, missing telemetry fails closed for that provider.
"""
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote

import requests

LOGGER=logging.getLogger("world-shards-quota-policy")
TZ=ZoneInfo("Europe/Budapest")
BUDGET_ENV={
    "gemini":"WS_GEMINI_DAILY_TOKEN_BUDGET",
    "cloudflare":"WS_CLOUDFLARE_DAILY_TOKEN_BUDGET",
    "groq":"WS_GROQ_DAILY_TOKEN_BUDGET",
}


def configured_budget(provider):
    name=BUDGET_ENV.get(str(provider))
    if not name:
        return None
    raw=os.getenv(name,"").strip()
    if not raw:
        return None
    try:
        value=int(raw)
    except ValueError:
        raise ValueError(f"Érvénytelen napi tokenkeret: {name}")
    return value if value>0 else None


def daily_usage(provider, edition_date=None):
    base=os.getenv("SUPABASE_URL","").strip().rstrip("/")
    key=(os.getenv("SUPABASE_SERVICE_ROLE_KEY","").strip()
         or os.getenv("SUPABASE_SECRET_KEY","").strip())
    if not base or not key:
        raise RuntimeError("A napi tokenkeret ellenőrzéséhez hiányzik a Supabase szerveroldali kapcsolat.")
    day=edition_date or datetime.now(TZ).date().isoformat()
    response=requests.get(
        base+"/rest/v1/shard_ai_usage_daily_summary",
        params={"select":"total_tokens,unknown_usage_calls","edition_date":"eq."+day,
                "provider":"eq."+str(provider)},
        headers={"apikey":key,"Authorization":"Bearer "+key,"Accept":"application/json"},
        timeout=8,
    )
    response.raise_for_status()
    rows=response.json()
    reserve=int(os.getenv("WS_UNKNOWN_USAGE_TOKEN_RESERVE","1500"))
    total=sum(int(row.get("total_tokens") or 0) for row in rows)
    unknown=sum(int(row.get("unknown_usage_calls") or 0) for row in rows)
    return total+unknown*max(0,reserve)


def provider_budget_status(provider):
    """Return a structured budget status; no configured cap means unlimited here."""
    budget=configured_budget(provider)
    if budget is None:
        return {"configured":False,"budget":None,"used":None,"remaining":None,"allowed":True,
                "reason":"Nincs külön beállított napi tokenkeret; a szolgáltató saját free-tier limitje érvényes."}
    try:
        used=daily_usage(provider)
    except Exception as error:
        LOGGER.warning("Napi %s tokenkeret nem ellenőrizhető: %s",provider,error)
        return {"configured":True,"budget":budget,"used":None,"remaining":None,"allowed":False,
                "reason":"A napi tokenfelhasználás nem ellenőrizhető, ezért a beállított keret védelmében a szolgáltató kihagyva."}
    remaining=max(0,budget-used)
    return {"configured":True,"budget":budget,"used":used,"remaining":remaining,
            "allowed":remaining>0,
            "reason":"" if remaining>0 else f"A napi beállított keret kimerült ({used}/{budget} token)."}
