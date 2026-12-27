"""Keeps the bans of several servers the same. A ban on one counts on all, and so does lifting it."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from pathlib import Path

from ..files import read_json, write_json
from .code import LinkError
from .line import Line, Reach

logApp = logging.getLogger(__name__)

# Who is banned, and until when. None means for good.
type Bans = dict[str, float | None]


def agree(dicAgreed: Bans, dicNow: dict[str, Bans], dicBefore: dict[str, list[str]]) -> Bans:
    """Works out one list for all of them from what changed on each since last time.

    A server that is new has no earlier list, so it brings all of its bans along. When one server bans a player while
    another lets the same one in, the ban counts.
    """
    dicNew: Bans = {}
    setLifted: set[str] = set()
    for strServer, dicBans in dicNow.items():
        setBefore = set(dicBefore.get(strServer, ()))
        dicNew |= {strPlayer: varEnds for strPlayer, varEnds in dicBans.items() if strPlayer not in setBefore}
        setLifted |= setBefore - dicBans.keys()
    dicKept = {strPlayer: varEnds for strPlayer, varEnds in dicAgreed.items() if strPlayer not in setLifted}
    return {**dicKept, **dicNew}


class Sharing:
    """Remembers the lists from last time, and carries what changed since."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads what the lists were."""
        self._pthLocation = pthLocation
        varKept = read_json(pthLocation)
        dicKept = varKept if isinstance(varKept, dict) else {}
        varAgreed, varBefore = dicKept.get("agreed"), dicKept.get("before")
        self._dicAgreed: Bans = dict(varAgreed) if isinstance(varAgreed, dict) else {}
        self._dicBefore: dict[str, list[str]] = {
            strServer: [str(strPlayer) for strPlayer in varList]
            for strServer, varList in (varBefore.items() if isinstance(varBefore, dict) else ())
            if isinstance(varList, list)
        }

    def _save(self) -> None:
        """Writes both down."""
        write_json(self._pthLocation, {"agreed": self._dicAgreed, "before": self._dicBefore}, blnPrivate=True)

    async def run(self, dicLines: dict[str, Line]) -> int:
        """Makes the lists of these servers the same, and gives how many bans were carried.

        A server that is closed is left for later. It gets everything it missed when it is back.
        """
        dicNow: dict[str, Bans] = {}
        for strServer, objLine in dicLines.items():
            if objLine.enmReach is Reach.HERE and objLine.may("ban") and objLine.dicState.get("link") == "ready":
                try:
                    lstRows = await objLine.call("GET", "/api/bans")
                    dicNow[strServer] = {str(dicRow["id"]): dicRow.get("until") for dicRow in lstRows}
                except (LinkError, KeyError, TypeError) as excError:
                    logApp.info("The bans of a server could not be read: %s", excError)
        if len(dicNow) < 2:
            return 0
        self._dicAgreed = agree(self._dicAgreed, dicNow, self._dicBefore)
        intDone = 0
        for strServer, dicBans in dicNow.items():
            setHas = await self._match(dicLines[strServer], dicBans)
            intDone += len(setHas ^ dicBans.keys())
            # Only what really is in its list counts next time, so a failure is tried again.
            self._dicBefore[strServer] = sorted(setHas)
        self._save()
        return intDone

    async def _match(self, objLine: Line, itrBans: Iterable[str]) -> set[str]:
        """Makes the list of one server like the shared one, and gives what is in it afterwards."""
        setHas = set(itrBans)
        for strPlayer in sorted(self._dicAgreed.keys() - setHas):
            varEnds = self._dicAgreed[strPlayer]
            dblHours = max(1.0, (varEnds - time.time()) / 3600) if varEnds else 0.0
            dicWith = {"id": strPlayer, "hours": round(dblHours, 2), "reason": "Banned on another server"}
            if await self._try(objLine, "/api/bans/add", dicWith):
                setHas.add(strPlayer)
        for strPlayer in sorted(setHas - self._dicAgreed.keys()):
            if await self._try(objLine, "/api/act", {"action": "unban", "with": {"id": strPlayer}}):
                setHas.discard(strPlayer)
        return setHas

    @staticmethod
    async def _try(objLine: Line, strPath: str, dicWith: dict[str, object]) -> bool:
        """Has one ban added or lifted. A failure is not the end of the rest."""
        try:
            await objLine.call("POST", strPath, dicWith)
        except LinkError as excError:
            logApp.info("A shared ban could not be carried on: %s", excError)
            return False
        return True

    def forget(self, strServer: str) -> None:
        """A server that no longer shares brings everything along when it starts again."""
        if self._dicBefore.pop(strServer, None) is not None:
            self._save()
