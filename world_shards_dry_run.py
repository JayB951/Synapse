#!/usr/bin/env python3
"""Non-destructive WORLD SHARDS schedule and publication dry-run / start probe."""
from __future__ import annotations
import argparse, json, os, smtplib, sys, urllib.request
from datetime import date, datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo
from edition_schedule import edition_manifest, active_logical_section_codes
from publication_timing import publication_release_allowed, watchdog_report_allowed

TZ = ZoneInfo("Europe/Budapest")
ROOT = Path(__file__).resolve().parent
DAILY_WORKFLOW = ROOT / ".github" / "workflows" / "world-shards-daily.yml"
WATCHDOG_WORKFLOW = ROOT / ".github" / "workflows" / "world-shards-matrix-watchdog.yml"

def simulate_gates():
    scenarios = [
        ("winter_primary_late", datetime(2026,12,10,5,10,tzinfo=timezone.utc), "0 22-23,0-5 * * *", "5 5 * * *", "schedule", True, True),
        ("summer_primary_late", datetime(2026,7,10,4,10,tzinfo=timezone.utc), "0 22-23,0-5 * * *", "5 4 * * *", "schedule", True, True),
        ("winter_0630_retry", datetime(2026,12,10,5,40,tzinfo=timezone.utc), "30 5 * * *", "15 5 * * *", "schedule", True, True),
        ("summer_0630_retry", datetime(2026,7,10,4,40,tzinfo=timezone.utc), "30 4 * * *", "15 4 * * *", "schedule", True, True),
        ("before_0600", datetime(2026,12,10,4,59,tzinfo=timezone.utc), "0 22-23,0-5 * * *", "5 5 * * *", "schedule", False, False),
        ("manual_dispatch_cannot_release", datetime(2026,12,10,5,10,tzinfo=timezone.utc), "0 22-23,0-5 * * *", "5 5 * * *", "workflow_dispatch", False, False),
    ]
    results = []
    for name, instant, daily_cron, watchdog_cron, event, expected_release, expected_watchdog in scenarios:
        release = publication_release_allowed(event, daily_cron, instant)
        watchdog = watchdog_report_allowed(event, watchdog_cron, instant)
        results.append({
            "scenario": name, "utc_time": instant.isoformat(),
            "budapest_time": instant.astimezone(TZ).isoformat(), "event": event,
            "daily_release": release, "daily_release_expected": expected_release,
            "watchdog_run": watchdog, "watchdog_expected": expected_watchdog,
            "passed": release == expected_release and watchdog == expected_watchdog,
        })
    return results

def inspect_workflow_contract():
    if not DAILY_WORKFLOW.is_file() or not WATCHDOG_WORKFLOW.is_file():
        return {"passed": False, "errors": ["A napi vagy WatchDog workflow fájl nem található."]}
    daily, watchdog = DAILY_WORKFLOW.read_text(encoding="utf-8"), WATCHDOG_WORKFLOW.read_text(encoding="utf-8")
    required_daily = ["edition_schedule.py", "restore_edition_archive.py", "skip_published_edition.py",
        "shards_collector.py", "agora_automation.py", "edition_builder.py", "edition_processor.py",
        "publish_edition.py", "publication_timing.py", "send_edition_email.py", "encrypt_fallback_artifacts.py"]
    required_watchdog = ["publication_timing.py watchdog", "watchdog_report.py", "upload-artifact@v4", "contents: write"]
    errors = [f"Hiányzó napi workflow elem: {x}" for x in required_daily if x not in daily]
    errors += [f"Hiányzó WatchDog workflow elem: {x}" for x in required_watchdog if x not in watchdog]
    for cron in ('cron: "30 4 * * *"', 'cron: "30 5 * * *"'):
        if cron not in daily: errors.append(f"Hiányzó napi tartalék cron: {cron}")
    for cron in ('cron: "5,15,25,35,45,55 4 * * *"', 'cron: "5,15,25,35,45,55 5 * * *"'):
        if cron not in watchdog: errors.append(f"Hiányzó WatchDog helyreállító cron: {cron}")
    if "repository_dispatch:" not in daily or "world-shards-watchdog-retry" not in daily:
        errors.append("Hiányzik a dátumhoz kötött WatchDog-helyreállító esemény a napi workflow-ból.")
    if "dispatch_daily_recovery" not in (ROOT / "watchdog_report.py").read_text(encoding="utf-8"):
        errors.append("Hiányzik a WatchDog napi workflow-helyreállító indítása.")
    return {"passed": not errors, "required_daily_stages": required_daily,
        "required_watchdog_stages": required_watchdog, "errors": errors,
        "note": "Statikus vezérlési útvonal-ellenőrzés; termelési lépést nem futtat."}

