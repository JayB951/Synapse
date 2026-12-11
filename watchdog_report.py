import ast, json, os, re, smtplib, urllib.parse, urllib.request, urllib.error, html
from collections import defaultdict
from edition_schedule import edition_manifest
from datetime import datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo
from publication_timing import watchdog_report_allowed

TZ = ZoneInfo("Europe/Budapest")
REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GH_TOKEN"]
API = "https://api.github.com/repos/" + REPO
BASE = os.environ.get("SUPABASE_URL", "").rstrip("/")
DBKEY = os.environ.get("SUPABASE_SECRET_KEY", "")

QUALITY_LABELS = {
    "specific_historical_event":"Egyetlen konkrét történelmi esemény",
    "date_and_location_grounded":"Dátum és helyszín forrással alátámasztva",
    "belligerents_and_objectives_clear":"Szemben álló felek és céljaik",
    "military_analysis_substantive":"Érdemi hadtörténeti elemzés",
    "chronology_and_turning_point_clear":"Eseménysorrend és fordulópont",
    "outcome_and_consequences_accurate":"Eredmény és következmények pontossága",
    "uncertainty_and_source_limits_respected":"Forráskorlátok és bizonytalanság kezelése",
    "no_invented_facts":"Nem tartalmaz kitalált tényt",
    "substantive_hungarian_article":"Tartalmas, koherens magyar cikk",
    "specific_philosophical_subject":"Konkrét filozófiai téma",
    "central_question_explained":"A központi kérdés kifejtése",
    "reasoning_reconstructed":"Az érvelés logikai rekonstrukciója",
    "positions_fairly_distinguished":"Álláspontok korrekt elkülönítése",
    "counterargument_present":"Érdemi ellenérv",
    "contemporary_relevance_reasoned":"Indokolt mai relevancia",
    "factual_and_historical_grounding":"Ténybeli és történeti megalapozottság",
    "source_fidelity":"Forráshűség",
    "artist_context_grounded":"A művész hátterének megalapozottsága",
    "creation_and_technique_grounded":"Keletkezés és technika alátámasztása",
    "visual_analysis_responsible":"Felelős képelemzés",
    "significance_explained":"A mű jelentőségének magyarázata",
    "specific_and_substantive":"Konkrét, érdemi tartalom",
    "one_specific_concept":"Egyetlen konkrét fogalom",
    "definition_accurate":"Pontos definíció",
    "mechanism_explained":"A működési mechanizmus magyarázata",
    "worked_example_present":"Végigvezetett példa",
    "misconception_addressed":"Gyakori tévhit kezelése",
    "limits_and_applications_explained":"Alkalmazások és korlátok",
    "no_unsupported_specifics":"Nem tartalmaz alá nem támasztott részleteket",
    "significance_one_sentence":"Jelentőség: pontosan egy mondat",
    "novelty_four_to_five_sentences":"Újdonság: 4–5 mondat",
    "challenge_one_to_three_sentences":"Kritika: 1–3 mondat",
    "synthesis_one_sentence":"Szintézis: pontosan egy mondat",
    "all_fields_substantive":"Minden elem érdemi",
    "track_and_artist_identified":"Előadó és zeneszám azonosítható",
    "catalogue_link_valid":"Katalóguslink ellenőrzött",
    "music_record_facts_preserved":"Zenei rekord tényei megőrizve",
    "substantive_editorial_text":"Érdemi ajánlószöveg",
    "source_content_preserved":"Forrástartalom változatlanul megőrizve",
    "film_metadata_present":"Filmazonosító adatok megvannak",
    "participants_and_arena_present":"Résztvevők és helyszín megadva",
    "scenario_metadata_present":"Forgatókönyv-metaadat megvan",
    "content_type_valid":"Tartalomtípus érvényes",
    "story_present":"Történet nem üres",
    "preedited_record":"Előzetesen ellenőrzött rekord",
    "language_and_image_present":"Nyelvazonosító és kép megvan",
    "independent_answer_review":"Független válaszkulcs-ellenőrzés",
    "four_unique_options":"Négy különböző válaszlehetőség",
    "domain_and_topic":"Domain és témakör megadva",
    "answer_explanation_match":"Válaszkulcs és magyarázat egyezik",
    "gate_execution":"A minőségkapu lefutása",
    "reviewer_decision":"Összesített szerkesztői döntés (súlyosság alapján)",
    "approved":"Összesített jóváhagyás",
    "opinions_coherent":"A vélemények gondolatmenete koherens",
    "historical_persona_consistent":"Történelmi személyiséghez illeszkedő álláspont",
    "debate_responsive":"A vita reagál a másik álláspontjára",
    "factually_grounded":"Tényekkel alátámasztott állítások",
    "natural_hungarian":"Természetes magyar nyelv",
    "reviewer_available":"Független bíráló elérhető",
    "hungary_event_selected":"Magyar hír kiválasztva",
    "hungary_freshness":"Magyar hír frissessége",
    "hungary_source":"Magyar hír forrása ellenőrzött",
    "international_event_selected":"Nemzetközi hír kiválasztva",
    "international_freshness":"Nemzetközi hír frissessége",
    "international_source":"Nemzetközi hír forrása ellenőrzött",
    "international_hungarian_translation":"Nemzetközi hír magyar fordítása",
    "international_translation_editorial_review":"Fordítás tényhűségi és nyelvi ellenőrzése",
    "distinct_hungarian_and_world_events":"Külön magyar és nemzetközi esemény",
}

NAMES = {"research_frontier":"Research Frontier","art_of_the_day":"Art of the Day","the_thinker":"The Thinker","battlefield":"Battlefield","fundamentals":"Fundamentals","world_explorer":"World Explorer","unsolved":"Unsolved","music_of_the_day":"Music of the Day","what_if":"WHAT IF","monster_hunt":"Napi szörnyvadászat","vs":"VS.","captain_bridge":"Kapitány a hídon","closing":"Closing","agora":"AGORA","cisa_daily_challenge":"CISA Daily Challenge","editorial_oracle":"Szerkesztői jósda","team_up":"Team UP"}

def get(url, db=False):
    headers = {"Accept":"application/json"}
    if db: headers.update({"apikey":DBKEY,"Authorization":"Bearer "+DBKEY})
    else: headers.update({"Authorization":"Bearer "+TOKEN,"X-GitHub-Api-Version":"2022-11-28"})
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as r: return json.loads(r.read().decode())

