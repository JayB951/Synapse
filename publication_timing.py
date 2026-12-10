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


def publication_release_allowed(event_name: str, schedule: str, now: datetime) -> bool:
    """Allow primary 06:00 or 06:30 retry cron delivery later on the same local date.

    GitHub Actions scheduled starts are best-effort and may be delayed. Durable
    publication and delivery receipts provide idempotency; a narrow 06:00–06:05
    gate would otherwise discard a successfully published edition.
    """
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


def watchdog_report_allowed(event_name: str, schedule: str, now: datetime) -> bool:
    """Allow 06:05 primary and 06:15 backup WatchDog runs later on the same local date."""
    fields = _cron_fields(schedule)
    if fields is None or event_name != "schedule":
        return False
    minute, hour = fields
    local = now.astimezone(TIMEZONE)
    expected_hour = _expected_utc_hour(local)
    is_primary = _cron_field_matches(minute, 5, 0, 59)
    is_backup = _cron_field_matches(minute, 15, 0, 59)
    scheduled_minute = 5 if is_primary else 15
    local_minutes = local.hour * 60 + local.minute
    return (
        (is_primary or is_backup)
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
    allowed = (
        publication_release_allowed(event_name, schedule, now)
        if args.mode == "publication"
        else watchdog_report_allowed(event_name, schedule, now)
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
