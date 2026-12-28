"""Plain-language formatting shared by the window, alerts and Discord."""

from __future__ import annotations

from datetime import datetime


def duration(dblSeconds: float, *, blnShort: bool = False) -> str:
    """A length of time in words, at most two units."""
    dblSeconds = max(0, round(dblSeconds))
    intDays, intRest = divmod(dblSeconds, 86400)
    intHours, intRest = divmod(intRest, 3600)
    intMinutes, intSecs = divmod(intRest, 60)
    lstParts = [(intDays, "d", "day"), (intHours, "h", "hour"), (intMinutes, "m", "minute"), (intSecs, "s", "second")]
    lstUsed = [tupPart for tupPart in lstParts if tupPart[0]][:2] or [lstParts[-1]]
    if blnShort:
        return " ".join(f"{intValue}{strUnit}" for intValue, strUnit, _ in lstUsed)
    return " ".join(f"{intValue} {strName}{'' if intValue == 1 else 's'}" for intValue, _, strName in lstUsed)


def size(dblValue: float) -> str:
    """A size in words, such as 1.5 GB."""
    dblAmount = float(max(0, dblValue))
    for strUnit in ("bytes", "KB", "MB", "GB", "TB"):
        if dblAmount < 1024 or strUnit == "TB":
            return f"{dblAmount:.0f} {strUnit}" if strUnit in ("bytes", "KB") else f"{dblAmount:.1f} {strUnit}"
        dblAmount /= 1024
    raise AssertionError("unreachable")


def count(intValue: int, strOne: str, strMany: str | None = None) -> str:
    """A number with the right word after it, such as 1 player or 2 players."""
    return f"{intValue:,} {strOne if intValue == 1 else strMany or strOne + 's'}"


def short(intValue: int) -> str:
    """A large number in few letters, such as 12.4k."""
    for intUnit, strUnit in ((1_000_000, "M"), (1000, "k")):
        if intValue >= intUnit:
            return f"{intValue / intUnit:.{0 if intValue >= 100 * intUnit else 1}f}".removesuffix(".0") + strUnit
    return str(intValue)


def clock(dtmMoment: datetime) -> str:
    """A time of day, such as 6:30 AM."""
    return dtmMoment.strftime("%I:%M %p").lstrip("0")


def day(dblTimestamp: float, *, dtmNow: datetime | None = None) -> str:
    """'Today', 'Yesterday', 'Thursday, Dec 3' or, in another year, 'Dec 3, 2025'."""
    dtmMoment = datetime.fromtimestamp(dblTimestamp)
    dtmNow = dtmNow or datetime.now()
    intDays = (dtmNow.date() - dtmMoment.date()).days
    if intDays in (0, 1):
        return ("Today", "Yesterday")[intDays]
    if dtmMoment.year == dtmNow.year:
        return f"{dtmMoment.strftime('%A, %b')} {dtmMoment.day}"
    return f"{dtmMoment.strftime('%b')} {dtmMoment.day}, {dtmMoment.year}"


def date(dblTimestamp: float) -> str:
    """The date alone, for the middle of a sentence: 'Dec 3, 2027'."""
    dtmMoment = datetime.fromtimestamp(dblTimestamp)
    return f"{dtmMoment.strftime('%b')} {dtmMoment.day}, {dtmMoment.year}"


def updated(dblTimestamp: float) -> str:
    """When something got its last update, for the middle of a sentence: 'updated on Thursday, Dec 3'."""
    strDay = day(dblTimestamp)
    return {"Today": "updated today", "Yesterday": "updated yesterday"}.get(strDay, f"updated on {strDay}")


def when(dblTimestamp: float, *, dtmNow: datetime | None = None, blnInside: bool = False) -> str:
    """'Today 4:10 PM', 'Yesterday 9:00 AM' or 'Dec 3, 9:00 AM'."""
    dtmMoment = datetime.fromtimestamp(dblTimestamp)
    dtmNow = dtmNow or datetime.now()
    intDays = (dtmNow.date() - dtmMoment.date()).days
    if intDays == 0:
        strDay = "Today"
    elif intDays == 1:
        strDay = "Yesterday"
    elif intDays == -1:
        strDay = "Tomorrow"
    elif dtmMoment.year == dtmNow.year:
        return f"{dtmMoment.strftime('%b')} {dtmMoment.day}, {clock(dtmMoment)}"
    else:
        return f"{dtmMoment.strftime('%b')} {dtmMoment.day}, {dtmMoment.year}, {clock(dtmMoment)}"
    # Inside a sentence, only the month names keep their capital.
    return f"{strDay.lower() if blnInside else strDay} {clock(dtmMoment)}"
