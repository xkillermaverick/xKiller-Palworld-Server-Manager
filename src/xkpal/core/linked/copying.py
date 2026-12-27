"""Takes the world settings of one server over to others."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .code import LinkError
from .line import Line

# What makes a server this one and no other. It is never copied. Passwords and ports do not even come along.
OWN = frozenset({"ServerName", "ServerDescription", "Region", "ServerPlayerMaxNum", "LogFormatType"})


@dataclass(frozen=True, slots=True)
class Difference:
    """One setting that is not the same."""

    strKey: str
    strLabel: str
    varHere: Any  # What the server has that is copied from.
    varThere: Any


async def _settings(objLine: Line) -> dict[str, dict[str, Any]]:
    """Every world setting of a server that can be changed from outside."""
    dicSaid = await objLine.call("GET", "/api/settings")
    return {
        str(dicOne["key"]): dicOne
        for dicGroup in dicSaid.get("groups", [])
        for dicOne in dicGroup.get("settings", [])
        if dicOne["key"] not in OWN
    }


async def differences(objFrom: Line, objTo: Line) -> list[Difference]:
    """What would change. A setting that only one of them knows is left out, because the versions may differ."""
    dicFrom, dicTo = await _settings(objFrom), await _settings(objTo)
    return [
        Difference(strKey, str(dicOne.get("label") or strKey), dicOne["value"], dicTo[strKey]["value"])
        for strKey, dicOne in dicFrom.items()
        if strKey in dicTo and dicOne["value"] != dicTo[strKey]["value"]
    ]


async def copy(objFrom: Line, objTo: Line) -> str:
    """Copies what is different, and says what happened."""
    if not objTo.may("settings"):
        raise LinkError("This manager was not given the right to change settings there.")
    lstDifferences = await differences(objFrom, objTo)
    if not lstDifferences:
        return "It already had the same settings."
    dicValues = {objOne.strKey: objOne.varHere for objOne in lstDifferences}
    dicSaid = await objTo.call("POST", "/api/settings", {"values": dicValues})
    strCount = "One setting" if len(dicValues) == 1 else f"{len(dicValues)} settings"
    return f"{strCount} changed. {dicSaid.get('said', '')}".strip()