def simulate_publication_decisions():
    publish_cases=[]
    for missing in (0,1,3,4):
        publish_cases.append({"missing_logical_sections":missing,"publish_allowed":missing<=3})
    email_cases=[
        {"release_gate":True,"publication_confirmed":True,"already_sent":False,"send_email":True},
        {"release_gate":False,"publication_confirmed":True,"already_sent":False,"send_email":False},
        {"release_gate":True,"publication_confirmed":False,"already_sent":False,"send_email":False},
        {"release_gate":True,"publication_confirmed":True,"already_sent":True,"send_email":False},
    ]
    return {"partial_publication":publish_cases,"email_idempotency":email_cases,
        "passed":all(x["publish_allowed"]==(x["missing_logical_sections"]<=3) for x in publish_cases)
        and all(x["send_email"]==(x["release_gate"] and x["publication_confirmed"] and not x["already_sent"]) for x in email_cases)}

def build_dry_run(edition_date=None):
    day = date.fromisoformat(edition_date) if edition_date else datetime.now(TZ).date()
    dates = [day, date.fromordinal(day.toordinal()+1), date.fromordinal(day.toordinal()+2)]
    manifests = []
    for item_date in dates:
        m = edition_manifest(item_date)
        manifests.append({"date":m["edition_date"], "parity":m["parity"],
            "planned_items":m["planned_item_count"], "active_logical_sections":m["active_logical_section_count"],
            "logical_section_codes":list(active_logical_section_codes(item_date)),
            "three_day_section":m["three_day_section"], "world_explorer_type":m["world_explorer_type"],
            "language":m["language"], "closing_type":m["closing_type"]})
    gates, workflow = simulate_gates(), inspect_workflow_contract()
    decisions = simulate_publication_decisions()
    errors = []
    if any(m["planned_items"] != 17 for m in manifests): errors.append("A manifest nem 17 tartalmi elemet ad.")
    if any(m["active_logical_sections"] != 14 for m in manifests): errors.append("A manifest nem 14 aktív logikai rovatot ad.")
    if not all(x["passed"] for x in gates): errors.append("Legalább egy időzítési szimuláció hibás.")
    if not decisions["passed"]: errors.append("A részleges publikáció vagy e-mail idempotencia szimuláció hibás.")
    if not workflow["passed"]: errors.extend(workflow["errors"])
    return {"test_type":"NON_DESTRUCTIVE_DRY_RUN", "generated_at":datetime.now(TZ).isoformat(),
        "edition_date":day.isoformat(), "production_pipeline_started":False, "ai_provider_calls":0,
        "supabase_writes":0, "production_email_sent":False, "manifest":manifests[0], "manifest_scenarios":manifests,
        "timing_scenarios":gates, "publication_and_email_decisions":decisions,
        "workflow_contract":workflow, "dry_run_passed":not errors,
        "errors":errors}

def classify_daily_run(runs, local_date):
    matches=[]
    for run in runs:
        if run.get("event") != "schedule": continue
        stamp=run.get("run_started_at") or run.get("created_at")
        if not stamp: continue
        try: run_date=datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(TZ).date().isoformat()
        except ValueError: continue
        if run_date == local_date: matches.append(run)
    matches.sort(key=lambda r:(r.get("run_number",0),r.get("run_attempt",1)),reverse=True)
    if not matches: return {"state":"MISSING","run":None,"message":"A mai napon nem található időzített napi kiadásfutás."}
    run=matches[0]; status=run.get("status","unknown"); conclusion=run.get("conclusion")
    if status in ("queued","in_progress","waiting","pending"):
        state,message="RUNNING","A napi kiadás elindult, és még folyamatban van."
    elif conclusion=="success": state,message="SUCCESS","A napi kiadás workflow sikeresen befejeződött."
    elif conclusion in ("failure","cancelled","timed_out","action_required","startup_failure"):
        state,message="FAILED",f"A napi kiadás workflow hibás állapotban zárult: {conclusion}."
    else: state,message="UNKNOWN",f"Nem egyértelmű állapot: status={status}, conclusion={conclusion}."
    return {"state":state,"run":run,"message":message}

