"""Works out when the next restart or backup is due. Pure functions, easy to test."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime, timedelta

from .settings import WEEKDAYS, RestartSettings


def parse_time(text: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"\s*([01]?\d|2[0-3]):([0-5]\d)\s*", text)
    return (int(match[1]), int(match[2])) if match else None


def next_daily(now: datetime, times: Iterable[str], days: Iterable[str]) -> datetime | None:
    slots = sorted({slot for text in times if (slot := parse_time(text))})
    allowed = {WEEKDAYS.index(day) for day in days if day in WEEKDAYS}
    if not slots or not allowed:
        return None
    for offset in range(8):
        day = now.date() + timedelta(days=offset)
        if day.weekday() not in allowed:
            continue
        for hour, minute in slots:
            moment = datetime(day.year, day.month, day.day, hour, minute)
            if moment > now:
                return moment
    return None


def next_restart(settings: RestartSettings, now: datetime, started: datetime | None) -> datetime | None:
    """The moment the server should go down. Only counts while it is running."""
    if started is None:
        return None
    if settings.mode == "interval":
        return started + timedelta(hours=settings.every_hours)
    return next_daily(now, settings.times, settings.days)


def warning_marks(seconds: int) -> list[int]:
    """Seconds left at which players are told, longest first."""
    marks = [3600, 1800, 900, 600, 300, 180, 120, 60, 30, 10, 5]
    result = [mark for mark in marks if mark < seconds]
    return [seconds, *result] if seconds > 0 else []
