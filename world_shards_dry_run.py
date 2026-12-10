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
    required_watchdog = ["publication_timing.py watchdog", "watchdog_report.py", "upload-artifact@v4"]
    errors = [f"Hiányzó napi workflow elem: {x}" for x in required_daily if x not in daily]
    errors += [f"Hiányzó WatchDog workflow elem: {x}" for x in required_watchdog if x not in watchdog]
    for cron in ('cron: "30 4 * * *"', 'cron: "30 5 * * *"'):
        if cron not in daily: errors.append(f"Hiányzó napi tartalék cron: {cron}")
    for cron in ('cron: "15 4 * * *"', 'cron: "15 5 * * *"'):
        if cron not in watchdog: errors.append(f"Hiányzó WatchDog tartalék cron: {cron}")
    return {"passed": not errors, "required_daily_stages": required_daily,
        "required_watchdog_stages": required_watchdog, "errors": errors,
        "note": "Statikus vezérlési útvonal-ellenőrzés; termelési lépést nem futtat."}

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
    errors = []
    if any(m["planned_items"] != 17 for m in manifests): errors.append("A manifest nem 17 tartalmi elemet ad.")
    if any(m["active_logical_sections"] != 14 for m in manifests): errors.append("A manifest nem 14 aktív logikai rovatot ad.")
    if not all(x["passed"] for x in gates): errors.append("Legalább egy időzítési szimuláció hibás.")
    if not workflow["passed"]: errors.extend(workflow["errors"])
    return {"test_type":"NON_DESTRUCTIVE_DRY_RUN", "generated_at":datetime.now(TZ).isoformat(),
        "edition_date":day.isoformat(), "production_pipeline_started":False, "ai_provider_calls":0,
        "supabase_writes":0, "production_email_sent":False, "manifest":manifests[0], "manifest_scenarios":manifests,
        "timing_scenarios":gates, "workflow_contract":workflow, "dry_run_passed":not errors,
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
    probe=report.get("daily_run",{}); run=probe.get("run") or {}
    title="[TESZT] WORLD SHARDS – futáspróba" if test_email else "WORLD SHARDS – automatikus indulási riasztás"
    lines=[title, f"Vizsgálat ideje: {report.get('generated_at')}", f"Vizsgált kiadási dátum: {report.get('edition_date')}",
        f"Manifest: {report.get('manifest',{}).get('planned_items','17')} tartalmi elem / {report.get('manifest',{}).get('active_logical_sections','14')} aktív logikai rovat",
        f"Időzítési és workflow-szimuláció: {'SIKERES' if report.get('dry_run_passed') else 'HIBÁS'}",
        f"Valódi napi workflow: {probe.get('state','N/A')} – {probe.get('message','Nem vizsgáltuk.')}",
        f"Futásazonosító: {run.get('id','nincs')}", f"Futás linkje: {run.get('html_url','nincs')}",
        f"Indulás: {run.get('run_started_at') or run.get('created_at','nincs')}",
        f"Workflow státusz: {run.get('status','nincs')}; eredmény: {run.get('conclusion','nincs')}",
    ]
    for job in probe.get("jobs", []):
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
        status=classify_daily_run(fetch_daily_runs(),report["edition_date"])
        if status.get("run") and status["run"].get("id"):
            status["jobs"]=fetch_run_jobs(status["run"]["id"])
        else:
            status["jobs"]=[]
        now=datetime.now(TZ)
        phase="early" if (now.hour,now.minute)<(6,30) else "late"
        report["daily_run"]=status; report["probe_phase"]=phase
        report["alert_required"]=status["state"] in ("MISSING","FAILED","UNKNOWN") or (phase=="late" and status["state"]=="RUNNING")
        report["passed"]=report["dry_run_passed"] and not report["alert_required"]
    else:
        report["daily_run"]={"state":"NOT_EXECUTED","message":"A termelési napi workflow-t nem indítottuk el."}
        report["passed"]=report["dry_run_passed"]
    write_outputs(report,args.output)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    test_email=args.send_test_email
    alert_email=args.mode=="probe" and report.get("alert_required",False)
    if test_email or alert_email:
        subject,plain,html_body=render_email(report,test_email); send_email(subject,plain,html_body)
        print("DRY_RUN_TEST_EMAIL_SMTP_ACCEPTED" if test_email else "SCHEDULE_PROBE_ALERT_SMTP_ACCEPTED")
    return 0 if report.get("passed",report.get("dry_run_passed",False)) else 1

if __name__=="__main__": sys.exit(main())
