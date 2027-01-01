"""The timetable on the control panel: what happens at set times, and changing that.

Whoever may restart the server sees it. Changing an entry takes the right for what it does, so that nobody can plan
something they may not do themselves.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ... import actions, backup, presets, schedule
from ...settings import PlanSettings
from ...settings.store import from_dict
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host

# The right that each kind of entry takes. It is the same one as for doing it at once. A program of the user is not in
# it: it is chosen in the window only, or whoever broke in here could run anything on this computer.
NEEDS: Mapping[str, str] = {
    "restart": "power",
    "start": "power",
    "stop": "power",
    "update": "update",
    "files": "update",
    "save": "save",
    "backup": "save",
    "say": "talk",
    "preset": "settings",
    "command": "command",
    "season": "world",
    "reset": "world",
}
# More than anybody plans by hand, and few enough to look at every few seconds.
MOST = 100


def _games(objHost: Host, objCaller: Caller) -> list[list[str]]:
    """The servers of other games that somebody may plan for, each with its name."""
    if not objCaller.objPerson.may("games") or "games" in objHost.options.lstHidden:
        return []
    return [[objOne.strId, objOne.strName] for objOne in objHost.objEngine.settings.objGames.lstServers]


def _may_plan(objHost: Host, objCaller: Caller, objPlan: PlanSettings) -> bool:
    """Says if somebody may change this entry."""
    if objPlan.strServer:
        return objPlan.strServer in [strId for strId, _strName in _games(objHost, objCaller)]
    return _may(objHost, objCaller, objPlan.strDo)


def _may(objHost: Host, objCaller: Caller, strDo: str) -> bool:
    """Says if somebody may plan this. A page that is hidden is closed for the timetable too."""
    strPage = {"preset": "world", "command": "console", "backup": "backups", "season": "backups", "reset": "backups"}.get(
        strDo, ""
    )
    return strDo in NEEDS and objCaller.objPerson.may(NEEDS[strDo]) and strPage not in {*objHost.options.lstHidden} - {""}


def _find(objHost: Host, objCaller: Caller, dicAsked: Asked) -> PlanSettings:
    """One entry that this person may change."""
    strId = text_of(dicAsked, "id", 60)
    for objPlan in objHost.objEngine.settings.objTimetable.lstPlans:
        if objPlan.strId == strId:
            if not _may_plan(objHost, objCaller, objPlan):
                raise SiteError("You do not have permission to do that.")
            return objPlan
    raise SiteError("That entry is not there any more.")


def _presets(objHost: Host) -> dict[str, Mapping[str, str]]:
    """Every preset by its name."""
    lstAll = [*presets.BUILT_IN, *presets.saved(objHost.objEngine.objPaths.presets)]
    return {objOne.strName: objOne.dicValues for objOne in lstAll}


def _row(objHost: Host, objCaller: Caller, objPlan: PlanSettings) -> dict[str, Any]:
    """An entry with its words, its next time and what came of the last one."""
    objPart = objHost.objEngine.objFeatures.get("timetable")
    objMark = objPart.dicMarks.get(objPlan.strId) if objPart and objPlan.blnOn else None
    dblNext = objPart.dicDue.get(objPlan.strId) if objPart and objPlan.blnOn else None
    blnMine = _may_plan(objHost, objCaller, objPlan)
    # A command can hold what only those should read who may type one. Where a program lies is nobody's business.
    blnTold = blnMine or objPlan.strDo not in ("command", "program")
    return {
        "id": objPlan.strId,
        "on": objPlan.blnOn,
        "mine": blnMine,
        "server": objPlan.strServer,
        "do": objPlan.strDo,
        "text": objPlan.strText if blnTold else "",
        "title": schedule.title_for(objHost.objEngine.settings, objPlan) if blnTold else schedule.TITLES[objPlan.strDo],
        "words": schedule.plan_words(objPlan),
        "when": objPlan.strWhen,
        "time": objPlan.strTime,
        "days": objPlan.lstDays,
        "every": objPlan.intEveryMinutes,
        "date": objPlan.strDate,
        "warn": objPlan.intWarnMinutes,
        "who": objPlan.strWho,
        "late": objPlan.blnLate,
        "hours": objPlan.intHours,
        "next": dblNext or 0,
        "until": objMark.dblUntil if objMark else 0,
        "done": objMark.dblDone if objMark else 0,
        "note": objMark.strNote if objMark else "",
    }


def look(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every entry, and what this person may add."""
    objEngine, dtmNow = objHost.objEngine, datetime.now()
    objOffset = dtmNow.astimezone().utcoffset()
    lstOn = [objPlan for objPlan in objEngine.settings.objTimetable.lstPlans if objPlan.blnOn]
    return {
        "on": objEngine.objFeatures.is_on("timetable"),
        "plans": [_row(objHost, objCaller, objPlan) for objPlan in objEngine.settings.objTimetable.lstPlans],
        "kinds": [[strDo, strTitle] for strDo, strTitle in schedule.TITLES.items() if _may(objHost, objCaller, strDo)],
        "games": _games(objHost, objCaller),
        "gameKinds": [[strDo, strTitle] for strDo, strTitle in schedule.GAME_TITLES.items()],
        "closing": sorted(schedule.CLOSING),
        "presets": list(_presets(objHost)) if _may(objHost, objCaller, "preset") else [],
        # The times are those of the server's computer, which can be in another part of the world than the reader.
        "ahead": round(objOffset.total_seconds() / 60) if objOffset else 0,
        "today": dtmNow.date().isoformat(),
        "week": schedule.coming_week(lstOn, dtmNow),
    }


