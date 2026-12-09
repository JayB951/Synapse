"""Europe/Budapest release and WatchDog schedule gates."""
from __future__ import annotations

import argparse
import os
from datetime import datetime
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Europe/Budapest")


def _cron_fields(schedule: str):
    fields = str(schedule or "").split()
    if len(fields) != 5:
        return None
    try:
        return int(fields[0]), int(fields[1])
    except ValueError:
        return None


def _expected_utc_hour(now: datetime) -> int:
    local = now.astimezone(TIMEZONE)
    offset_hours = int(local.utcoffset().total_seconds() // 3600)
    return (6 - offset_hours) % 24


def publication_release_allowed(event_name: str, schedule: str, now: datetime) -> bool:
    """Only the cron scheduled for local 06:00 may publish, never early or late runs."""
    fields = _cron_fields(schedule)
    if fields is None or event_name != "schedule":
        return False
    minute, hour = fields
    local = now.astimezone(TIMEZONE)
    return minute == 0 and hour == _expected_utc_hour(local) and local.hour == 6 and local.minute <= 5


def watchdog_report_allowed(event_name: str, schedule: str, now: datetime) -> bool:
    """Only the 06:05 local cron may send the daily WatchDog report."""
    fields = _cron_fields(schedule)
    if fields is None or event_name != "schedule":
        return False
    minute, hour = fields
    local = now.astimezone(TIMEZONE)
    return minute == 5 and hour == _expected_utc_hour(local) and local.hour == 6


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("publication", "watchdog"))
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    args = parser.parse_args()
    now = datetime.now(TIMEZONE)
    event_name = os.environ.get("EVENT_NAME", "")
    schedule = os.environ.get("SCHEDULE_CRON", "")
    allowed = (
        publication_release_allowed(event_name, schedule, now)
        if args.mode == "publication"
        else watchdog_report_allowed(event_name, schedule, now)
    )
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as output:
        write_github_outputs(args.github_output, args.mode, allowed, now)
    else:
        print("true" if allowed else "false")


def write_github_outputs(path: str, mode: str, allowed: bool, now: datetime) -> None:
    """Write valid line-oriented GitHub Actions outputs using real newline separators."""
    key = "release" if mode == "publication" else "run"
    with open(path, "a", encoding="utf-8") as output:
        output.write(f"{key}={'true' if allowed else 'false'}\\n")
        output.write(f"local_time={now.isoformat()}\\n")

if __name__ == "__main__":
    main()
