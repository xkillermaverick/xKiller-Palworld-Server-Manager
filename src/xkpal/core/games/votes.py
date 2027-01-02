"""Players decide together in the chat of a game: somebody is removed, or the next map comes.

The idea is from a script for SAPP in the clan's old tools. Here it works in every game that tells its chat. A name is all
that is known of whoever votes, so a name counts once, and only while the game says that it plays.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..events import Kind, Level
from . import talking

if TYPE_CHECKING:
    from ..settings import GameServerSettings
    from .server import GameServer

ABOUT_KICK, ABOUT_MAP, ABOUT_ALL = "kick", "map", "all"
_LASTS = 60.0
_REST = 300.0  # Seconds before somebody begins another vote.
_OUT = 600.0  # Seconds in which whoever was voted out is sent off again.
_FEWEST = 3  # Two people do not vote about each other.
# What the next map is called among the buttons of a game.
_NEXT = ("Next map", "Next game")


@dataclass(slots=True)
class Vote:
    """One that goes on."""

    # Who is to go. Nobody means the next map.
    strWho: str
    dblUntil: float
    setYes: set[str] = field(default_factory=set)


class Votes:
    """The votes on one server. For Palworld ``core/parts/chat.py`` has something that answers like one."""

    def __init__(self, objServer: GameServer) -> None:
        """Nobody votes yet."""
        self._objServer = objServer
        self._objNow: Vote | None = None
        self._dicBegan: dict[str, float] = {}
        self.dicOut: dict[str, float] = {}

    @property
    def _objOwn(self) -> GameServerSettings:
        """What the host chose."""
        return self._objServer.objOwn

    def _may(self, strAbout: str) -> bool:
        """Says if the host allows votes about this."""
        return self._objOwn.strVotes in (strAbout, ABOUT_ALL)

    @property
    def _next(self) -> str:
        """The command for the next map, when the game has one."""
        return next((strLine for strName, strLine in self._objServer.objGame.actions if strName in _NEXT), "")

    @property
    def _needed(self) -> int:
        """How many have to agree."""
        return max(2, math.ceil(len(self._objServer.names) * self._objOwn.intVotePart / 100))

    def heard(self, strName: str, strText: str) -> bool:
        """Takes a line of the chat when it is about a vote."""
        strWord, _, strRest = strText.strip().partition(" ")
        strWord, strRest = strWord.casefold(), strRest.strip()
        lstHere = self._objServer.names
        if strWord not in ("!votekick", "!skip", "!yes") or not self._objOwn.strVotes or strName not in lstHere:
            return False
        if strWord == "!yes":
            self._agree(strName)
        elif self._objNow is None and len(lstHere) >= _FEWEST:
            if strWord == "!skip" and self._may(ABOUT_MAP) and self._next:
                self._begin(strName, "")
            elif strWord == "!votekick" and self._may(ABOUT_KICK) and self._objServer.objGame.text("kick"):
                self._about(strName, strRest, lstHere)
        return True

    def _about(self, strName: str, strRest: str, lstHere: list[str]) -> None:
        """Finds who is meant: the whole name, or its beginning when that fits only one."""
        strPart = strRest.casefold()
        lstFits = [strOne for strOne in lstHere if strOne.casefold() == strPart] or [
            strOne for strOne in lstHere if strPart and strOne.casefold().startswith(strPart)
        ]
        setTeam = {strOne.casefold() for strOne in self._objOwn.lstTrusted}
        if len(lstFits) == 1 and lstFits[0] != strName and lstFits[0].casefold() not in setTeam:
            self._begin(strName, lstFits[0])

    def _begin(self, strName: str, strWho: str) -> None:
        """Somebody asks the others."""
        dblNow = time.time()
        if dblNow - self._dicBegan.get(strName, 0.0) < _REST:
            return
        self._dicBegan = {strOne: dblAt for strOne, dblAt in self._dicBegan.items() if dblNow - dblAt < _REST}
        self._dicBegan[strName] = dblNow
        self._objNow = Vote(strWho, dblNow + _LASTS, {strName})
        intVotes = self._needed
        strUsual = (
            f"{strName} wants to remove {strWho}. Type !yes to agree. Votes needed: {intVotes}."
            if strWho
            else f"{strName} wants the next map. Type !yes to agree. Votes needed: {intVotes}."
        )
        self._objServer.say_as("votekick" if strWho else "voteskip", strName, strUsual, {"who": strWho, "votes": intVotes})

    def _agree(self, strName: str) -> None:
        """One more, and maybe the last one that was missing. Whoever is to go has no say."""
        objNow = self._objNow
        if objNow is None or strName == objNow.strWho:
            return
        objNow.setYes.add(strName)
        intYes = len(objNow.setYes & set(self._objServer.names))
        if intYes < self._needed:
            return
        self._objNow = None
        try:
            if objNow.strWho:
                self.dicOut[objNow.strWho] = time.time() + _OUT
                self._objServer.act("kick", objNow.strWho)
            else:
                self._objServer.tell(self._next)
        except talking.TalkError as excError:
            self._objServer.objEngine.report_problem(f"{self._objOwn.strName}: the vote", str(excError))
            return
        strWhat = f"{objNow.strWho} was voted out" if objNow.strWho else "The players voted for the next map"
        strDetail = f"{intYes} of {len(self._objServer.names)} players. {self._objOwn.strName}"
        self._objServer.announce(Kind.PLAYER_RULE, strWhat, strDetail, Level.WARNING if objNow.strWho else Level.INFO)

    def look(self, dblNow: float) -> None:
        """Ends a vote that took too long, and sends off again whoever came back too early."""
        if self._objNow is not None and dblNow > self._objNow.dblUntil:
            self._objNow = None
            self._objServer.say_quietly(self._objServer.objEngine.told("The vote did not pass."))
        self.dicOut = {strOne: dblUntil for strOne, dblUntil in self.dicOut.items() if dblUntil > dblNow}
        for strName in set(self._objServer.names) & self.dicOut.keys():
            try:
                self._objServer.act("kick", strName)
            except talking.TalkError:
                return
