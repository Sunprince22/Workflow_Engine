"""Times written the cron way: minute hour day month weekday. All times are UTC."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .errors import DefinitionError

FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day", 1, 31), ("month", 1, 12), ("weekday", 0, 7))
SHORT = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@weekly": "0 0 * * 0", "@monthly": "0 0 1 * *"}
FURTHEST_DAYS = 366 * 8 + 1  # 29 February can be eight years away


def _field(text: str, name: str, low: int, high: int) -> set[int]:
    values: set[int] = set()
    for part in text.split(","):
        span, _, step_text = part.partition("/")
        first, _, last = span.partition("-")
        try:
            step = int(step_text) if step_text else 1
            start, end = (low, high) if span == "*" else (int(first), int(last) if last else (high if step_text else int(first)))
        except ValueError:
            raise DefinitionError(f"cron: '{part}' is not a valid {name}") from None
        if "/" in part and not step_text or step < 1 or not low <= start <= end <= high:
            raise DefinitionError(f"cron: '{part}' is not a valid {name} ({low} to {high})")
        values.update(range(start, end + 1, step))
    return values


def parse(text: str) -> tuple[set[int], ...]:
    parts = SHORT.get(text, text).split()
    if len(parts) != 5:
        raise DefinitionError("cron needs five parts: minute hour day month weekday")
    minute, hour, day, month, weekday = (_field(p, *f) for p, f in zip(parts, FIELDS))
    return minute, hour, day, month, {d % 7 for d in weekday}


def next_after(text: str, moment: float) -> float:
    """The first matching minute after this moment."""
    minutes, hours, days, months, weekdays = parse(text)
    parts = SHORT.get(text, text).split()
    any_day, any_weekday = parts[2].startswith("*"), parts[4].startswith("*")
    now = datetime.fromtimestamp(moment, timezone.utc)
    for ahead in range(FURTHEST_DAYS):
        date = (now + timedelta(days=ahead)).replace(hour=0, minute=0, second=0, microsecond=0)
        day_ok, weekday_ok = date.day in days, date.isoweekday() % 7 in weekdays
        # The usual cron rule: when both a day and a weekday are given, either one is enough.
        if date.month not in months or not ((day_ok and weekday_ok) if any_day or any_weekday else (day_ok or weekday_ok)):
            continue
        for hour in sorted(hours):
            for minute in sorted(minutes):
                if (found := date.replace(hour=hour, minute=minute)) > now:
                    return found.timestamp()
    raise DefinitionError("cron: this time never comes")
