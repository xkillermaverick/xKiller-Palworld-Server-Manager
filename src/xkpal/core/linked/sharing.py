"""Keeps the bans and the invited players of several servers the same. What changes on one counts on all."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..files import read_json, write_json
from .code import LinkError
from .line import Line, Reach

logApp = logging.getLogger(__name__)

# Who is on a list, and what stands beside the ID: until when a ban counts, with None for good, or a name.
type Listed = dict[str, Any]


def agree(dicAgreed: Listed, dicNow: dict[str, Listed], dicBefore: dict[str, list[str]]) -> Listed:
    """Works out one list for all of them from what changed on each since last time.

    A server that is new has no earlier list, so it brings its whole list along. When one server adds a player while
    another takes the same one off, the player stays on it.
    """
    dicNew: Listed = {}
    setLifted: set[str] = set()
    for strServer, dicBans in dicNow.items():
        setBefore = set(dicBefore.get(strServer, ()))
        dicNew |= {strPlayer: varEnds for strPlayer, varEnds in dicBans.items() if strPlayer not in setBefore}
        setLifted |= setBefore - dicBans.keys()
    dicKept = {strPlayer: varEnds for strPlayer, varEnds in dicAgreed.items() if strPlayer not in setLifted}
    return {**dicKept, **dicNew}


class Sharing:
    """Remembers the bans from last time, and carries what changed since."""

    # The right it takes on each server, and if the server has to be open for it.
    strRight, blnOpen = "ban", True

    def __init__(self, pthLocation: Path) -> None:
        """Reads what the lists were."""
        self._pthLocation = pthLocation
        varKept = read_json(pthLocation)
        dicKept = varKept if isinstance(varKept, dict) else {}
        varAgreed, varBefore = dicKept.get("agreed"), dicKept.get("before")
        self._dicAgreed: Listed = dict(varAgreed) if isinstance(varAgreed, dict) else {}
        self._dicBefore: dict[str, list[str]] = {
            strServer: [str(strPlayer) for strPlayer in varList]
            for strServer, varList in (varBefore.items() if isinstance(varBefore, dict) else ())
            if isinstance(varList, list)
        }

    def _save(self) -> None:
        """Writes both down."""
        write_json(self._pthLocation, {"agreed": self._dicAgreed, "before": self._dicBefore}, blnPrivate=True)

    async def run(self, dicLines: dict[str, Line]) -> int:
        """Makes the lists of these servers the same, and gives how many changes were carried.

        A server that is closed is left for later. It gets everything it missed when it is back.
        """
        dicNow: dict[str, Listed] = {}
        for strServer, objLine in dicLines.items():
            blnUp = not self.blnOpen or objLine.dicState.get("link") == "ready"
            if objLine.enmReach is Reach.HERE and objLine.may(self.strRight) and blnUp:
                try:
                    dicNow[strServer] = await self._read(objLine)
                except (LinkError, KeyError, TypeError) as excError:
                    logApp.info("A shared list could not be read: %s", excError)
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

    async def _read(self, objLine: Line) -> Listed:
        """The list of one server."""
        return {str(dicRow["id"]): dicRow.get("until") for dicRow in await objLine.call("GET", "/api/bans")}

    async def _add(self, objLine: Line, strPlayer: str, varBeside: Any) -> bool:
        """Puts somebody on the list of one server."""
        dblHours = max(1.0, (varBeside - time.time()) / 3600) if varBeside else 0.0
        dicWith = {"id": strPlayer, "hours": round(dblHours, 2), "reason": "Banned on another server"}
        return await self._try(objLine, "/api/bans/add", dicWith)

    async def _take(self, objLine: Line, strPlayer: str) -> bool:
        """Takes somebody off it."""
        return await self._try(objLine, "/api/act", {"action": "unban", "with": {"id": strPlayer}})

    async def _match(self, objLine: Line, itrBans: Iterable[str]) -> set[str]:
        """Makes the list of one server like the shared one, and gives what is in it afterwards."""
        setHas = set(itrBans)
        for strPlayer in sorted(self._dicAgreed.keys() - setHas):
            if await self._add(objLine, strPlayer, self._dicAgreed[strPlayer]):
                setHas.add(strPlayer)
        for strPlayer in sorted(setHas - self._dicAgreed.keys()):
            if await self._take(objLine, strPlayer):
                setHas.discard(strPlayer)
        return setHas

    @staticmethod
    async def _try(objLine: Line, strPath: str, dicWith: dict[str, object]) -> bool:
        """Has one change made. A failure is not the end of the rest."""
        try:
            await objLine.call("POST", strPath, dicWith)
        except LinkError as excError:
            logApp.info("A shared list could not be carried on: %s", excError)
            return False
        return True

    def forget(self, strServer: str) -> None:
        """A server that no longer shares brings everything along when it starts again."""
        if self._dicBefore.pop(strServer, None) is not None:
            self._save()


class SharedGuests(Sharing):
    """The same for invited players. Their list is the app's own, so a closed server takes part too."""

    blnOpen = False

    async def _read(self, objLine: Line) -> Listed:
        """Who is invited there."""
        dicSaid = await objLine.call("GET", "/api/guests")
        return {str(dicRow["id"]): str(dicRow["name"]) for dicRow in dicSaid["players"]}

    async def _add(self, objLine: Line, strPlayer: str, varBeside: Any) -> bool:
        """Invites somebody there."""
        return await self._try(objLine, "/api/guests/add", {"id": strPlayer, "name": varBeside})

    async def _take(self, objLine: Line, strPlayer: str) -> bool:
        """Takes the invitation back."""
        return await self._try(objLine, "/api/guests/remove", {"id": strPlayer})
