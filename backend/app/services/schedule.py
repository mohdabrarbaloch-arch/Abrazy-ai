"""Schedules: friendly text or cron in, validated cron out, and the next run time.

Supported text: "Daily at 09:00 AM", "Every 4 hours", "Every 30 minutes", "Weekly on Monday at 10:00",
"Weekdays at 09:00", "Run now" (only when the user presses Run).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger

DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]


class ScheduleError(ValueError):
    """Message is safe to show to the user."""


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except Exception:
        raise ScheduleError(f"Unknown timezone '{name}'.")


def _clock(text: str, default: tuple[int, int]) -> tuple[int, int]:
    m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text)
    if not m:
        return default
    h, mins, half = int(m[1]), int(m[2] or 0), m[3]
    if half == "pm" and h < 12:
        h += 12
    if half == "am" and h == 12:
        h = 0
    if h > 23 or mins > 59:
        raise ScheduleError("That is not a valid time of day.")
    return h, mins


def to_cron(text: str) -> str:
    """Return a 5-field cron string, or "" for manual-only."""
    t = " ".join((text or "").strip().lower().split())
    if t in ("", "run now", "manual", "once"):
        return ""
    if len(t.split()) == 5 and re.fullmatch(r"[\d*/,\-a-z ]+", t) and not t.startswith(("every", "daily", "week")):
        _triggers(t, ZoneInfo("UTC"))  # raises when invalid
        return t
    if t.startswith(("daily", "every day")):
        h, m = _clock(t, (9, 0))
        return f"{m} {h} * * *"
    if t.startswith("weekday"):
        h, m = _clock(t, (9, 0))
        return f"{m} {h} * * mon-fri"
    if t.startswith("hourly"):
        return "0 * * * *"
    if m := re.match(r"every (\d+) ?(hour|minute|min)s?\b", t):
        n, unit = int(m[1]), m[2]
        if unit == "hour":
            if not 1 <= n <= 23 or 24 % n:
                raise ScheduleError("Choose an interval that divides a day evenly: 1, 2, 3, 4, 6, 8 or 12 hours.")
            return f"0 */{n} * * *" if n > 1 else "0 * * * *"
        if not 1 <= n <= 59 or 60 % n:
            raise ScheduleError("Choose an interval that divides an hour evenly: 15, 20 or 30 minutes.")
        return f"*/{n} * * * *"
    if m := re.match(r"(?:weekly on|every) (sun|mon|tue|wed|thu|fri|sat)", t):
        h, mins = _clock(t, (9, 0))
        return f"{mins} {h} * * {m[1]}"
    raise ScheduleError("I do not understand that schedule. Try 'Daily at 09:00', 'Every 4 hours' or a cron like '0 9 * * *'.")


def _names(dow: str) -> str:
    """Cron counts Sunday as 0 (or 7); APScheduler counts Monday as 0. Names are unambiguous."""
    def one(part: str) -> str:
        base, _, step = part.partition("/")
        if m := re.fullmatch(r"(\d)-(\d)", base):
            a, b = int(m[1]), int(m[2])
            if a > 7 or b > 7 or a > b:
                raise ScheduleError("The day of week must be between 0 and 7.")
            days = range(a, b + 1, int(step or 1))
            return ",".join(DAYS[d % 7] for d in days)
        if base.isdigit():
            if int(base) > 7:
                raise ScheduleError("The day of week must be between 0 and 7.")
            return DAYS[int(base) % 7]
        if base == "*" and step:
            return ",".join(DAYS[d] for d in range(0, 7, int(step)))
        return part
    return ",".join(one(p) for p in dow.split(","))


def _triggers(cron: str, tz: ZoneInfo) -> list[CronTrigger]:
    try:
        minute, hour, dom, month, dow = cron.split()
        make = lambda d, w: CronTrigger(minute=minute, hour=hour, day=d, month=month, day_of_week=w, timezone=tz)  # noqa: E731
        if dom != "*" and dow != "*":  # standard cron: either one matching is enough
            return [make(dom, "*"), make("*", _names(dow))]
        return [make(dom, _names(dow))]
    except ScheduleError:
        raise
    except Exception:
        raise ScheduleError(f"'{cron}' is not a valid cron schedule.")


def next_run(cron: str, tz_name: str | None, after: datetime) -> datetime | None:
    """First run strictly after `after`, in UTC. None when it never runs again."""
    if not cron:
        return None
    start = after + timedelta(seconds=1)
    times = [t.get_next_fire_time(None, start) for t in _triggers(cron, zone(tz_name))]
    times = [t for t in times if t]
    return min(times).astimezone(timezone.utc) if times else None


def check_interval(cron: str, tz_name: str | None, minimum_minutes: int) -> None:
    if not cron:
        return
    t = next_run(cron, tz_name, datetime.now(timezone.utc))
    if t is None:
        raise ScheduleError("That schedule never runs.")
    for _ in range(60):
        n = next_run(cron, tz_name, t)
        if n is None:
            return
        if (n - t).total_seconds() < minimum_minutes * 60:
            raise ScheduleError(f"Automations can run at most every {minimum_minutes} minutes.")
        t = n
