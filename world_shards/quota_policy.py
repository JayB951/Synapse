"""Cross-run, section-reserved daily free-provider budget guard.

Limits are repository variables, not guessed vendor quotas. A value of zero or
an unset variable leaves the vendor-native quota/circuit breaker authoritative.
When a budget is configured, telemetry is checked across all manual workflow
runs. Separate shares protect AGORA and Research Frontier from other sections.
"""
import logging
import os
from datetime import datetime
import requests
from zoneinfo import ZoneInfo

LOGGER=logging.getLogger("world-shards-quota-policy")
TZ=ZoneInfo("Europe/Budapest")
BUDGET_ENV={
    "gemini":"WS_GEMINI_DAILY_TOKEN_BUDGET",
    "cloudflare":"WS_CLOUDFLARE_DAILY_TOKEN_BUDGET",
    "groq":"WS_GROQ_DAILY_TOKEN_BUDGET",
}


def _positive_float(name, default):
    raw=os.getenv(name,"").strip()
    if not raw:
        return float(default)
    try:
        value=float(raw)
    except ValueError as error:
        raise ValueError(f"Érvénytelen kvótamegosztás: {name}") from error
    if not 0<=value<1:
        raise ValueError(f"A kvótamegosztás 0 és 1 közötti legyen: {name}")
    return value


def configured_budget(provider):
    name=BUDGET_ENV.get(str(provider))
    if not name:
        return None
    raw=os.getenv(name,"").strip()
    if not raw:
        return None
    try:
        value=int(raw)
    except ValueError as error:
        raise ValueError(f"Érvénytelen napi tokenkeret: {name}") from error
    if value<0:
        raise ValueError(f"A napi tokenkeret nem lehet negatív: {name}")
    return value if value>0 else None


def daily_usage_by_section(provider, edition_date=None):
    base=os.getenv("SUPABASE_URL","").strip().rstrip("/")
    key=(os.getenv("SUPABASE_SERVICE_ROLE_KEY","").strip()
         or os.getenv("SUPABASE_SECRET_KEY","").strip())
    if not base or not key:
        raise RuntimeError("A napi tokenkeret ellenőrzéséhez hiányzik a Supabase szerveroldali kapcsolat.")
    day=edition_date or datetime.now(TZ).date().isoformat()
    response=requests.get(
        base+"/rest/v1/shard_ai_usage_daily_summary",
        params={"select":"section_code,total_tokens,unknown_usage_calls","edition_date":"eq."+day,
                "provider":"eq."+str(provider)},
        headers={"apikey":key,"Authorization":"Bearer "+key,"Accept":"application/json"},
        timeout=8,
    )
    response.raise_for_status()
    rows=response.json()
    reserve=max(0,int(os.getenv("WS_UNKNOWN_USAGE_TOKEN_RESERVE","1500")))
    usage={}
    for row in rows:
        section=str(row.get("section_code") or "unclassified")
        usage[section]=usage.get(section,0)+int(row.get("total_tokens") or 0)+int(row.get("unknown_usage_calls") or 0)*reserve
    return usage


def _section_bucket(section_code):
    section=str(section_code or "")
    if section.startswith("agora_"):
        return "agora"
    if section=="research_frontier":
        return "research"
    return "general"


def provider_budget_status(provider, section_code=None, minimum_required=0):
    """Return budget status for a provider and protected section allocation."""
    budget=configured_budget(provider)
    if budget is None:
        return {"configured":False,"budget":None,"section_budget":None,"used":None,
                "remaining":None,"allowed":True,
                "reason":"Nincs külön beállított napi tokenkeret; a szolgáltató saját free-tier limitje érvényes."}
    try:
        agora_share=_positive_float("WS_AGORA_DAILY_TOKEN_SHARE",0.35)
        research_share=_positive_float("WS_RESEARCH_DAILY_TOKEN_SHARE",0.25)
        if agora_share+research_share>=1:
            raise ValueError("Az AGORA és Research Frontier keretrészesedése együtt nem érheti el a 100%-ot.")
        general_share=1-agora_share-research_share
        bucket=_section_bucket(section_code)
        share={"agora":agora_share,"research":research_share,"general":general_share}[bucket]
        usage=daily_usage_by_section(provider)
    except Exception as error:
        LOGGER.warning("Napi %s tokenkeret nem ellenőrizhető: %s",provider,error)
        return {"configured":True,"budget":budget,"section_budget":None,"used":None,
                "remaining":None,"allowed":False,
                "reason":"A napi tokenfelhasználás vagy kvótamegosztás nem ellenőrizhető, ezért a beállított keret védelmében a szolgáltató kihagyva."}
    if bucket=="agora":
        used=sum(value for section,value in usage.items() if section.startswith("agora_"))
    elif bucket=="research":
        used=usage.get("research_frontier",0)
    else:
        used=sum(value for section,value in usage.items()
                 if not section.startswith("agora_") and section!="research_frontier")
    section_budget=int(budget*share)
    remaining=max(0,section_budget-used)
    required=max(0,int(minimum_required or 0))
    allowed=remaining>0 and remaining>=required
    reason="" if allowed else (f"A {bucket} rovatcsoport napi kerete kimerült ({used}/{section_budget} token)." if remaining<=0 else f"A fennmaradó keret ({remaining} token) kisebb a következő kérés becsült igényénél ({required} token).")
    return {"configured":True,"budget":budget,"section_budget":section_budget,"used":used,
            "remaining":remaining,"minimum_required":required,"allowed":allowed,"bucket":bucket,"share":share,
            "reason":reason}