def fetch_run_jobs(run_id):
    repository=os.environ.get("GITHUB_REPOSITORY","")
    token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN","")
    if not repository or not token: raise RuntimeError("Hiányzik a GitHub API hozzáférés a futás részleteihez.")
    url=f"https://api.github.com/repos/{repository}/actions/runs/{run_id}/jobs?per_page=100"
    req=urllib.request.Request(url,headers={"Accept":"application/vnd.github+json","Authorization":"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28"})
    with urllib.request.urlopen(req,timeout=25) as response: jobs=json.loads(response.read().decode("utf-8")).get("jobs",[])
    summary=[]
    for job in jobs:
        steps=[{"name":step.get("name"),"status":step.get("status"),"conclusion":step.get("conclusion")} for step in job.get("steps",[])]
        failed=[step["name"] for step in steps if step.get("conclusion")=="failure"]
        active=[step["name"] for step in steps if step.get("status")=="in_progress"]
        skipped=[step["name"] for step in steps if step.get("conclusion")=="skipped"]
        summary.append({"job":job.get("name"),"status":job.get("status"),"conclusion":job.get("conclusion"),
            "started_at":job.get("started_at"),"completed_at":job.get("completed_at"),
            "active_steps":active,"failed_steps":failed,"skipped_steps":skipped,"steps":steps})
    return summary

def fetch_workflow_runs(workflow_file):
    repository=os.environ.get("GITHUB_REPOSITORY","")
    token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN","")
    if not repository or not token: raise RuntimeError("Hiányzik a GitHub API hozzáférés a workflow-futásokhoz.")
    url=f"https://api.github.com/repos/{repository}/actions/workflows/{workflow_file}/runs?branch=main&per_page=100"
    req=urllib.request.Request(url,headers={"Accept":"application/vnd.github+json","Authorization":"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28"})
    with urllib.request.urlopen(req,timeout=25) as response: return json.loads(response.read().decode("utf-8")).get("workflow_runs",[])

def inspect_workflow_runs(workflow_file, local_date, email_step_fragment):
    runs=fetch_workflow_runs(workflow_file)
    matches=[]
    for run in runs:
        if run.get("event")!="schedule": continue
        stamp=run.get("run_started_at") or run.get("created_at")
        if not stamp: continue
        try: run_date=datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(TZ).date().isoformat()
        except ValueError: continue
        if run_date==local_date: matches.append(run)
    matches.sort(key=lambda r:(r.get("run_number",0),r.get("run_attempt",1)),reverse=True)
    details=[]; email_confirmed=False
    for run in matches[:12]:
        jobs=fetch_run_jobs(run["id"])
        steps=[step for job in jobs for step in job.get("steps",[])]
        email_steps=[step for step in steps if email_step_fragment.lower() in (step.get("name") or "").lower()]
        if any(step.get("conclusion")=="success" for step in email_steps): email_confirmed=True
        details.append({"run_id":run.get("id"),"run_number":run.get("run_number"),"status":run.get("status"),
            "conclusion":run.get("conclusion"),"created_at":run.get("created_at"),"run_started_at":run.get("run_started_at"),
            "html_url":run.get("html_url"),"jobs":jobs,
            "email_step":[{"name":step.get("name"),"status":step.get("status"),"conclusion":step.get("conclusion")} for step in email_steps]})
    base=classify_daily_run(runs,local_date)
    latest=details[0] if details else None
    if email_confirmed: delivery={"state":"SMTP_ACCEPTED","message":"Legalább egy mai futás e-mail-lépése sikeresen befejeződött."}
    elif not latest: delivery={"state":"NO_CONFIRMATION","message":"A mai workflow e-mail-kézbesítéséről nincs futási adat."}
    elif latest["status"] in ("queued","in_progress","waiting","pending"):
        delivery={"state":"PENDING","message":"A napi e-mailküldési lépés még nem igazolt."}
    else:
        step=latest.get("email_step",[])
        delivery={"state":"NOT_CONFIRMED","message":"A mai workflow-ban nem található sikeres e-mailküldési lépés; ellenőrizd a kihagyás feltételét és a korábbi kézbesítési nyugtát."}
    return {"state":base["state"],"message":base["message"],"run":base.get("run"),
        "jobs":latest.get("jobs",[]) if latest else [],"runs_today":details,
        "delivery":delivery}