def db_rows(table, params):
    if not BASE or not DBKEY: raise RuntimeError("Supabase credentials missing")
    return get(BASE+"/rest/v1/"+table+"?"+urllib.parse.urlencode(params), True)

def find_run():
    path=os.environ.get("GITHUB_EVENT_PATH","")
    event={}
    if path and os.path.isfile(path):
        with open(path,encoding="utf-8") as f: event=json.load(f)
    run=(event.get("workflow_run") or {}).get("id")
    if run: return get(API+"/actions/runs/"+str(run))
    today=datetime.now(TZ).date()
    runs=get(API+"/actions/workflows/world-shards-daily.yml/runs?branch=main&per_page=100").get("workflow_runs",[])
    matches=[]
    for r in runs:
        # Manual dispatches are diagnostics, not proof of the scheduled production release.
        if r.get("event") not in ("schedule", "repository_dispatch"):
            continue
        stamp=r.get("run_started_at") or r.get("created_at")
        if stamp and datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(TZ).date()==today:
            matches.append(r)
    matches.sort(key=lambda x:(x.get("run_number",0),x.get("run_attempt",1)),reverse=True)
    return matches[0] if matches else None


def dispatch_daily_recovery(edition_date):
    """Ask the existing daily workflow to recover today's missing scheduled start."""
    payload = {
        "event_type": "world-shards-watchdog-retry",
        "client_payload": {
            "edition_date": str(edition_date),
            "watchdog_recovery": True,
        },
    }
    request = urllib.request.Request(
        API + "/dispatches",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + TOKEN,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        status = getattr(response, "status", None) or response.getcode()
        if status not in (200, 201, 202, 204):
            raise RuntimeError("GitHub repository_dispatch HTTP " + str(status))
    print("WATCHDOG_DAILY_RECOVERY_DISPATCH_ACCEPTED " + str(edition_date))
    return True


def has_report_receipt(date, receipt_key="scheduled"):
    """Check durable receipts; a later workflow completion may update an earlier deadline alert."""
    prefix = "world-shards-watchdog-sent-" + str(date)
    artifacts = get(API + "/actions/artifacts?per_page=100").get("artifacts", [])
    live_names = {
        str(item.get("name") or "")
        for item in artifacts
        if not item.get("expired", False)
    }
    if receipt_key == "scheduled":
        # Preserve compatibility with legacy date-only receipts. Any completed-run
        # receipt also proves that the scheduled report would now be redundant.
        return (
            prefix in live_names
            or prefix + "-scheduled" in live_names
            or any(name.startswith(prefix + "-") for name in live_names)
        )
    return prefix + "-" + str(receipt_key) in live_names

def run_jobs(run):
    if not run: return []
    return get(API+"/actions/runs/"+str(run["id"])+"/jobs?per_page=100").get("jobs",[])

def logs_for(jobs):
    result=[]
    for job in jobs:
        try:
            url=API+"/actions/jobs/"+str(job["id"])+"/logs"
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/vnd.github+json"})
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None
            opener=urllib.request.build_opener(NoRedirect)
            try: response=opener.open(req,timeout=30)
            except urllib.error.HTTPError as e:
                if e.code not in (301,302,303) or not e.headers.get("Location"): raise
                # The signed log-storage URL is a different host: never forward the GitHub token.
                response=urllib.request.urlopen(e.headers["Location"],timeout=30)
            with response: result.append(response.read().decode("utf-8",errors="replace"))
        except Exception as e: result.append("LOG_READ_ERROR "+type(e).__name__)
    return "\n".join(result)

def related_diagnostic_workflow_logs(date):
    """Include the same-day post-publication offline AGORA audit for diagnostic context."""
    try:
        runs = get(API + "/actions/workflows/agora-daily-preview.yml/runs?branch=main&per_page=100").get("workflow_runs", [])
    except Exception as error:
        return "\nRELATED_DIAGNOSTIC_WORKFLOW_LOG_READ_ERROR " + type(error).__name__
    blocks = []
    for item in runs:
        stamp = item.get("run_started_at") or item.get("created_at")
        if not stamp:
            continue
        try:
            local_date = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(TZ).date().isoformat()
        except ValueError:
            continue
        if local_date != date:
            continue
        jobs = run_jobs(item)
        if not jobs:
            continue
        detail = logs_for(jobs)
        header = "RELATED_DIAGNOSTIC_WORKFLOW name=AGORA Offline Post-Publication Audit run_id=" + str(item.get("id")) + " conclusion=" + str(item.get("conclusion") or item.get("status"))
        blocks.append(header + "\n" + detail)
    return "\n".join(blocks)


def telemetry(run,date):
    rows=[]; error=None
    try:
        p={"select":"section_code,section_detail,provider,model,input_tokens,output_tokens,total_tokens,tokens_estimated,status,operation,error_message,workflow_run_id,created_at","edition_date":"eq."+date,"order":"created_at.asc"}
        # A napi riport minden aznapi próbálkozás fogyasztását összesíti, nem csak az utolsó workflow-futásét.
        rows=db_rows("shard_ai_usage_events",p)
    except Exception as e: error="AI-mérés: "+type(e).__name__
    quota=None
    try:
        q=db_rows("shard_ai_quota_status",{"select":"gemini_exhausted,cloudflare_exhausted,groq_exhausted,details,updated_at","edition_date":"eq."+date,"limit":"1"})
        quota=q[0] if q else None
    except Exception as e: error=(error+"; " if error else "")+"kvóta: "+type(e).__name__
    return rows,quota,error

def active_logical_sections(date):
    """Return every logical section expected by the date-anchored manifest."""
    manifest = edition_manifest(date)
    sections = [
        str(code) for code, count in (manifest.get("counts") or {}).items()
        if int(count or 0) > 0
    ]
    if any(int(count or 0) > 0 for count in (manifest.get("agora_counts") or {}).values()):
        sections.append("agora")
    return sections


def normalize_provider_name(provider):
    value = str(provider or "unknown").strip().lower()
    if value.startswith("gemini"):
        return "gemini"
    if "cloudflare" in value or value == "cf":
        return "cloudflare"
    if "groq" in value:
        return "groq"
    return "unknown"


def aggregate_section_provider_usage(rows):
    """Aggregate provider token usage per logical rovat without inventing unknown tokens."""
    result = defaultdict(lambda: defaultdict(lambda: {
        "tokens": 0, "calls": 0, "estimated": 0, "unknown": 0, "errors": 0
    }))
    for row in rows or []:
        section = str(row.get("section_code") or "unclassified")
        provider = normalize_provider_name(row.get("provider"))
        bucket = result[section][provider]
        bucket["calls"] += 1
        if row.get("total_tokens") is None:
            bucket["unknown"] += 1
        else:
            bucket["tokens"] += int(row["total_tokens"])
            if row.get("tokens_estimated"):
                bucket["estimated"] += 1
        if row.get("status") == "provider_error":
            bucket["errors"] += 1
    return result


def quality_gate_status_by_section(events, date):
    """Give every active rovat the latest status of each gate instance, or not-run."""
    grouped = defaultdict(dict)
    for event in events or []:
        raw_code = str(event.get("section_code") or "unknown")
        code = raw_code
        checks = event.get("checks") or {}
        if code in {"agora_hungary", "agora_world", "agora_editorial"} or (
            code == "research_frontier"
            and any(str(key).startswith(("hungary_", "international_")) for key in checks)
        ):
            code = "agora"
        gate_name = str(event.get("gate_name") or event.get("gate") or "default")
        instance = str(
            event.get("content_id")
            or event.get("item_id")
            or event.get("part")
            or event.get("block")
            or ""
        )
        gate_key = (raw_code, gate_name, instance)
        try:
            attempt = int(event.get("attempt", 1))
        except (TypeError, ValueError):
            attempt = 1
        status = str(event.get("status") or "unknown").lower()
        previous = grouped[code].get(gate_key)
        if previous is None or attempt >= previous[0]:
            grouped[code][gate_key] = (attempt, status)

    codes = active_logical_sections(date)
    codes.extend(code for code in grouped if code not in codes)
    result = []
    for code in codes:
        statuses = [value[1] for value in grouped.get(code, {}).values()]
        if not statuses:
            status = "not_run"
        elif "failed" in statuses:
            status = "failed"
        elif all(value == "passed" for value in statuses):
            status = "passed"
        else:
            status = "unknown"
        result.append({"section_code": code, "status": status, "checks": len(statuses)})
    return result


def parse_provider_attempts(logtext):
    """Parse per-section provider attempts and editorial rounds from workflow logs."""
    attempts = []
    pattern = re.compile(
        r"ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS:\s*round=(\d+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*(.+)",
        re.IGNORECASE,
    )
    for line in (logtext or "").splitlines():
        match = pattern.search(line)
        if not match:
            continue
        try:
            round_number = int(match.group(1))
        except (TypeError, ValueError):
            continue
        code = match.group(2).strip()
        if code in {"agora_hungary", "agora_world", "agora_editorial"}:
            code = "agora"
        attempts.append({
            "section_code": code,
            "round": round_number,
            "provider": match.group(3).strip().lower(),
            "model": match.group(4).strip(),
        })
    return attempts


def summarize_provider_attempts(attempts, date):
    grouped = defaultdict(list)
    for attempt in attempts or []:
        grouped[attempt["section_code"]].append(attempt)
    codes = active_logical_sections(date)
    codes.extend(code for code in grouped if code not in codes)
    result = []
    for code in codes:
        values = grouped.get(code, [])
        providers = list(dict.fromkeys(item["provider"] for item in values))
        fallback = [provider for provider in providers if provider != "gemini_primary"]
        rounds = sorted({item["round"] for item in values})
        result.append({
            "section_code": code,
            "attempts": len(values),
            "rounds": rounds,
            "providers": providers,
            "fallback": fallback,
        })
    return result


def section_health(date, logtext):
    """Detect missing logical sections from the stored manifest, edition metadata and logs."""
    missing = set()
    try:
        editions = db_rows(
            "shard_editions",
            {"select": "id,metadata,status", "edition_date": "eq." + date, "limit": "1"},
        )
        if editions:
            edition = editions[0]
            metadata = edition.get("metadata") if isinstance(edition.get("metadata"), dict) else {}

            # The edition's saved manifest is authoritative for historical editions.
            # Fall back to the current date-anchored manifest for older rows without a snapshot.
            manifest = metadata.get("edition_manifest")
            if not isinstance(manifest, dict) or not isinstance(manifest.get("counts"), dict):
                manifest = edition_manifest(date)

            saved_missing = metadata.get("missing_sections")
            if isinstance(saved_missing, dict):
                for code, count in saved_missing.items():
                    try:
                        if int(count) > 0:
                            missing.add(str(code))
                    except (TypeError, ValueError):
                        missing.add(str(code))
            elif isinstance(saved_missing, (list, tuple, set)):
                missing.update(str(code) for code in saved_missing if code)

            items = db_rows(
                "shard_edition_items",
                {
                    "select": "section_code,editor_note,processing_status",
                    "edition_id": "eq." + edition["id"],
                },
            )
            actual_counts = defaultdict(int)
            agora_notes = defaultdict(int)
            agora_note_to_key = {
                "MAGYAR AGORA": "agora_hungary",
                "WORLD AGORA": "agora_world",
            }
            for item in items:
                note = item.get("editor_note")
                if note in agora_note_to_key:
                    agora_notes[note] += 1
                    logical_code = "agora"
                else:
                    logical_code = item.get("section_code") or "ismeretlen"
                    actual_counts[logical_code] += 1

                if item.get("processing_status") != "completed":
                    missing.add(logical_code)

            for code, expected_count in manifest.get("counts", {}).items():
                try:
                    expected_count = int(expected_count)
                except (TypeError, ValueError):
                    continue
                if actual_counts.get(code, 0) < expected_count:
                    missing.add(str(code))

            for agora_key, expected_count in (manifest.get("agora_counts") or {}).items():
                note = next(
                    (label for label, key in agora_note_to_key.items() if key == agora_key),
                    None,
                )
                if note is None:
                    continue
                try:
                    expected_count = int(expected_count)
                except (TypeError, ValueError):
                    continue
                if agora_notes.get(note, 0) < expected_count:
                    missing.add("agora")
        else:
            # No edition row means no expected rovat is yet confirmed as generated/stored.
            missing.update(active_logical_sections(date))
    except Exception:
        # Keep log-based recovery available if Supabase cannot be queried.
        pass

    for line in logtext.splitlines():
        match = re.search(r"(?:rovateltérések|hibák)\s*=\s*(\{.*?\})", line)
        if not match:
            match = re.search(r"hiányzó rovatok\s*:\s*(\{.*?\})", line, re.IGNORECASE)
        if match:
            try:
                for code, count in ast.literal_eval(match.group(1)).items():
                    if int(count) > 0:
                        missing.add(str(code))
            except (ValueError, SyntaxError, TypeError):
                pass
        agora = re.search(r"AGORA-eltérések\s*=\s*(\[[^]]*\])", line)
        if agora:
            try:
                if ast.literal_eval(agora.group(1)):
                    missing.add("agora")
            except (ValueError, SyntaxError):
                pass
        lower = line.casefold()
        if "agora szerkezeti ellenőrzés blokkolta a mentést" in lower or "agora-hiba" in lower:
            missing.add("agora")
        if "cisa daily challenge nem ment át" in lower or "cisa kérdésgenerálási próbálkozás" in lower:
            missing.add("cisa_daily_challenge")
    return sorted(missing)

def parse_quality_gate_events(logtext):
    """Read explicit per-gate telemetry; never infer a pass from missing log lines."""
    events = []
    for line in logtext.splitlines():
        marker = "WATCHDOG_QUALITY_GATE "
        if marker not in line:
            continue
        try:
            event = json.loads(line.split(marker, 1)[1].strip())
            if not isinstance(event, dict) or not event.get("section_code"):
                continue
            events.append(event)
        except (ValueError, TypeError):
            continue
    return events


def parse_related_diagnostic_workflows(logtext):
    workflows = []
    for line in logtext.splitlines():
        if not line.startswith("RELATED_DIAGNOSTIC_WORKFLOW "):
            continue
        fields = dict(re.findall(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)", line))
        name_match = re.search(r"name=(.*?)\s+run_id=", line)
        workflows.append({
            "name": name_match.group(1).strip() if name_match else fields.get("name", "Ismeretlen diagnosztikai workflow"),
            "run_id": fields.get("run_id", "unknown"),
            "conclusion": fields.get("conclusion", "unknown"),
        })
    return workflows


def parse_ai_usage_log(logtext):
    """Recover legacy per-request usage lines when DB telemetry is not available."""
    recovered = []
    for line in logtext.splitlines():
        if "AI_USAGE " not in line:
            continue
        fields = dict(re.findall(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)", line.split("AI_USAGE ", 1)[1]))
        provider = fields.get("provider")
        if not provider:
            continue
        prompt = fields.get("input_tokens", fields.get("prompt_tokens"))
        output = fields.get("output_tokens")
        total = fields.get("total_tokens")
        try: prompt_n = int(prompt) if prompt not in (None, "unknown", "None") else None
        except (TypeError, ValueError): prompt_n = None
        try: output_n = int(output) if output not in (None, "unknown", "None") else None
        except (TypeError, ValueError): output_n = None
        try: total_n = int(total) if total not in (None, "unknown", "None") else None
        except (TypeError, ValueError): total_n = None
        if total_n is None and (prompt_n is not None or output_n is not None):
            total_n = (prompt_n or 0) + (output_n or 0)
        recovered.append({
            "section_code": fields.get("section") or fields.get("section_code") or "unclassified",
            "provider": provider.lower(), "model": fields.get("model") or "unknown",
            "input_tokens": prompt_n, "output_tokens": output_n, "total_tokens": total_n,
            "tokens_estimated": fields.get("estimated", "false").lower() == "true",
            "status": fields.get("status") or "response_received",
            "operation": fields.get("operation") or "legacy_workflow_log", "error_message": None,
        })
    return recovered


def classify_provider_error(value):
    lower = str(value or "").lower()
    if any(term in lower for term in ("daily free allocation", "daily quota", "daily limit", "quota exceeded", "free_tier_requests", "neurons", "napi kvóta", "kvóta kimerült", "per day limit")):
        return "daily_quota_exhausted"
    if "429" in lower or "tokens per minute" in lower or "tokens_per_minute" in lower:
        return "rate_limited"
    if any(term in lower for term in ("timed out", "timeout", "read timeout", "időtúllép")):
        return "timeout"
    if any(term in lower for term in ("503", "502", "504", "service unavailable", "temporarily unavailable", "unavailable")):
        return "temporary_service_unavailable"
    if "json" in lower and any(term in lower for term in ("invalid", "érvénytelen", "parse", "parser")):
        return "invalid_json_response"
    if any(term in lower for term in ("not configured", "nincs konfigurálva", "missing", "hiányzik")):
        return "provider_not_configured"
    return "provider_error"


def parse_provider_failure_signals(logtext, rows=None):
    """Classify visible provider failures without mistaking outages or bad JSON for quota exhaustion."""
    grouped = defaultdict(lambda: {"count": 0, "categories": defaultdict(int), "samples": []})
    for row in rows or []:
        if row.get("status") != "provider_error":
            continue
        provider = (row.get("provider") or "unknown").lower()
        detail = str(row.get("error_message") or "Provider error recorded in telemetry")
        item = grouped[provider]
        item["count"] += 1
        item["categories"][classify_provider_error(detail)] += 1
        if len(item["samples"]) < 2: item["samples"].append(detail[:350])
    for line in logtext.splitlines():
        lower = line.lower()
        if not any(term in lower for term in ("warning", "error", "exception", "timeout", "timed out", "429", "503", "502", "504", "quota", "kvóta", "sikertelen", "unavailable")):
            continue
        if "ai_usage " in lower: continue
        if "gemini" in lower or "generativelanguage.googleapis.com" in lower: provider = "gemini"
        elif "cloudflare" in lower or "workers ai" in lower: provider = "cloudflare"
        elif "groq" in lower: provider = "groq"
        else: continue
        item = grouped[provider]
        item["count"] += 1
        item["categories"][classify_provider_error(line)] += 1
        if len(item["samples"]) < 2: item["samples"].append(line.strip()[-350:])
    return {p: {"count": d["count"], "categories": dict(d["categories"]), "samples": d["samples"]} for p,d in grouped.items()}


def quota_detail(quota, provider):
    details = (quota or {}).get("details") or {}
    value = details.get(provider) if isinstance(details, dict) else None
    if isinstance(value, dict): return json.dumps(value, ensure_ascii=False)[:700]
    return str(value or "").strip()[:700]


def build(run,jobs,logtext,rows,quota,dberror,date):
    oksteps=[]; bad=[]; pending=[]
    for job in jobs:
        for step in job.get("steps",[]):
            state=step.get("conclusion") or step.get("status")
            name=step.get("name") or "Névtelen lépés"
            if state=="success": oksteps.append(name)
            elif state=="failure": bad.append(name)
            elif state in ("queued","in_progress"): pending.append(name)
    pub=any("publikáció" in x.lower() and ("ellenőrzés" in x.lower() or "publikacio" in x.lower()) for x in oksteps)
    mail=any("kiadás e-mailben" in x.lower() for x in oksteps)
    missing_sections=section_health(date,logtext)
    quality_events=parse_quality_gate_events(logtext)
    state="SIKERES" if pub and mail and not missing_sections else ("RÉSZLEGES" if pub and mail and missing_sections else ("FOLYAMATBAN" if pending else "SIKERTELEN"))
    usage_rows = rows if rows else parse_ai_usage_log(logtext)
    usage_source = "adatbázis-telemetria" if rows else ("workflow-napló AI_USAGE sorai (részleges visszaállítás)" if usage_rows else "nem áll rendelkezésre")
    provider_failures = parse_provider_failure_signals(logtext, rows)
    related_workflows = parse_related_diagnostic_workflows(logtext)
    providers=defaultdict(lambda:{"tokens":0,"calls":0,"estimated":0,"unknown":0,"errors":0})
    sections=defaultdict(lambda:{"tokens":0,"calls":0,"estimated":0,"unknown":0})
    for r in usage_rows:
        p=providers[normalize_provider_name(r.get("provider"))]
        s=sections[r.get("section_code") or "unclassified"]
        for bucket in (p,s):
            bucket["calls"]+=1
            if r.get("total_tokens") is None: bucket["unknown"]+=1
            else:
                bucket["tokens"]+=int(r["total_tokens"])
                if r.get("tokens_estimated"): bucket["estimated"]+=1
        if r.get("status")=="provider_error": p["errors"]+=1
    section_provider_usage = aggregate_section_provider_usage(usage_rows)
    provider_attempts = summarize_provider_attempts(parse_provider_attempts(logtext), date)
    quality_statuses = quality_gate_status_by_section(quality_events, date)
    total=sum(x["tokens"] for x in providers.values())
    estimated_total=sum(int(r.get("total_tokens") or 0) for r in usage_rows if r.get("tokens_estimated"))
    aux_from_events=[
        NAMES.get(r.get("section_code"),r.get("section_code") or "Ismeretlen rovat")
        + " – " + str(r.get("operation"))
        for r in usage_rows
        if any(k in (r.get("operation") or "").lower() for k in ("auxiliary","retry","second","repair","regener","fallback","failover","degraded"))
    ]
    aux_from_logs=[x.strip() for x in logtext.splitlines() if any(k in x.lower() for k in ("auxiliary","második generál","másodlagos generál","second generation","retry generation","fallback","failover","degraded"))]
    aux=list(dict.fromkeys(aux_from_events+aux_from_logs))[-10:]
    anomalies=[]
    try:
        hist=db_rows("shard_ai_usage_events",{"select":"edition_date,provider,total_tokens,tokens_estimated","edition_date":"gte."+(datetime.fromisoformat(date).date()-timedelta(days=7)).isoformat()})
        base=defaultdict(lambda:defaultdict(int)); days=defaultdict(set); current=defaultdict(int)
        for r in hist:
            if r.get("edition_date")==date or r.get("total_tokens") is None or r.get("tokens_estimated"): continue
            p=r.get("provider") or "?"; base[p][r["edition_date"]]+=int(r["total_tokens"]); days[p].add(r["edition_date"])
        for r in usage_rows:
            if r.get("total_tokens") is not None and not r.get("tokens_estimated"): current[r.get("provider") or "?"]+=int(r["total_tokens"])
        for p,n in current.items():
            samples=[base[p][d] for d in days[p]]
            if len(samples)>=3 and n>max(1000,2*sum(samples)/len(samples)): anomalies.append(p+" tokenfogyasztása a 7 napos átlagnál legalább kétszer magasabb.")
    except Exception: anomalies.append("A 7 napos összehasonlítás nem érhető el.")
    if any(r.get("status")=="provider_error" for r in rows): anomalies.append("AI-szolgáltatói híváshiba történt.")
    def esc(x): return html.escape(str(x))
    out=['<h2>Futás</h2><p><b>'+state+'</b> · '+date+'</p><p>Publikáció: '+("sikeres" if pub else "nem igazolt")+' · Kiadás e-mailje: '+("SMTP-lépés sikeres" if mail else "nem igazolt")+'</p>']
    if run: out.append('<p>Workflow: '+esc(run.get("conclusion") or run.get("status"))+' · Kezdés: '+esc(run.get("run_started_at","—"))+'</p>')
    out.append(
        f'<h2>AI-fogyasztás</h2><p>Összesen: <b>{format(total, ",")} token</b> · ebből becsült: {format(estimated_total, ",")} token · {sum(x["calls"] for x in providers.values())} mért hívás.</p>'
        f'<p>Adatforrás: {esc(usage_source)}. A naplóból visszaállított érték csak a naplózott válaszokat tartalmazhatja; nem bizonyítja az összes API-próbálkozás teljes fogyasztását.</p>'
        '<table><tr><th>Szolgáltató</th><th>Token</th><th>Hívás</th><th>Hiba</th><th>Kimerült?</th><th>Hátralévő keret</th></tr>'
    )
    for p in ("gemini","cloudflare","groq"):
        x=providers[p]; exhausted=quota.get(p+"_exhausted") if quota else None
        out.append('<tr><td>'+p.title()+'</td><td>'+format(x["tokens"],",")+'</td><td>'+str(x["calls"])+'</td><td>'+str(x["errors"])+'</td><td>'+("igen" if exhausted else "nem jelzett" if exhausted is not None else "ismeretlen")+'</td><td>nem lekérdezhető</td></tr>')
    out.append('</table><p>A szolgáltatói API-k jelenleg nem adnak megbízhatóan lekérdezhető hátralévő napi tokenkeretet; a WatchDog ezért nem becsül maradékot.</p>')
    if related_workflows:
        out.append('<h2>Azonos napi kiegészítő diagnosztikai workflow</h2><p>Ez a publikálás utáni offline AGORA-audit nem hív AI-szolgáltatót és nem fogyaszt AI-kvótát.</p>')
        for item in related_workflows:
            out.append("<p>"+esc(item["name"])+" · run "+esc(item["run_id"])+" · "+esc(item["conclusion"])+"</p>")
    out.append('<h2>Szolgáltatói kvóta- és hibadiagnosztika – okfeltárás</h2>')
    quota_details = (quota or {}).get("details") or {}
    for provider in ("gemini","cloudflare","groq"):
        detail = quota_detail(quota, provider)
        failure = provider_failures.get(provider)
        if detail or failure:
            out.append("<p><b>"+esc(provider.title())+"</b>")
            if detail:
                if provider == "gemini" and quota_details.get("gemini_blocked") and not quota.get("gemini_exhausted"):
                    label = "Rögzített Gemini HTTP 429 korlátozás (nem napi kvóta): "
                else:
                    label = "Rögzített kvótahiba: "
                out.append("<br>"+label+esc(detail))
            if failure:
                categories = ", ".join(esc(k.replace("_"," "))+": "+str(v) for k,v in failure["categories"].items())
                out.append("<br>Naplózott/telemetria-hibajelzések: "+str(failure["count"])+" ("+categories+")")
                for sample in failure["samples"]: out.append("<br><small>"+esc(sample)+"</small>")
            out.append("</p>")
    if not any(quota_detail(quota,p) or provider_failures.get(p) for p in ("gemini","cloudflare","groq")):
        out.append("<p>Nem áll rendelkezésre olyan részletes szolgáltatói hiba, amelyből a keretkimerülés oka bizonyítható lenne.</p>")
    out.append('<h2>Rovatonként</h2><table><tr><th>Rovat</th><th>Token</th><th>Hívás</th><th>Becsült</th><th>Ismeretlen</th></tr>')
    for code,x in sorted(sections.items()):
        out.append('<tr><td>'+esc(NAMES.get(code,code))+'</td><td>'+format(x["tokens"],",")+'</td><td>'+str(x["calls"])+'</td><td>'+str(x["estimated"])+'</td><td>'+str(x["unknown"])+'</td></tr>')
    if not usage_rows: out.append('<tr><td colspan="5">Ehhez a kiadáshoz nem érkezett AI-token mérési adat.</td></tr>')
    out.append('</table><h2>Rovatonkénti provider-fogyasztás</h2><p>A tokenértékek provider és logikai rovat szerint szerepelnek. Az ismeretlen token nem nulla; a hívásszám ettől függetlenül látható.</p><table><tr><th>Rovat</th><th>Gemini token / hívás</th><th>Cloudflare token / hívás</th><th>Groq token / hívás</th><th>Ismeretlen provider</th></tr>')
    provider_sections = active_logical_sections(date)
    provider_sections.extend(code for code in section_provider_usage if code not in provider_sections)
    for code in provider_sections:
        cells = []
        for provider in ("gemini", "cloudflare", "groq"):
            value = section_provider_usage.get(code, {}).get(provider, {})
            cell = format(value.get("tokens", 0), ",") + " / " + str(value.get("calls", 0))
            if value.get("unknown"): cell += " · ismeretlen: " + str(value["unknown"])
            if value.get("estimated"): cell += " · becsült: " + str(value["estimated"])
            if value.get("errors"): cell += " · hiba: " + str(value["errors"])
            cells.append(cell)
        unknown = section_provider_usage.get(code, {}).get("unknown", {})
        unknown_cell = str(unknown.get("calls", 0)) + " hívás"
        if unknown.get("tokens"): unknown_cell += ", " + format(unknown["tokens"], ",") + " token"
        out.append('<tr><td>'+esc(NAMES.get(code,code))+'</td>'+''.join('<td>'+esc(cell)+'</td>' for cell in cells)+'<td>'+esc(unknown_cell)+'</td></tr>')
    out.append('</table><h2>Minőségkapu-állapot rovatonként</h2><table><tr><th>Rovat</th><th>Állapot</th><th>Kapuesemény</th></tr>')
    status_labels = {"passed":"ÁTMENETT","failed":"ELBUKOTT","unknown":"NEM MÉRHETŐ","not_run":"NEM FUTOTT"}
    for item in quality_statuses:
        out.append('<tr><td>'+esc(NAMES.get(item["section_code"],item["section_code"]))+'</td><td>'+status_labels.get(item["status"],"NEM MÉRHETŐ")+'</td><td>'+str(item["checks"])+'</td></tr>')
    out.append('</table><h2>Provider-failover és szerkesztői körök rovatonként</h2><table><tr><th>Rovat</th><th>Generálási kör</th><th>Használt provider</th><th>Tartalék útvonal</th></tr>')
    provider_labels = {"gemini_primary":"Gemini elsődleges","gemini_secondary":"Gemini tartalék","cloudflare":"Cloudflare","groq":"Groq"}
    for item in provider_attempts:
        rounds = ", ".join(str(value) for value in item["rounds"]) if item["rounds"] else "nem indult"
        providers_used = ", ".join(provider_labels.get(value,value) for value in item["providers"]) if item["providers"] else "nem mérhető"
        fallback_used = ", ".join(provider_labels.get(value,value) for value in item["fallback"]) if item["fallback"] else ("nem volt" if item["attempts"] else "nem mérhető")
        out.append('<tr><td>'+esc(NAMES.get(item["section_code"],item["section_code"]))+'</td><td>'+esc(rounds)+'</td><td>'+esc(providers_used)+'</td><td>'+esc(fallback_used)+'</td></tr>')
    out.append('</table><h2>Minőségi kapuk – rovatonként, ellenőrzésenként</h2>')
    if quality_events:
        out.append('<p>Minden sor a ténylegesen lefutott ellenőrzés eredménye. A „nem mérhető” jelölés nem számít sikeresnek.</p>')
        for event in quality_events:
            section=NAMES.get(event.get("section_code"),event.get("section_code") or "Ismeretlen rovat")
            gate=esc(event.get("gate_name") or "Névtelen minőségkapu")
            attempt=event.get("attempt",1)
            status=event.get("status")
            badge={"passed":"<b style='color:#16803c'>ÁTMENETT</b>","failed":"<b style='color:#b42318'>ELBUKOTT</b>","unknown":"<b style='color:#9a6700'>NEM MÉRHETŐ</b>"}.get(status,"<b>NEM MÉRHETŐ</b>")
            out.append('<p><b>'+esc(section)+'</b> · '+gate+' · '+str(attempt)+'. ellenőrzés · '+badge+'</p><ul>')
            for key,value in (event.get("checks") or {}).items():
                raw_key=str(key)
                label=QUALITY_LABELS.get(raw_key)
                if not label and raw_key.startswith("hungary_"):
                    label="Magyar AGORA – "+QUALITY_LABELS.get(raw_key[len("hungary_"):],raw_key[len("hungary_"):].replace("_"," "))
                if not label and raw_key.startswith("international_"):
                    label="Nemzetközi AGORA – "+QUALITY_LABELS.get(raw_key[len("international_"):],raw_key[len("international_"):].replace("_"," "))
                if not label: label=raw_key.replace("_"," ")
                label=esc(label)
                mark="✓ Átment" if value is True else ("✗ Elbukott" if value is False else "— Nem mérhető")
                out.append('<li>'+label+': '+mark+'</li>')
                detail=(event.get("details") or {}).get(raw_key)
                if detail: out.append('<li style="margin-left:18px;color:#8b2c2c">'+esc(detail)+'</li>')
            reason=event.get("reason")
            if reason: out.append('<li><b>Indok:</b> '+esc(reason)+'</li>')
            out.append('</ul>')
    else:
        out.append('<p>A futás naplójában nem található strukturált minőségkapu-eredmény. Ez nem jelenti azt, hogy a rovatok átmentek; az eredmény nem áll rendelkezésre.</p>')
    out.append('<h2>Másodlagos generálás és minőség</h2>')
    out.append('<p>A két generálási kör összehasonlítható minőségi pontszáma nincs egységesen eltárolva, ezért minőségromlást nem állítunk mérés nélkül.</p>')
    out.append('<ul>'+("".join('<li>'+esc(x[-300:])+'</li>' for x in aux) if aux else '<li>Másodlagos generálás nem volt egyértelműen azonosítható a naplóban.</li>')+'</ul>')
    diagnostic_failures = [
        line.strip()[-900:] for line in logtext.splitlines()
        if any(marker in line.casefold() for marker in (
            "minőségellenőrzése javítást kért", "tételes elutasítás:",
            "szerkezeti ellenőrzés blokkolta", "kérdésgenerálási próbálkozás után",
            "qualitygateerror:", "qualitygateerror",
        ))
    ]
    if diagnostic_failures:
        out.append('<h2>Rovatgenerálási és minőségkapu-hibák – konkrét naplóokok</h2><ul>')
        for detail in list(dict.fromkeys(diagnostic_failures))[-12:]:
            out.append('<li>'+esc(detail)+'</li>')
        out.append('</ul>')
    out.append('<h2>Rovatok állapota</h2>')
    if missing_sections:
        out.append('<p><b>Nem elkészült / hiányos rovatok:</b> '+esc(", ".join(NAMES.get(x,x) for x in missing_sections))+'</p>')
    else:
        out.append('<p>A publikációs napló és az adatbázis alapján nem azonosítható hiányos rovat.</p>')
    out.append('<h2>Futási lépések</h2><p>Sikeres: '+str(len(oksteps))+' · Hibás: '+str(len(bad))+' · Folyamatban: '+str(len(pending))+'</p>')
    if bad: out.append('<ul>'+''.join('<li>'+esc(x)+'</li>' for x in bad[-12:])+'</ul>')
    if not run: out.append('<p>A mai napi kiadási workflow nem található.</p>')
    archive_ok=any("archívum" in x.lower() and "titkos" in x.lower() for x in oksteps)
    artifact_ok=any("tartalek-adattar megorzese" in x.lower() or "tartalék-adattár megőrzése" in x.lower() for x in oksteps)
    out.append('<h2>Infrastruktúra és kézbesítés</h2><p>Supabase adatlekérés: '+("sikeres" if not dberror else "nem teljes")+'. Titkosított archívum: '+("workflow-lépés sikeres" if archive_ok else "nem igazolt")+'. Archívum feltöltése: '+("sikeres" if artifact_ok else "nem igazolt")+'. Kiadási e-mail: '+("SMTP-lépés sikeres" if mail else "nem igazolt")+'. A sikeres SMTP-átvétel nem bizonyít postaládába érkezést.</p>')
    if dberror: out.append('<p>'+esc(dberror)+'</p>')
    if quota:
        out.append('<p>Kimerült keretek: '+esc(", ".join(p for p in ("gemini","cloudflare","groq") if quota.get(p+"_exhausted")) or "egyik sem jelzett kimerülést")+'</p>')
        quota_details = quota.get("details") or {}
        if quota_details.get("gemini_blocked") and not quota.get("gemini_exhausted"):
            out.append('<p>Gemini állapot: HTTP 429 miatt letiltva a mai kiadásban; ez nem bizonyított napi kvótakimerülés. '+esc(quota_details.get("gemini") or "")+'</p>')
    out.append('<h2>7 napos eltérésfigyelés</h2><ul>'+("".join('<li>'+esc(x)+'</li>' for x in anomalies) if anomalies else '<li>Nem észleltünk kiugró eltérést a rendelkezésre álló adatokban.</li>')+'</ul>')
    body='<!doctype html><html lang="hu"><meta charset="utf-8"><body style="font-family:Arial,sans-serif;color:#243044;background:#f3f5f7"><main style="max-width:820px;margin:20px auto;background:white;padding:28px"><header style="border-bottom:3px solid #263b55"><small>WORLD SHARDS · NAPI ÜZEMELTETÉSI JELENTÉS</small><h1>WatchDog</h1><p>'+date+'</p></header>'+''.join(out)+'<footer style="border-top:1px solid #ddd;padding-top:12px;color:#778;font-size:12px">Automatikus jelentés. Nem mérhető adatot nem helyettesítünk becsléssel.</footer></main></body></html>'
    return state,"WORLD SHARDS WatchDog "+date+" "+state,body

def send(subject,plain,body):
    sender=os.environ.get("MAIL_USERNAME",""); password=os.environ.get("MAIL_PASSWORD",""); recipient=os.environ.get("NOTIFY_EMAIL","")
    if not all((sender,password,recipient)): raise RuntimeError("Hiányzó WatchDog SMTP-beállítás.")
    msg=EmailMessage(); msg["Subject"]=subject; msg["From"]=sender; msg["To"]=recipient
    msg.set_content(plain); msg.add_alternative(body,subtype="html")
    errors=[]
    for mode in ("ssl","starttls"):
        try:
            if mode=="ssl":
                with smtplib.SMTP_SSL("smtp.gmail.com",465,timeout=25) as smtp: smtp.login(sender,password); smtp.send_message(msg)
            else:
                with smtplib.SMTP("smtp.gmail.com",587,timeout=25) as smtp: smtp.ehlo(); smtp.starttls(); smtp.ehlo(); smtp.login(sender,password); smtp.send_message(msg)
            print("WATCHDOG_REPORT_SMTP_ACCEPTED "+mode); return
        except Exception as e: errors.append(mode+":"+type(e).__name__)
    raise RuntimeError("WatchDog e-mailküldés sikertelen: "+";".join(errors))

def write_delivery_receipt(date, receipt_path="watchdog-report-receipt.txt", output_path=None, receipt_key="scheduled"):
    """Persist SMTP acceptance with a per-run idempotency key and valid GitHub outputs."""
    receipt_name = "world-shards-watchdog-sent-" + str(date) + "-" + str(receipt_key)
    with open(receipt_path, "w", encoding="utf-8") as receipt:
        receipt.write(date + "\n")
        receipt.write(str(receipt_key) + "\n")
    output_path = output_path if output_path is not None else os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write("sent=true\n")
            handle.write("date=" + date + "\n")
            handle.write("receipt_key=" + str(receipt_key) + "\n")
            handle.write("receipt_name=" + receipt_name + "\n")

def main():  # Keep the integration smoke-test path explicit and auditable.
    test_mode=os.environ.get("WATCHDOG_TEST_MODE","false").lower()=="true"
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    run=find_run()
    date=(datetime.fromisoformat((run.get("run_started_at") or run.get("created_at")).replace("Z","+00:00")).astimezone(TZ).date().isoformat() if run else datetime.now(TZ).date().isoformat())
    if event_name in ("workflow_run", "repository_dispatch") and not watchdog_report_allowed(
        event_name, "", datetime.now(TZ), os.environ.get("GITHUB_EVENT_ACTION", "")
    ):
        print("A napi workflow befejeződött, de a 06:05-ös helyi határidő még nem telt le; a jelentést az időzített WatchDog készíti el.")
        return
    if event_name == "workflow_dispatch" and not test_mode:
        print("Kézi indítás csak TESZT módban engedélyezett; éles jelentés kizárólag az időzített WatchDogból küldhető.")
        return
    recovery_dispatched = False
    recovery_error_text = ""
    needs_recovery = (
        run is None
        or (
            run.get("event") == "schedule"
            and run.get("status") == "completed"
            and run.get("conclusion") in ("failure", "cancelled", "timed_out", "startup_failure")
        )
    ) if run else True
    if not test_mode and event_name in ("schedule", "repository_dispatch") and needs_recovery and not has_report_receipt(date):
        try:
            recovery_dispatched = dispatch_daily_recovery(date)
            if recovery_dispatched:
                # The API accepts the dispatch before the Actions run is necessarily visible.
                run = find_run() or run
        except Exception as recovery_error:
            print("WATCHDOG_DAILY_RECOVERY_DISPATCH_FAILED " + type(recovery_error).__name__ + ": " + str(recovery_error)[:300])
            recovery_error_text = type(recovery_error).__name__ + ": " + str(recovery_error)[:300]
    receipt_key = (
        str(run.get("id")) if event_name == "workflow_run" and run
        else "scheduled"
    )
    if not test_mode and has_report_receipt(date, receipt_key):
        print("Ehhez a napi WatchDog-eseményhez már létezik tartós kézbesítési nyugta; ismétlés kihagyva.")
        return
    # Report the latest run as it actually stands; a missing run triggers a bounded same-day recovery request.
    jobs=run_jobs(run)
    logtext=logs_for(jobs) if jobs else ""
    related_logs=related_diagnostic_workflow_logs(date)
    if related_logs: logtext += "\n" + related_logs
    rows,quota,error=telemetry(run,date)
    state,plain,body=build(run,jobs,logtext,rows,quota,error,date)
    if recovery_error_text:
        note = "WatchDog-helyreállítás: a napi workflow újraindítása nem sikerült: " + recovery_error_text
        plain += "\n\n" + note
        body = body.replace("</body>", "<p><b>" + html.escape(note) + "</b></p></body>")
    elif recovery_dispatched:
        note = "WatchDog-helyreállítás: GitHub elfogadta a mai napi workflow újraindítási kérését. A tényleges indulást a következő Actions-futás igazolja."
        plain += "\n\n" + note
        body = body.replace("</body>", "<p><b>" + html.escape(note) + "</b></p></body>")
    subject="WORLD SHARDS – WatchDog – "+date+" – "+state
    if test_mode:
        subject="[TESZT] "+subject
        plain="[TESZTÜZENET – a WatchDog e-mailküldésének ellenőrzése]\n\n"+plain
        body=body.replace("<h1>WatchDog</h1>", '<h1>WatchDog</h1><p style="font-weight:bold;color:#b45309">TESZTÜZENET – a WatchDog e-mailküldésének ellenőrzése</p>')
    send(subject,plain,body)
    if test_mode:
        print("WatchDog tesztlevél elküldve; napi kézbesítési nyugta nem készült.")
        return
    write_delivery_receipt(date, receipt_key=receipt_key)

if __name__=="__main__": main()
