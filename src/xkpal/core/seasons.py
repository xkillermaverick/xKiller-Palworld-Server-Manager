"""Seasons: each one is a world of its own. When one is over, its table is written down and everybody begins again.

The world of a season stays in the server's folder, so the server can load it again at any time.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .files import from_row, read_json, to_row, write_json

MOST = 100  # Players and guilds in a table.


@dataclass(slots=True)
class Season:
    """One season. Without an end it is the one that is on."""

    strName: str = "Season 1"
    dblBegan: float = 0.0
    dblEnded: float = 0.0
    strWorldId: str = ""
    # The best first: their name, their level and how many Pals they have.
    lstPlayers: list[dict[str, Any]] = field(default_factory=list)
    # The best first: their name, how many people are in them, and the levels of all of them together.
    lstGuilds: list[dict[str, Any]] = field(default_factory=list)


def following(strName: str) -> str:
    """What comes after "Season 3". A name without a number gets one."""
    mchNumber = re.search(r"\d+$", strName)
    return f"{strName[: mchNumber.start()]}{int(mchNumber[0]) + 1}" if mchNumber else f"{strName} 2"


def table(pthWorld: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The players and the guilds of a world, the best first. Raises SaveError when it cannot be read."""
    from .worlds.people import look

    lstPeople = look(pthWorld).lstPeople
    lstPlayers = [{"name": objOne.strShown, "level": objOne.intLevel, "pals": objOne.intPals} for objOne in lstPeople]
    lstPlayers.sort(key=lambda dicOne: (-dicOne["level"], -dicOne["pals"], dicOne["name"].casefold()))
    dicGuilds: dict[str, dict[str, Any]] = {}
    for objOne in lstPeople:
        if objOne.strGuild:
            dicGuild = dicGuilds.setdefault(objOne.strGuild, {"name": objOne.strGuild, "people": 0, "levels": 0})
            dicGuild["people"] += 1
            dicGuild["levels"] += objOne.intLevel
    lstGuilds = sorted(dicGuilds.values(), key=lambda dicOne: (-dicOne["levels"], dicOne["name"].casefold()))
    return lstPlayers[:MOST], lstGuilds[:MOST]


class SeasonLog:
    """The season that is on, and every one before it."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the file. What cannot be read in it is left out."""
        self._pthLocation = pthLocation
        self.lstPast: list[Season] = []
        self.objNow = Season()
        varRead = read_json(pthLocation)
        if not isinstance(varRead, dict):
            return
        for dicRow in varRead.get("past") or ():
            try:
                self.lstPast.append(from_row(Season, dicRow))
            except TypeError:
                continue
        try:
            self.objNow = from_row(Season, varRead.get("now"))
        except TypeError:
            return

    def turn(
        self, strWorldId: str, lstPlayers: list[dict[str, Any]], lstGuilds: list[dict[str, Any]], strNext: str = ""
    ) -> Season:
        """Ends the season that is on, with its world and its table, and begins the next one. Gives the one that is over."""
        objOver = Season(self.objNow.strName, self.objNow.dblBegan, time.time(), strWorldId, lstPlayers, lstGuilds)
        self.lstPast.insert(0, objOver)
        self.objNow = Season(strNext or following(objOver.strName), objOver.dblEnded)
        self.keep()
        return objOver

    def name_of(self, strWorldId: str) -> str:
        """The season a world belongs to, or nothing."""
        return next((objOne.strName for objOne in self.lstPast if objOne.strWorldId.lower() == strWorldId.lower()), "")

    def keep(self) -> None:
        """Writes the file."""
        write_json(self._pthLocation, {"now": to_row(self.objNow), "past": [to_row(objOne) for objOne in self.lstPast]})