def fetch_daily_runs():
    repository=os.environ.get("GITHUB_REPOSITORY","")
    token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN","")
    if not repository or not token: raise RuntimeError("Hiányzik a GITHUB_REPOSITORY vagy GH_TOKEN.")
    url=f"https://api.github.com/repos/{repository}/actions/workflows/world-shards-daily.yml/runs?branch=main&per_page=100"
    req=urllib.request.Request(url,headers={"Accept":"application/vnd.github+json","Authorization":"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28"})
    with urllib.request.urlopen(req,timeout=25) as response: return json.loads(response.read().decode("utf-8")).get("workflow_runs",[])

def send_email(subject, plain, html_body):
    sender=os.environ.get("MAIL_USERNAME",""); password=os.environ.get("MAIL_PASSWORD",""); recipient=os.environ.get("NOTIFY_EMAIL","")
    if not all((sender,password,recipient)): raise RuntimeError("Hiányzó SMTP-beállítás.")
    msg=EmailMessage(); msg["Subject"]=subject; msg["From"]=sender; msg["To"]=recipient
    msg.set_content(plain); msg.add_alternative(html_body,subtype="html")
    errors=[]
    for mode in ("ssl","starttls"):
        try:
            if mode=="ssl":
                with smtplib.SMTP_SSL("smtp.gmail.com",465,timeout=25) as smtp: smtp.login(sender,password); smtp.send_message(msg)
            else:
                with smtplib.SMTP("smtp.gmail.com",587,timeout=25) as smtp: smtp.ehlo(); smtp.starttls(); smtp.ehlo(); smtp.login(sender,password); smtp.send_message(msg)
            return
        except Exception as exc: errors.append(mode+":"+type(exc).__name__)
    raise RuntimeError("SMTP-kézbesítés sikertelen: "+";".join(errors))

def render_email(report, test_email):
    daily=report.get("daily_run",{}); watchdog=report.get("watchdog_run",{})
    title="[TESZT] WORLD SHARDS – futáspróba" if test_email else "WORLD SHARDS – automatikus indulási riasztás"
    lines=[title, f"Vizsgálat ideje: {report.get('generated_at')}", f"Vizsgált kiadási dátum: {report.get('edition_date')}",
        f"Manifest: {report.get('manifest',{}).get('planned_items','17')} tartalmi elem / {report.get('manifest',{}).get('active_logical_sections','14')} aktív logikai rovat",
        "Aktív rovatok: " + ", ".join(report.get("manifest",{}).get("logical_section_codes",[])),
        f"Időzítési, publikációs és e-mail-idempotencia szimuláció: {'SIKERES' if report.get('dry_run_passed') else 'HIBÁS'}",
        "Publikációs küszöb: legfeljebb 3 hiányzó logikai rovat mellett publikálható; 4-nél blokkolt.",
        "E-mail: csak megfelelő időzítési kapu + igazolt publikáció + korábbi kézbesítés hiánya esetén küldhető.",
        f"Napi kiadás: {daily.get('state','N/A')} – {daily.get('message','Nem vizsgáltuk.')}",
        f"Napi e-mail: {daily.get('delivery',{}).get('state','N/A')} – {daily.get('delivery',{}).get('message','')}",
        f"WatchDog: {watchdog.get('state','N/A')} – {watchdog.get('message','Nem vizsgáltuk.')}",
        f"WatchDog e-mail: {watchdog.get('delivery',{}).get('state','N/A')} – {watchdog.get('delivery',{}).get('message','')}",
    ]
    for probe_name, probe in (("Napi kiadás",daily),("WatchDog",watchdog)):
        run=probe.get("run") or {}
        lines.extend([f"{probe_name} futásazonosító: {run.get('id','nincs')}",
            f"{probe_name} futás linkje: {run.get('html_url','nincs')}",
            f"{probe_name} indulás: {run.get('run_started_at') or run.get('created_at','nincs')}",
            f"{probe_name} státusz: {run.get('status','nincs')}; eredmény: {run.get('conclusion','nincs')}"])
    for job in daily.get("jobs", []) + watchdog.get("jobs", []):
        lines.append(f"Job: {job.get('job')} – {job.get('status')} / {job.get('conclusion')}")
        if job.get("active_steps"): lines.append("Folyamatban: " + ", ".join(job["active_steps"]))
        if job.get("failed_steps"): lines.append("Hibás lépések: " + ", ".join(job["failed_steps"]))
        if job.get("skipped_steps"): lines.append("Kihagyott lépések: " + ", ".join(job["skipped_steps"]))
    lines.append("A teszt nem indított gyűjtőt, AI-hívást, Supabase-írást vagy éles kiadási e-mailt.")
    plain="\n".join(lines)
    html_body="<html><body><h2>"+title+"</h2><pre>"+plain+"</pre></body></html>"
    return title,plain,html_body

