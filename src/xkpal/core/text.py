"""Plain-language formatting shared by the window, alerts and Discord."""

from __future__ import annotations

from datetime import datetime


def duration(seconds: float, *, short: bool = False) -> str:
    seconds = max(0, round(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [(days, "d", "day"), (hours, "h", "hour"), (minutes, "m", "minute"), (secs, "s", "second")]
    used = [part for part in parts if part[0]][:2] or [parts[-1]]
    if short:
        return " ".join(f"{value}{unit}" for value, unit, _ in used)
    return " ".join(f"{value} {name}{'' if value == 1 else 's'}" for value, _, name in used)


def size(value: float) -> str:
    amount = float(max(0, value))
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if amount < 1024 or unit == "TB":
            return f"{amount:.0f} {unit}" if unit in ("bytes", "KB") else f"{amount:.1f} {unit}"
        amount /= 1024
    raise AssertionError("unreachable")


def count(value: int, one: str, many: str | None = None) -> str:
    return f"{value:,} {one if value == 1 else many or one + 's'}"


def clock(moment: datetime) -> str:
    return moment.strftime("%I:%M %p").lstrip("0")


def when(timestamp: float, *, now: datetime | None = None, inside: bool = False) -> str:
    """'Today 4:10 PM', 'Yesterday 9:00 AM' or 'Dec 3, 9:00 AM'."""
    moment = datetime.fromtimestamp(timestamp)
    now = now or datetime.now()
    days = (now.date() - moment.date()).days
    if days == 0:
        day = "Today"
    elif days == 1:
        day = "Yesterday"
    elif days == -1:
        day = "Tomorrow"
    elif moment.year == now.year:
        return f"{moment.strftime('%b')} {moment.day}, {clock(moment)}"
    else:
        return f"{moment.strftime('%b')} {moment.day}, {moment.year}, {clock(moment)}"
    # Inside a sentence, only the month names keep their capital.
    return f"{day.lower() if inside else day} {clock(moment)}"
