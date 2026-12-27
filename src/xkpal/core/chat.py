"""Reads what players write in the game, and makes sure who wrote it.

The server prints chat with only a name, and anybody can use any name. So a line only counts when it fits exactly one
of the players who are online, and permissions always go with that player's ID.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .logs import LogTail
from .rest import Player

if TYPE_CHECKING:
    from .engine import Engine

# [2026-11-02 17:36:16] [CHAT] <Name> hello
_SERVER = re.compile(r"\[[^\]]*\] \[CHAT\] (<.+)")
# [17:36:16][info] [Chat::Global]['Name' (UserId=steam_7656, IP=...)]: hello
_GUARD = re.compile(r"\[[\d:]+\]\[\w+\] \[Chat::\w+\]\['(.*)' \(UserId=([^,)\s]+)[^)]*\)\]: (.*)")


@dataclass(frozen=True, slots=True)
class Said:
    """Something a player wrote."""

    objPlayer: Player
    strText: str


def from_server(strLine: str, lstOnline: Sequence[Player]) -> Said | None:
    """Reads a line of the server's own log. Two players it could be from means nobody."""
    mchLine = _SERVER.match(strLine)
    if mchLine is None:
        return None
    # The name is compared as a whole, so a name such as "Bob> !stop" cannot pass for Bob.
    lstFits = [objItem for objItem in lstOnline if objItem.strName and mchLine[1].startswith(f"<{objItem.strName}> ")]
    if len(lstFits) != 1:
        return None
    return Said(lstFits[0], mchLine[1][len(lstFits[0].strName) + 3 :].strip())


def from_guard(strLine: str, lstOnline: Sequence[Player]) -> Said | None:
    """Reads a line of PalDefender's log, which has the player's ID."""
    # Somebody whose name or message looks like an ID is left out, because it could be a trick.
    mchLine = _GUARD.fullmatch(strLine.strip())
    if mchLine is None or strLine.count("(UserId=") != 1:
        return None
    for objPlayer in lstOnline:
        if objPlayer.strUserId == mchLine[2] and objPlayer.strName == mchLine[1]:
            return Said(objPlayer, mchLine[3].strip())
    return None


class Ear:
    """Hears what is written in the game from now on. What was said before is over and is left out."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without having read anything."""
        self.objEngine = objEngine
        self._objTail = LogTail()
        self._blnFirst = True

    def heard(self) -> list[Said]:
        """Everything new, from PalDefender's log when it is there and from the server's own otherwise."""
        from .engine import Link

        objProcess, objGuard = self.objEngine.objProcess, self.objEngine.guard_on_duty()
        if objProcess is None:
            return []
        if objProcess.blnKept:
            objProcess.freshen_log()
        blnFresh, lstLines = self._objTail.read((objGuard.newest_log() if objGuard else None) or objProcess.pthLogFile)
        # What was written before the app looked must not be done again.
        if self._blnFirst or (blnFresh and self.objEngine.objSnapshot.enmLink is Link.READY):
            self._blnFirst = False
            return []
        lstOnline = self.objEngine.objSnapshot.tupPlayers or ()
        lstSaid = [(from_guard if "[Chat::" in strLine else from_server)(strLine, lstOnline) for strLine in lstLines]
        return [objSaid for objSaid in lstSaid if objSaid is not None]