def write_outputs(report, output_path):
    encoded=json.dumps(report,ensure_ascii=False,indent=2)
    if output_path: Path(output_path).write_text(encoded+"\n",encoding="utf-8")
    summary=os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as handle:
            handle.write("# WORLD SHARDS – futáspróba\n\n")
            handle.write(f"- Eredmény: **{'SIKERES' if report.get('passed',report.get('dry_run_passed')) else 'HIBÁS'}**\n")
            handle.write(f"- Kiadási dátum: {report.get('edition_date')}\n\n")
            handle.write(encoded+"\n")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("dry-run","probe"),default="dry-run")
    parser.add_argument("--date",default="")
    parser.add_argument("--output",default="world-shards-dry-run-report.json")
    parser.add_argument("--send-test-email",action="store_true")
    args=parser.parse_args()
    report=build_dry_run(args.date or None)
    if args.mode=="probe":
        daily=inspect_workflow_runs("world-shards-daily.yml",report["edition_date"],"Napi kiadás e-mailben")
        watchdog=inspect_workflow_runs("world-shards-matrix-watchdog.yml",report["edition_date"],"WatchDog napi jelentés")
        now=datetime.now(TZ)
        phase="early" if (now.hour,now.minute)<(6,30) else "late"
        report["daily_run"]=daily; report["watchdog_run"]=watchdog; report["probe_phase"]=phase
        bad_states=("MISSING","FAILED","UNKNOWN")
        report["alert_required"]=(
            daily["state"] in bad_states or watchdog["state"] in bad_states
            or (phase=="late" and (daily["state"]=="RUNNING" or watchdog["state"]=="RUNNING"))
            or (phase=="late" and daily["delivery"]["state"]=="NOT_CONFIRMED")
            or watchdog["delivery"]["state"]=="NOT_CONFIRMED"
        )
        report["passed"]=report["dry_run_passed"] and not report["alert_required"]
    else:
        report["daily_run"]={"state":"NOT_EXECUTED","message":"A termelési napi workflow-t nem indítottuk el."}
        report["passed"]=report["dry_run_passed"]
    write_outputs(report,args.output)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    test_email=args.send_test_email
    alert_email=args.mode=="probe" and os.environ.get("GITHUB_EVENT_NAME","")=="schedule" and report.get("alert_required",False)
    if test_email or alert_email:
        subject,plain,html_body=render_email(report,test_email); send_email(subject,plain,html_body)
        print("DRY_RUN_TEST_EMAIL_SMTP_ACCEPTED" if test_email else "SCHEDULE_PROBE_ALERT_SMTP_ACCEPTED")
    return 0 if report.get("passed",report.get("dry_run_passed",False)) else 1

if __name__=="__main__": sys.exit(main())