def _has_start(objHost: Host) -> bool:
    """Says if there is a world that can be put back."""
    return backup.starting_world(objHost.objEngine.backup_folder) is not None


def save(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Adds an entry, or changes one."""
    lstPlans = objHost.objEngine.settings.objTimetable.lstPlans
    objOld = _find(objHost, objCaller, dicAsked) if dicAsked.get("id") else None
    varWanted = dicAsked.get("plan")
    # The same rules as for the file with the settings: what cannot be used becomes the usual value.
    objNew = from_dict(PlanSettings, varWanted)
    if not isinstance(varWanted, dict) or varWanted.get("do") != objNew.strDo:
        raise SiteError("Nothing was changed.")
    if not _may_plan(objHost, objCaller, objNew):
        raise SiteError("You do not have permission to do that.")
    if objOld is None and len(lstPlans) >= MOST:
        raise SiteError(f"The timetable has room for {MOST} entries.")
    objNew.strId, objNew.blnOn = (objOld.strId, objOld.blnOn) if objOld else (uuid4().hex, True)
    schedule.tidy(objNew)
    if strProblem := schedule.problem_in(objNew, time.time(), blnStart=_has_start(objHost)):
        raise SiteError(strProblem)
    if objNew.strDo == "preset":
        dicPresets = _presets(objHost)
        if objNew.strText not in dicPresets:
            raise SiteError("That preset is not there any more.")
        actions.check_plan(objCaller.objPerson, dicPresets[objNew.strText])
    if objOld is None:
        lstPlans.append(objNew)
    else:
        lstPlans[lstPlans.index(objOld)] = objNew
    return _keep(objHost)


def _keep(objHost: Host) -> dict[str, str]:
    """Saves the entries. The event log gets a line about it from the settings themselves."""
    objHost.objEngine.save_settings()
    return {"said": "Saved."}


def turn(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Turns one entry on or off."""
    _find(objHost, objCaller, dicAsked).blnOn = dicAsked.get("on") is True
    return _keep(objHost)


def remove(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Deletes an entry. An event that is on ends first, which the timetable does itself."""
    objHost.objEngine.settings.objTimetable.lstPlans.remove(_find(objHost, objCaller, dicAsked))
    return _keep(objHost)


def switch(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Turns the whole timetable on or off."""
    objHost.objEngine.settings.dicFeatures["timetable"] = dicAsked.get("on") is True
    return _keep(objHost)


ROUTES = (
    Route("GET", "/api/timetable", look, "power", "timetable"),
    Route("POST", "/api/timetable/save", save, "power", "timetable"),
    Route("POST", "/api/timetable/turn", turn, "power", "timetable"),
    Route("POST", "/api/timetable/remove", remove, "power", "timetable"),
    Route("POST", "/api/timetable/switch", switch, "power", "timetable"),
)
