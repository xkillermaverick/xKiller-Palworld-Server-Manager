"""The report of a month: the time online, what broke it, who came and what was done."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def report(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Everything about one month. What was done in detail is for people who may read the events."""
    objEngine, strMonth = objHost.objEngine, text_of(dicAsked, "month", 7)
    lstMonths = objEngine.objOnline.months()
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", strMonth):
        strMonth = lstMonths[0]
    dicMonth = objEngine.objOnline.month(strMonth, float(objEngine.settings.objServer.strPromise or 0))
    if not objCaller.objPerson.may("events"):
        dicMonth["done"] = []
        dicMonth["breaks"] = [{**dicOne, "why": ""} for dicOne in dicMonth["breaks"]]
    objLog = objEngine.objFeatures.get("player_log")
    dicDays = objLog.objHours.dicDays if objLog is not None else {}
    lstCame = [lstDay for strDay, lstDay in dicDays.items() if strDay.startswith(strMonth)]
    dicPlayers = (
        {"most": max(lstDay[0] for lstDay in lstCame), "new": sum(lstDay[1] for lstDay in lstCame)} if lstCame else None
    )
    return {**dicMonth, "months": lstMonths, "server": objEngine.server_name, "players": dicPlayers}


ROUTES = (Route("GET", "/api/report", report, "view", "report"),)
