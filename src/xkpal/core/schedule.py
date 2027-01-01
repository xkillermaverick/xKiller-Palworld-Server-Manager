"""Works out when the next restart or backup is due. Pure functions, easy to test."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from . import text
from .settings import WEEKDAYS, AppSettings, PlanSettings, RestartSettings

# What each thing is called. The page and the event log use the same words.
TITLES = {
    "restart": "Restart",
    "start": "Start the server",
    "stop": "Stop the server",
    "update": "Update Palworld",
    "files": "Check the server's files",
    "save": "Save the world",
    "backup": "Back up",
    "say": "Send a message",
    "preset": "Change the world settings",
    "command": "Run a command",
    "program": "Run a program",
    "season": "Begin a new season",
    "reset": "Put the starting world back",
}
# What can be planned for a server of another game.
GAME_TITLES = {strDo: TITLES[strDo] for strDo in ("restart", "start", "stop")} | {
    "update": "Update the server",
    **{strDo: TITLES[strDo] for strDo in ("backup", "say", "command")},
}
# These close the server, so the players are warned.
CLOSING = frozenset({"restart", "stop", "update", "files", "preset", "season", "reset"})
# What to say when the words that a kind needs are not there.
MISSING = {
    "say": "Write the message first.",
    "command": "Write the command first.",
    "preset": "Choose a preset.",
    "program": "Choose a program first.",
}
NO_START = "Choose a starting world under Backups first."
LONGEST = 300  # So many letters fit into a message or a command.


def parse_time(strText: str) -> tuple[int, int] | None:
    """Reads a time such as 06:30, or None when it is not one."""
    mchFound = re.fullmatch(r"\s*([01]?\d|2[0-3]):([0-5]\d)\s*", strText)
    return (int(mchFound[1]), int(mchFound[2])) if mchFound else None


def next_daily(dtmNow: datetime, itrTimes: Iterable[str], itrDays: Iterable[str]) -> datetime | None:
    """The next chosen time on a chosen day."""
    lstSlots = sorted({tupSlot for strText in itrTimes if (tupSlot := parse_time(strText))})
    setAllowed = {WEEKDAYS.index(strDay) for strDay in itrDays if strDay in WEEKDAYS}
    if not lstSlots or not setAllowed:
        return None
    for intOffset in range(8):
        dtmDay = dtmNow.date() + timedelta(days=intOffset)
        if dtmDay.weekday() not in setAllowed:
            continue
        for intHour, intMinute in lstSlots:
            dtmMoment = datetime(dtmDay.year, dtmDay.month, dtmDay.day, intHour, intMinute)
            if dtmMoment > dtmNow:
                return dtmMoment
    return None


def next_restart(objSettings: RestartSettings, dtmNow: datetime, dtmStarted: datetime | None) -> datetime | None:
    """The moment the server should go down. Only counts while it is running."""
    if dtmStarted is None:
        return None
    if objSettings.strMode == "interval":
        return dtmStarted + timedelta(hours=objSettings.dblEveryHours)
    return next_daily(dtmNow, objSettings.lstTimes, objSettings.lstDays)


def moment_of(objPlan: PlanSettings) -> datetime | None:
    """The date and time of something that happens once, or None when one of them is not readable."""
    tupTime = parse_time(objPlan.strTime)
    try:
        dtmDay = date.fromisoformat(objPlan.strDate.strip())
    except ValueError:
        return None
    return datetime(dtmDay.year, dtmDay.month, dtmDay.day, *tupTime) if tupTime else None


def next_plan(objPlan: PlanSettings, dblFrom: float) -> float | None:
    """When something in the timetable is due for the first time after this moment. None when it never is again."""
    if objPlan.strWhen == "every":
        return dblFrom + objPlan.intEveryMinutes * 60
    if objPlan.strWhen == "once":
        dtmDue = moment_of(objPlan)
        return dtmDue.timestamp() if dtmDue and dtmDue.timestamp() > dblFrom else None
    dtmDue = next_daily(datetime.fromtimestamp(dblFrom), [objPlan.strTime], objPlan.lstDays)
    return dtmDue.timestamp() if dtmDue else None


def coming_week(lstPlans: Iterable[PlanSettings], dtmNow: datetime) -> list[list[tuple[str, str]]]:
    """What happens on each of the next seven days: the time and the entry, in order. Today only holds what is left.

    An entry that comes again and again is not in it. It would fill every day and say nothing new.
    """
    lstDays: list[list[tuple[str, str]]] = [[] for _ in range(7)]
    for objPlan in lstPlans:
        if objPlan.strWhen == "every":
            continue
        dblFrom, dtmEnd = dtmNow.timestamp(), datetime.combine(dtmNow.date() + timedelta(days=7), datetime.min.time())
        while (dblDue := next_plan(objPlan, dblFrom)) is not None and dblDue < dtmEnd.timestamp():
            dtmDue = datetime.fromtimestamp(dblDue)
            lstDays[(dtmDue.date() - dtmNow.date()).days].append((dtmDue.strftime("%H:%M"), objPlan.strId))
            dblFrom = dblDue
    return [sorted(lstDay) for lstDay in lstDays]


def title_for(objSettings: AppSettings, objPlan: PlanSettings) -> str:
    """What an entry does, after the name of its server when that is one of another game."""
    strName = next((objOne.strName for objOne in objSettings.objGames.lstServers if objOne.strId == objPlan.strServer), "")
    return f"{strName}: {title_of(objPlan)}" if strName else title_of(objPlan)


def title_of(objPlan: PlanSettings) -> str:
    """What an entry does, with its message, command or preset."""
    strTitle = (objPlan.strServer and GAME_TITLES.get(objPlan.strDo)) or TITLES[objPlan.strDo]
    if objPlan.strDo == "program":
        return f"{strTitle}: {re.split(r'[\\/]', objPlan.strText)[-1]}"
    return (
        f"{strTitle}: {objPlan.strText}" if objPlan.strText and objPlan.strDo in ("say", "command", "preset") else strTitle
    )


def tidy(objPlan: PlanSettings) -> None:
    """Takes away what does not belong to the chosen kind, so nothing old comes back when it is changed later."""
    blnWords = objPlan.strDo in ("say", "command", "preset")
    # The place of a program stays as it is: a folder can have two spaces in its name.
    if objPlan.strDo != "program":
        objPlan.strText = " ".join(objPlan.strText.split())[:LONGEST] if blnWords else ""
    objPlan.lstDays = [strDay for strDay in WEEKDAYS if strDay in objPlan.lstDays]
    if objPlan.strDo != "preset":
        objPlan.intHours = 0
    if objPlan.strDo == "start":
        objPlan.strWho = "always"


def problem_in(objPlan: PlanSettings, dblNow: float, *, blnStart: bool = False) -> str:
    """What is still missing in an entry, or nothing. ``blnStart`` says if there is a starting world."""
    if objPlan.strServer and objPlan.strDo not in GAME_TITLES:
        return "Choose what to do."
    if objPlan.strDo == "reset" and not blnStart:
        return NO_START
    if not objPlan.strText and objPlan.strDo in MISSING:
        return MISSING[objPlan.strDo]
    # Every new season leaves a whole world behind, so nobody gets one each night by accident.
    if objPlan.strDo == "season" and (
        objPlan.strWhen == "days" or (objPlan.strWhen == "every" and objPlan.intEveryMinutes < 7 * 1440)
    ):
        return "A season lasts a week or longer. Choose a date under Once."
    if objPlan.strWhen != "every" and parse_time(objPlan.strTime) is None:
        return "Choose a time."
    if objPlan.strWhen == "days" and not objPlan.lstDays:
        return "Choose at least one day."
    if objPlan.strWhen == "once" and next_plan(objPlan, dblNow) is None:
        return "That moment is over. Choose a later one."
    return ""


def every(dblSeconds: float) -> str:
    """How often something happens, such as 'Every hour' or 'Every 2 hours'."""
    strLong = text.duration(dblSeconds)
    strOne = strLong.removeprefix("1 ")
    return f"Every {strLong if ' ' in strOne else strOne}"


def plan_words(objPlan: PlanSettings) -> str:
    """When something in the timetable happens, such as 'Every day, 4:00 AM' or 'Every 2 hours'."""
    if objPlan.strWhen == "every":
        return every(objPlan.intEveryMinutes * 60)
    tupTime = parse_time(objPlan.strTime)
    strTime = text.clock(datetime(2000, 1, 1, *tupTime)) if tupTime else objPlan.strTime
    if objPlan.strWhen == "once":
        dtmDue = moment_of(objPlan)
        return f"{dtmDue.strftime('%b')} {dtmDue.day}, {dtmDue.year}, {strTime}" if dtmDue else "Never"
    lstDays = [strDay for strDay in WEEKDAYS if strDay in objPlan.lstDays]
    if len(lstDays) == len(WEEKDAYS):
        return f"Every day, {strTime}"
    return f"{', '.join(lstDays)}, {strTime}" if lstDays else "Never"


def warning_marks(intSeconds: int) -> list[int]:
    """Seconds left at which players are told, longest first."""
    lstMarks = [3600, 1800, 900, 600, 300, 180, 120, 60, 30, 10, 5]
    lstResult = [intMark for intMark in lstMarks if intMark < intSeconds]
    return [intSeconds, *lstResult] if intSeconds > 0 else []
