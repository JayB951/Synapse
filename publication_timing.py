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
    return fields[0], fields[1]


def _cron_field_matches(field: str, value: int, minimum: int, maximum: int) -> bool:
    """Match the numeric cron forms used here: *, lists, ranges and stepped ranges."""
    for part in str(field or "").split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            base, raw_step = part.split("/", 1)
            try:
                step = int(raw_step)
            except ValueError:
                continue
            if step <= 0:
                continue
        else:
            base = part

        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            try:
                start, end = (int(piece) for piece in base.split("-", 1))
            except ValueError:
                continue
        else:
            try:
                start = end = int(base)
            except ValueError:
                continue

        if minimum <= start <= maximum and minimum <= end <= maximum:
            if start <= value <= end and (value - start) % step == 0:
                return True
    return False


def _expected_utc_hour(now: datetime) -> int:
    local = now.astimezone(TIMEZONE)
    offset_hours = int(local.utcoffset().total_seconds() // 3600)
    return (6 - offset_hours) % 24


def publication_release_allowed(
    event_name: str, schedule: str, now: datetime,
    watchdog_recovery: bool | str = False, edition_date: str | None = None,
) -> bool:
    """Allow scheduled catch-up or a same-day, date-bound WatchDog recovery."""
    local = now.astimezone(TIMEZONE)
    recovery_enabled = str(watchdog_recovery).strip().lower() in {"1", "true", "yes"}
    if event_name == "repository_dispatch":
        return (
            recovery_enabled
            and bool(edition_date)
            and str(edition_date) == local.date().isoformat()
            and local.hour * 60 + local.minute >= 6 * 60
        )
    fields = _cron_fields(schedule)
    if fields is None or event_name != "schedule":
        return False
    minute, hour = fields
    local = now.astimezone(TIMEZONE)
    expected_hour = _expected_utc_hour(local)
    is_primary = _cron_field_matches(minute, 0, 0, 59)
    is_retry = _cron_field_matches(minute, 30, 0, 59)
    scheduled_minute = 0 if is_primary else 30
    local_minutes = local.hour * 60 + local.minute
    return (
        (is_primary or is_retry)
        and _cron_field_matches(hour, expected_hour, 0, 23)
        and local_minutes >= 6 * 60 + scheduled_minute
    )


def watchdog_report_allowed(
    event_name: str, schedule: str, now: datetime, event_action: str = "",
    dispatch_scheduled_at: str = "",
) -> bool:
    """Allow dispatches based on their original scheduled instant, not runner start time."""
    local = now.astimezone(TIMEZONE)
    local_minutes = local.hour * 60 + local.minute
    if event_name == "workflow_run":
        return local_minutes >= 6 * 60 + 5
    if event_name == "repository_dispatch":
        if event_action != "world-shards-watchdog-tick" or not dispatch_scheduled_at:
            return False
        try:
            scheduled = datetime.fromisoformat(dispatch_scheduled_at.replace("Z", "+00:00"))
            if scheduled.tzinfo is None:
                return False
            scheduled_local = scheduled.astimezone(TIMEZONE)
        except (TypeError, ValueError):
            return False
        scheduled_minutes = scheduled_local.hour * 60 + scheduled_local.minute
        return (
            scheduled_local.date() == local.date()
            and scheduled_minutes in (6 * 60 + 5, 6 * 60 + 15)
            and now >= scheduled
        )
    fields = _cron_fields(schedule)
    if fields is None or event_name != "schedule":
        return False
    minute, hour = fields
    local = now.astimezone(TIMEZONE)
    expected_hour = _expected_utc_hour(local)
    allowed_minutes = (5, 15, 25, 35, 45, 55)
    matching_minutes = [value for value in allowed_minutes if _cron_field_matches(minute, value, 0, 59)]
    local_minutes = local.hour * 60 + local.minute
    scheduled_minute = min(matching_minutes) if matching_minutes else 60
    return (
        bool(matching_minutes)
        and _cron_field_matches(hour, expected_hour, 0, 23)
        and local_minutes >= 6 * 60 + scheduled_minute
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("publication", "watchdog"))
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    args = parser.parse_args()
    now = datetime.now(TIMEZONE)
    event_name = os.environ.get("EVENT_NAME", "")
    schedule = os.environ.get("SCHEDULE_CRON", "")
    dispatch_scheduled_at = ""
    if event_name == "repository_dispatch":
        event_path = os.environ.get("GITHUB_EVENT_PATH", "")
        if event_path:
            import json
            try:
                with open(event_path, encoding="utf-8") as event_file:
                    event_payload = json.load(event_file)
                dispatch_scheduled_at = str(event_payload.get("client_payload", {}).get("scheduled_at", ""))
            except (OSError, ValueError, TypeError):
                dispatch_scheduled_at = ""
    allowed = (
        publication_release_allowed(
            event_name, schedule, now,
            watchdog_recovery=os.environ.get("WATCHDOG_RECOVERY", "false"),
            edition_date=os.environ.get("EDITION_DATE"),
        )
        if args.mode == "publication"
        else watchdog_report_allowed(
            event_name, schedule, now, os.environ.get("EVENT_ACTION", ""), dispatch_scheduled_at
        )
    )
    if args.github_output:
        write_github_outputs(args.github_output, args.mode, allowed, now)
    else:
        print("true" if allowed else "false")


def write_github_outputs(path: str, mode: str, allowed: bool, now: datetime) -> None:
    """Write valid line-oriented GitHub Actions outputs using real newline separators."""
    key = "release" if mode == "publication" else "run"
    with open(path, "a", encoding="utf-8") as output:
        output.write(f"{key}={'true' if allowed else 'false'}\n")
        output.write(f"local_time={now.isoformat()}\n")

if __name__ == "__main__":
    main()
