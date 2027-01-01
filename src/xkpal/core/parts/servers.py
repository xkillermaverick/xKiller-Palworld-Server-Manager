"""Looks after several servers at once: the others on this computer, and those of linked managers elsewhere.

Everything here talks to the other managers the same way, also to this one. All of it runs in one thread of its own, so
a computer that does not answer never holds up anything else.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import platform
import secrets
import tempfile
import threading
import time
from collections.abc import Callable, Collection, Coroutine
from concurrent.futures import Future
from dataclasses import astuple, dataclass, replace
from pathlib import Path
from typing import Any

import aiohttp

from ... import __version__
from .. import addresses
from ..engine import Engine
from ..events import Event, Kind, Level
from ..features import BaseRuntime
from ..linked import ServersChanged, moving, neighbours, spare
from ..linked.book import Book, Known
from ..linked.code import LinkCode, LinkError, read_code
from ..linked.copying import Difference, Part, copy, differences
from ..linked.costs import Use, used
from ..linked.gateway import Gateway, close_all
from ..linked.line import SITE_MARK, Line, Pin, Place, Reach, Refused, fetch, pin, timeouts, words_for
from ..linked.sharing import SharedGuests, Sharing
from ..linked.spare import Spare
from ..linked.turns import BY_ID, Round, Step, Turn, play
from .notify import Alerts

logApp = logging.getLogger(__name__)

HERE = "here:"  # The ID of a server on this computer begins like this. The name of its window follows.
_LOOK = 10.0
_SHARE = 30.0
_COPY = 4 * 3600.0  # Large mods over a slow line to many servers.
_SILENT = 180.0  # How long another computer may be gone before that is worth a message.
_NEWS = frozenset({"state", "players", "reach"})


@dataclass(frozen=True, slots=True)
class Server:
    """One server in the list, as it is now."""

    strId: str
    strTitle: str
    strWhere: str
    strGroup: str
    blnShares: bool
    blnInvites: bool
    # The window of this app the user is looking at.
    blnThis: bool
    # On this computer, so its window can be opened.
    blnHere: bool
    enmReach: Reach
    strProblem: str
    dicState: dict[str, Any]
    lstPlayers: list[dict[str, Any]]
    setRights: frozenset[str]

    def may(self, strRight: str) -> bool:
        """Says if this manager may do something there."""
        return strRight in self.setRights


def _event(dicRow: dict[str, Any]) -> Event:
    """An event as another server tells it."""
    varAt = dicRow.get("at")
    strLevel = str(dicRow.get("level", ""))
    return Event(
        strKind=str(dicRow.get("kind", ""))[:60],
        strTitle=str(dicRow.get("title", ""))[:300],
        strDetail=str(dicRow.get("detail", ""))[:2000],
        strLevel=strLevel if strLevel in set(Level) else Level.INFO,
        dblAt=float(varAt) if isinstance(varAt, int | float) else time.time(),
        strBy=str(dicRow.get("by", ""))[:120],
    )


class Servers(BaseRuntime):
    """The list of servers, the connections to them, and the jobs for several of them."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads the list. Nothing is connected yet."""
        super().__init__(objEngine)
        pthRoot = objEngine.objPaths.pthRoot
        self.objBook = Book(pthRoot / "linked.json", objEngine.objSecrets)
        self._objSharing = Sharing(pthRoot / "shared-bans.json")
        self._objInviting = SharedGuests(pthRoot / "shared-guests.json")
        self._objLoop: asyncio.AbstractEventLoop | None = None
        self._thrWorker: threading.Thread | None = None
        self._dicLines: dict[str, Line] = {}
        self._dicTasks: dict[str, asyncio.Task[None]] = {}
        self._dicGateways: dict[str, Gateway] = {}
        # Linked servers that were reached before, and those that were already reported as gone.
        self._setSeen: set[str] = set()
        self._setSilent: set[str] = set()
        self._dblLookedAt = 0.0
        self._dblSharedAt = 0.0
        self._objShare: asyncio.Task[int] | None = None
        self._objSpare: asyncio.Task[None] | None = None
        self.objRound: Round | None = None
        self._objPlay: Future[None] | None = None

    # On and off

    def start(self) -> None:
        """Begins to connect."""
        objLoop = self._objLoop = asyncio.new_event_loop()
        self._thrWorker = threading.Thread(target=objLoop.run_forever, name="servers", daemon=True)
        self._thrWorker.start()
        self._wait(self._look())

    def tick(self, dblNow: float) -> None:
        """Looks for new servers, shares bans, and tells about computers that went silent."""
        if self._objLoop is not None:
            asyncio.run_coroutine_threadsafe(self._tidy(dblNow), self._objLoop)

    def stop(self) -> None:
        """Closes every connection."""
        objLoop, self._objLoop = self._objLoop, None
        if objLoop is None or self._thrWorker is None:
            return
        objEnd = asyncio.run_coroutine_threadsafe(self._end(), objLoop)
        with contextlib.suppress(TimeoutError):
            objEnd.result(10)
        objLoop.call_soon_threadsafe(objLoop.stop)
        self._thrWorker.join(5)
        if not self._thrWorker.is_alive():
            objLoop.close()

    async def _end(self) -> None:
        """Ends everything in this thread."""
        lstAll = [objTask for objTask in asyncio.all_tasks() if objTask is not asyncio.current_task()]
        for objTask in lstAll:
            objTask.cancel()
        await asyncio.gather(*lstAll, return_exceptions=True)
        await close_all(self._dicGateways)
        self._dicLines.clear()
        self._dicTasks.clear()

    def _wait[T](self, corWork: Coroutine[Any, Any, T], dblMost: float = 120.0) -> T:
        """Has something done in the other thread, and waits for it. Never call this from the window's thread."""
        if self._objLoop is None:
            corWork.close()
            raise LinkError("The page for several servers is off.")
        objWork = asyncio.run_coroutine_threadsafe(corWork, self._objLoop)
        try:
            return objWork.result(dblMost)
        except TimeoutError as excError:
            objWork.cancel()
            raise LinkError("The other computer took too long to answer.") from excError

    def _changed(self) -> None:
        """Tells the page that there is something new."""
        self.objEngine.objBus.publish(ServersChanged())

    # The connections

    async def _look(self) -> None:
        """Opens a connection to every server that is new in the list, and closes those that are gone."""
        dicWanted: dict[str, Callable[[], Line]] = {}
        for strProfile in await asyncio.to_thread(neighbours.here):
            dicWanted[HERE + strProfile] = functools.partial(self._line_here, strProfile)
        for objKnown in self.objBook.linked():
            dicWanted[objKnown.strId] = functools.partial(self._line_to, objKnown)
        for strId in [strId for strId in self._dicLines if strId not in dicWanted]:
            await self._drop(strId)
        blnNew = False
        for strId, fncMake in dicWanted.items():
            if strId not in self._dicLines:
                objLine = self._dicLines[strId] = fncMake()
                self._dicTasks[strId] = asyncio.create_task(objLine.run())
                blnNew = True
        if blnNew:
            self._changed()

    async def _drop(self, strId: str) -> None:
        """Closes the connection to a server and forgets how it was."""
        self._dicLines.pop(strId, None)
        self._setSeen.discard(strId)
        self._setSilent.discard(strId)
        if objGateway := self._dicGateways.pop(strId, None):
            await objGateway.close()
        if objTask := self._dicTasks.pop(strId, None):
            objTask.cancel()
            await asyncio.gather(objTask, return_exceptions=True)
        self._changed()

    def _line_here(self, strProfile: str) -> Line:
        """A connection to another window of this app, or to this one."""

        async def find() -> Place:
            """Knocks at its door."""
            if strProfile == self.objEngine.objPaths.strProfile:
                # This one looks at once, so the page does not have to wait for its next round.
                asyncio.get_running_loop().call_later(0.3, self.objEngine.wake)
            return await neighbours.knock(strProfile)

        objLine = Line(find, self._heard)
        objLine.fncWake = functools.partial(neighbours.open_window, strProfile, blnQuiet=True)
        return objLine

    def _line_to(self, objKnown: Known) -> Line:
        """A connection to a manager on another computer. When one address fails, the next one is tried."""
        intTry = -1

        async def find() -> Place:
            """The key, and the address whose turn it is."""
            nonlocal intTry
            strKey = await asyncio.to_thread(self.objBook.key, objKnown.strId)
            if not strKey:
                raise Refused("The key for this server cannot be read any more. Remove it here and link it again.")
            intTry += 1
            lstAll = [objKnown.strAddress, *objKnown.lstOthers]
            return Place(lstAll[intTry % len(lstAll)], objKnown.strManager, strKey)

        def heard(objLine: Line, strKind: str, varWhat: Any) -> None:
            """Remembers which address works."""
            nonlocal intTry
            if strKind == "reach" and varWhat is Reach.HERE and objLine.objPlace is not None:
                intTry = -1
                self.objBook.move(objKnown.strId, objLine.objPlace.strAddress)
            self._heard(objLine, strKind, varWhat)

        return Line(find, heard)

    def _heard(self, objLine: Line, strKind: str, varWhat: Any) -> None:
        """Something about a server is new."""
        if strKind in _NEWS:
            self._changed()
        elif strKind == "event" and isinstance(varWhat, dict) and self.objBook.alerts():
            self._pass_on(objLine, varWhat)

    def _pass_on(self, objLine: Line, dicRow: dict[str, Any]) -> None:
        """Gives an event of another server to the alerts of this one. Its own are there already."""
        strId = next((strOne for strOne, objOne in self._dicLines.items() if objOne is objLine), "")
        objAlerts = self.objEngine.objFeatures.get("notifications")
        if not strId or strId == HERE + self.objEngine.objPaths.strProfile or not isinstance(objAlerts, Alerts):
            return
        objEvent = _event(dicRow)
        objAlerts.pass_on(replace(objEvent, strTitle=f"{self._title(strId)}: {objEvent.strTitle}"))

    def events(self, strFind: str = "") -> list[tuple[str, Event]]:
        """What happened on all of them, the newest first, with the name of each server."""
        return self._wait(self._events(strFind.strip()[:80]))

    async def _events(self, strFind: str) -> list[tuple[str, Event]]:
        """Asks each one that is there and lets this one see them."""
        dicLines = {
            strId: objLine
            for strId, objLine in self._dicLines.items()
            if objLine.enmReach is Reach.HERE and objLine.may("events")
        }
        lstSaid = await asyncio.gather(
            *(objLine.call("GET", "/api/events", {"find": strFind}) for objLine in dicLines.values()),
            return_exceptions=True,
        )
        lstAll = [
            (self._title(strId), _event(dicRow))
            for strId, varSaid in zip(dicLines, lstSaid, strict=True)
            if isinstance(varSaid, list)
            for dicRow in varSaid
            if isinstance(dicRow, dict)
        ]
        return sorted(lstAll, key=lambda tupOne: -tupOne[1].dblAt)

    async def _tidy(self, dblNow: float) -> None:
        """Everything that is done from time to time."""
        if dblNow - self._dblLookedAt >= _LOOK:
            self._dblLookedAt = dblNow
            await self._look()
        self._watch(dblNow)
        if self.objBook.spares() and not self.busy and (self._objSpare is None or self._objSpare.done()):
            self._objSpare = asyncio.create_task(self._look_after_spares(dblNow))
        for strId, objGateway in list(self._dicGateways.items()):
            if objGateway.idle:
                del self._dicGateways[strId]
                await objGateway.close()
        if dblNow - self._dblSharedAt >= _SHARE and (self._objShare is None or self._objShare.done()):
            self._dblSharedAt = dblNow
            dicSharing = {strId: objLine for strId, objLine in self._dicLines.items() if self.objBook.shares(strId)}
            dicInviting = {strId: objLine for strId, objLine in self._dicLines.items() if self.objBook.invites(strId)}
            if max(len(dicSharing), len(dicInviting)) > 1:
                self._objShare = asyncio.create_task(self._carry(dicSharing, dicInviting))
                self._objShare.add_done_callback(self._shared)

    async def _look_after_spares(self, dblNow: float) -> None:
        """Fresh copies for the spare servers, and what is due when a computer went silent or came back."""
        for objSpare in self.objBook.spares():
            objFrom, objTo = self._dicLines.get(objSpare.strFrom), self._dicLines.get(objSpare.strTo)
            if objFrom is None or objTo is None:
                continue
            strFrom, strTo, tupBefore = self._title(objSpare.strFrom), self._title(objSpare.strTo), astuple(objSpare)
            try:
                if objFrom.enmReach is Reach.HERE and objFrom.dicState:
                    await self._with_both(objSpare, objFrom, objTo, dblNow)
                elif self._is_due(objSpare, objFrom, objTo, dblNow) and await asyncio.to_thread(self._online):
                    await spare.take_over(objSpare, objTo)
                    objSpare.blnTook = True
                    strText = f"{strFrom} went silent. Players need the address of {strTo}."
                    self.objEngine.announce_event(Kind.STARTED, f"{strTo} took over", strText, Level.WARNING)
            except LinkError as excError:
                # Once is enough. The next try is made with the next copy.
                objSpare.blnRan = objFrom.enmReach is Reach.HERE and objSpare.blnRan
                strTitle = f"The spare server of {strFrom} needs a look"
                self.objEngine.announce_event(Kind.TASK_FAILED, strTitle, str(excError), Level.WARNING)
            if astuple(objSpare) != tupBefore and self.objBook.spare_of(objSpare.strFrom) is objSpare:
                await asyncio.to_thread(self.objBook.set_spare, objSpare.strFrom, objSpare)

    async def _with_both(self, objSpare: Spare, objFrom: Line, objTo: Line, dblNow: float) -> None:
        """The first one answers. It may not open the same world twice, and otherwise its copy is renewed."""
        blnRuns = bool(objFrom.dicState.get("running"))
        if objSpare.blnTook:
            if blnRuns and objTo.enmReach is Reach.HERE and objTo.dicState.get("running"):
                await moving.do(objFrom, "stop")
                strTitle = f"{self._title(objSpare.strFrom)} was closed, because its world runs on the spare server"
                strText = "Move the world back when it suits you: Servers, Move the world."
                self.objEngine.announce_event(Kind.STOPPED, strTitle, strText, Level.WARNING)
            elif blnRuns:
                # Somebody closed the spare one, so the first one counts again.
                objSpare.blnTook = False
            return
        objSpare.blnRan = blnRuns
        await spare.refresh(objSpare, objFrom, objTo, dblNow)

    def _is_due(self, objSpare: Spare, objFrom: Line, objTo: Line, dblNow: float) -> bool:
        """Says if the spare one should open now."""
        return bool(
            objSpare.intSilent
            and objSpare.blnRan
            and not objSpare.blnTook
            and objSpare.strFrom in self._setSilent
            and dblNow - objFrom.dblChanged > objSpare.intSilent * 60
            and objTo.enmReach is Reach.HERE
        )

    @staticmethod
    def _online() -> bool:
        """Says if this computer reaches the internet. If not, it is probably this one that is cut off."""
        try:
            return bool(addresses.internet())
        except (OSError, ValueError):
            return False

    def set_spare(self, strFrom: str, objSpare: Spare | None) -> None:
        """Lets one server keep a copy of another one, or ends that. The copies that are there stay."""
        if objSpare is not None and (strWhy := moving.problem(self._need(strFrom), self._need(objSpare.strTo))):
            raise LinkError(strWhy)
        self.objBook.set_spare(strFrom, objSpare)
        self._changed()

    async def _carry(self, dicSharing: dict[str, Line], dicInviting: dict[str, Line]) -> int:
        """Makes both kinds of lists the same. Gives how many bans were carried. An invitation is no news."""
        if len(dicInviting) > 1:
            await self._objInviting.run(dicInviting)
        return await self._objSharing.run(dicSharing) if len(dicSharing) > 1 else 0

    def _shared(self, objShare: asyncio.Task[int]) -> None:
        """Writes down that bans were carried from one server to others."""
        if objShare.cancelled():
            return
        if excError := objShare.exception():
            logApp.error("The bans could not be shared", exc_info=excError)
        elif intCount := objShare.result():
            strText = "One shared ban was carried to the other servers"
            if intCount > 1:
                strText = f"{intCount} shared bans were carried to the other servers"
            self.objEngine.announce_event(Kind.PLAYER_MODERATED, strText)

    def _watch(self, dblNow: float) -> None:
        """Tells when a computer that was there has been gone for a while, and when it is back."""
        for objKnown in self.objBook.linked():
            objLine = self._dicLines.get(objKnown.strId)
            if objLine is None:
                continue
            if objLine.enmReach is Reach.HERE:
                self._setSeen.add(objKnown.strId)
                if objKnown.strId in self._setSilent:
                    self._setSilent.discard(objKnown.strId)
                    self.objEngine.announce_event(Kind.NOTE, f"{self._title(objKnown.strId)} answers again")
            elif (
                objKnown.strId in self._setSeen - self._setSilent
                and objLine.enmReach in (Reach.AWAY, Reach.REFUSED)
                and dblNow - objLine.dblChanged > _SILENT
            ):
                self._setSilent.add(objKnown.strId)
                self.objEngine.announce_event(
                    Kind.UNREACHABLE,
                    f"{self._title(objKnown.strId)} does not answer",
                    f"{objLine.strProblem} Whether players can still play there cannot be seen from here.",
                    Level.WARNING,
                )

    # The list

    def _title(self, strId: str) -> str:
        """What to call a server: the name from this page, its name in the game, or that of its window."""
        objLine = self._dicLines.get(strId)
        strName = self.objBook.name(strId) or (str(objLine.dicState.get("name", "")) if objLine else "")
        if strName:
            return strName
        if strId.startswith(HERE):
            return strId.removeprefix(HERE) or "First server"
        return next((objOne.strName for objOne in self.objBook.linked() if objOne.strId == strId), "") or "Linked server"

    def _where(self, strId: str) -> str:
        """Where a server is, in a few words."""
        if strId.startswith(HERE):
            strProfile = strId.removeprefix(HERE)
            if strProfile == self.objEngine.objPaths.strProfile:
                return "This window"
            if self.objBook.name(strId):
                return f"On this computer, window {strProfile or 'one'}"
            return "On this computer"
        return next((objOne.strAddress.partition("://")[2] for objOne in self.objBook.linked() if objOne.strId == strId), "")

    def everyone(self) -> list[Server]:
        """Every server: this one first, then the others here, then the linked ones by name."""
        lstAll: list[Server] = []
        for strId, objLine in list(self._dicLines.items()):
            blnHere = strId.startswith(HERE)
            lstAll.append(
                Server(
                    strId=strId,
                    strTitle=self._title(strId),
                    strWhere=self._where(strId),
                    strGroup=self.objBook.group(strId),
                    blnShares=self.objBook.shares(strId),
                    blnInvites=self.objBook.invites(strId),
                    blnThis=strId == HERE + self.objEngine.objPaths.strProfile,
                    blnHere=blnHere,
                    enmReach=objLine.enmReach,
                    strProblem=objLine.strProblem,
                    dicState=objLine.dicState if objLine.enmReach is Reach.HERE else {},
                    lstPlayers=objLine.lstPlayers if objLine.enmReach is Reach.HERE else [],
                    setRights=frozenset(objLine.dicMe.get("rights", ())),
                )
            )
        return sorted(lstAll, key=lambda objOne: (not objOne.blnThis, not objOne.blnHere, objOne.strTitle.casefold()))

    def title(self, strId: str) -> str:
        """What the page calls a server."""
        return self._title(strId)

    def line(self, strId: str) -> Line | None:
        """The connection to a server, for the control panel, which passes questions on over it."""
        return self._dicLines.get(strId)

    def ids(self) -> list[str]:
        """The ID of every server in the list."""
        return list(self._dicLines)

    def look_now(self) -> None:
        """Tries every connection that is broken again, without waiting for its turn."""
        if self._objLoop is not None:
            for objLine in list(self._dicLines.values()):
                if objLine.enmReach is not Reach.HERE:
                    self._objLoop.call_soon_threadsafe(objLine.nudge)

    def rooms(self) -> dict[str, int]:
        """How many more servers fit on each other computer that can be reached."""
        return self._wait(self._rooms(), 20)

    def used(self) -> list[Use]:
        """What each server that can be reached really used in the last seven days."""
        return self._wait(self._used(), 30)

    async def _used(self) -> list[Use]:
        """Asks each one for its numbers."""
        dicLines = {strId: objLine for strId, objLine in self._dicLines.items() if objLine.enmReach is Reach.HERE}
        lstSaid = await asyncio.gather(
            *(objLine.call("GET", "/api/graph", {"days": "7"}) for objLine in dicLines.values()), return_exceptions=True
        )
        return [
            used(strId, self._title(strId), self._computer(strId), varSaid, time.time())
            for strId, varSaid in zip(dicLines, lstSaid, strict=True)
        ]

    def _computer(self, strId: str) -> str:
        """The computer a server is on, without its port. Nothing for this one."""
        strWhere = "" if strId.startswith(HERE) else self._where(strId)
        return strWhere.rpartition(":")[0] or strWhere

    async def _rooms(self) -> dict[str, int]:
        """Asks one server of every computer. An older version of the app does not know the question."""
        dicLines: dict[str, Line] = {}
        for strId, objLine in self._dicLines.items():
            if not strId.startswith(HERE) and objLine.enmReach is Reach.HERE and objLine.may("update"):
                dicLines.setdefault(self._where(strId).rpartition(":")[0] or self._where(strId), objLine)
        lstSaid = await asyncio.gather(
            *(objLine.call("GET", "/api/room") for objLine in dicLines.values()), return_exceptions=True
        )
        return {
            strWhere: varSaid["more"]
            for strWhere, varSaid in zip(dicLines, lstSaid, strict=True)
            if isinstance(varSaid, dict) and isinstance(varSaid.get("more"), int)
        }

    def _need(self, strId: str) -> Line:
        """The connection to a server."""
        if objLine := self._dicLines.get(strId):
            return objLine
        raise LinkError("This server is not in the list any more.")

    # More and fewer

    def add(self, strName: str) -> str:
        """Makes one more server on this computer and opens its window. Gives the name it got."""
        strClean = neighbours.add(strName)
        if not strClean:
            raise LinkError("Use letters, numbers, spaces or dashes for the name.")
        neighbours.open_window(strClean)
        self._wait(self._look())
        return strClean

    def link(self, strTyped: str) -> str:
        """Links a manager on another computer with the code it showed. Gives the name of its server."""
        return self._wait(self._link(read_code(strTyped)))

    async def _link(self, objCode: LinkCode) -> str:
        """Finds the address that works, and trades the code for a key."""
        async with aiohttp.ClientSession(headers=SITE_MARK, timeout=timeouts()) as objSession:
            strAddress, varPin = await self._first_that_answers(objSession, objCode)
            dicWith = {
                "id": objCode.strId,
                "secret": objCode.strSecret,
                "name": platform.node() or "Another manager",
                "version": __version__,
            }
            try:
                dicSaid = await fetch(objSession, "POST", f"{strAddress}/api/link/accept", dicWith, varPin)
            except (aiohttp.ClientError, OSError, TimeoutError) as excError:
                raise LinkError(words_for(excError)) from excError
        objKnown = Known(
            strId=secrets.token_hex(8),
            strName=str(dicSaid.get("title", ""))[:80],
            strAddress=strAddress,
            lstOthers=[strOne for strOne in objCode.tupAddresses if strOne != strAddress],
            strManager=str(dicSaid.get("id", "")),
            dblMade=time.time(),
        )
        await asyncio.to_thread(self.objBook.add, objKnown, str(dicSaid.get("key", "")))
        await self._look()
        self.objEngine.announce_event(Kind.PERSON, f"{objKnown.strName} is linked to this manager", strAddress)
        return objKnown.strName

    async def _first_that_answers(self, objSession: aiohttp.ClientSession, objCode: LinkCode) -> tuple[str, Pin]:
        """Tries all addresses of a code at the same time. The first that proves to be the right computer wins."""

        async def test(strAddress: str) -> tuple[str, Pin]:
            """One of them."""
            return strAddress, await pin(objSession, strAddress, objCode.strId, objCode.strSecret)

        lstTests = [asyncio.create_task(test(strAddress)) for strAddress in objCode.tupAddresses]
        excWorst: BaseException | None = None
        try:
            for objNext in asyncio.as_completed(lstTests):
                try:
                    return await objNext
                except (LinkError, aiohttp.ClientError, OSError, TimeoutError) as excError:
                    # A clear refusal says more than an address that nobody answers at.
                    if excWorst is None or isinstance(excError, LinkError):
                        excWorst = excError
        finally:
            for objTest in lstTests:
                objTest.cancel()
            await asyncio.gather(*lstTests, return_exceptions=True)
        raise LinkError(words_for(excWorst) if excWorst else "There is no address in this code.") from excWorst

    def unlink(self, strId: str) -> None:
        """Ends a link here. The other side is told when it can be reached."""
        self._wait(self._unlink(strId))

    async def _unlink(self, strId: str) -> None:
        """Says goodbye, and forgets the key."""
        strTitle, objLine = self._title(strId), self._dicLines.get(strId)
        if objLine is not None and objLine.enmReach is Reach.HERE:
            with contextlib.suppress(LinkError):
                await objLine.call("POST", "/api/link/end")
        self._objSharing.forget(strId)
        self._objInviting.forget(strId)
        await asyncio.to_thread(self.objBook.remove, strId)
        await self._drop(strId)
        self.objEngine.announce_event(Kind.PERSON, f"{strTitle} is no longer linked to this manager")

    def share_guests(self, strId: str, blnOn: bool) -> None:
        """Lets a server share its invited players, or stops that. Whoever is invited stays invited."""
        self.objBook.share_guests(strId, blnOn)
        if not blnOn:
            self._objInviting.forget(strId)
        self._dblSharedAt = 0.0
        self._changed()

    def share(self, strId: str, blnOn: bool) -> None:
        """Lets a server share its bans, or stops that. Nothing that was shared is taken back."""
        self.objBook.share(strId, blnOn)
        if not blnOn:
            self._objSharing.forget(strId)
        self._dblSharedAt = 0.0
        self._changed()

    def rename(self, strId: str, strName: str, strGroup: str) -> None:
        """Gives a server another name on this page, and puts it in a group."""
        self.objBook.rename(strId, strName)
        self.objBook.put(strId, strGroup)
        self._changed()

    # Jobs

    @property
    def busy(self) -> bool:
        """Says if a round is going on."""
        return self.objRound is not None and not self.objRound.over

    def begin(
        self,
        strJob: str,
        lstIds: list[str],
        dicWith: dict[str, Any] | None = None,
        intTogether: int = 1,
        *,
        blnStop: bool = True,
        intWatch: int = 0,
        blnBack: bool = True,
    ) -> Round:
        """Begins one job for these servers, in this order. Only one round goes on at a time."""
        if self.busy:
            raise LinkError("Another round is still going on. Wait for it, or stop it first.")
        if self._objLoop is None or not lstIds:
            raise LinkError("Select at least one server.")
        lstTurns = [Turn(strId, self._title(strId)) for strId in lstIds]
        self.objRound = Round(BY_ID[strJob], lstTurns, dict(dicWith or {}), intTogether, blnStop, intWatch, blnBack)
        # Kept here, because Python forgets a job that nobody holds on to.
        self._objPlay = asyncio.run_coroutine_threadsafe(self._begin(self.objRound), self._objLoop)
        self._changed()
        return self.objRound

    async def _begin(self, objRound: Round) -> None:
        """Plays the round, and writes down how it ended."""
        await play(objRound, self._dicLines, self._changed)
        if len(objRound.lstTurns) < 2:
            return
        strDetail = "\n".join(f"{objTurn.strName}: {objTurn.strNote or objTurn.enmStep}" for objTurn in objRound.lstTurns)
        strTitle = f"{objRound.objJob.strDoing} {len(objRound.lstTurns)} servers: {objRound.words}"
        if objRound.failed:
            self.objEngine.announce_event(Kind.TASK_FAILED, strTitle, strDetail, Level.WARNING)
        else:
            self.objEngine.announce_event(Kind.NOTE, strTitle, strDetail)

    def end_round(self) -> None:
        """Lets the servers that are busy finish, and begins no others."""
        if self.objRound is not None:
            self.objRound.blnStopped = True
            self._changed()

    def ask(self, strId: str, strWay: str, strPath: str, dicWith: dict[str, Any] | None = None) -> Any:
        """Asks one server something. The paths are those of the control panel."""
        return self._wait(self._need(strId).call(strWay, strPath, dicWith))

    # Between two of them

    def differences(self, strFrom: str, strTo: str, setParts: Collection[Part]) -> list[Difference]:
        """What is not the same."""
        return self._wait(differences(self._need(strFrom), self._need(strTo), setParts))

    def copy(self, strFrom: str, lstTo: list[str], setParts: Collection[Part]) -> str:
        """Gives other servers the settings or the mods of one. Says for each of them what happened."""

        async def one(strTo: str) -> str:
            """One of them. A failure does not keep the others from getting theirs."""
            try:
                strSaid = await copy(self._need(strFrom), self._need(strTo), setParts, Path(strFolder))
            except LinkError as excError:
                strSaid = str(excError)
            return f"{self._title(strTo)}: {strSaid}"

        async def all_of_them() -> list[str]:
            """Each after the other, so that a mistake is noticed early."""
            return [await one(strTo) for strTo in lstTo]

        with tempfile.TemporaryDirectory(prefix="xkpal-") as strFolder:
            return "\n".join(self._wait(all_of_them(), _COPY))

    def move(self, strFrom: str, strTo: str, intMinutes: int) -> Round:
        """Moves the world of one server to another one. It shows how far it is like a round does."""
        if self.busy:
            raise LinkError("Another round is still going on. Wait for it, or stop it first.")
        objFrom, objTo = self._need(strFrom), self._need(strTo)
        if self._objLoop is None or (strWhy := moving.problem(objFrom, objTo)):
            raise LinkError(strWhy if self._objLoop else "There is no connection to this server yet.")
        objTurn = Turn(strFrom, f"{self._title(strFrom)}, {self._title(strTo)}", Step.WORKING)
        objRound = self.objRound = Round(moving.MOVE, [objTurn])

        def note(strNote: str) -> None:
            """Shows what is being done now."""
            objTurn.strNote = strNote
            self._changed()

        async def all_of_it() -> None:
            """The move, and how it ended."""
            try:
                with tempfile.TemporaryDirectory(prefix="xkpal-") as strFolder:
                    strSaid = await moving.move(objFrom, objTo, intMinutes, Path(strFolder), note)
                objTurn.enmStep, objTurn.strNote = Step.DONE, strSaid
                if (objSpare := self.objBook.spare_of(strTo)) is not None and objSpare.strTo == strFrom:
                    # The world is home again.
                    objSpare.blnTook = False
                    await asyncio.to_thread(self.objBook.set_spare, strTo, objSpare)
                self.objEngine.announce_event(Kind.NOTE, f"World moved: {objTurn.strName}", strSaid, Level.GOOD)
            except LinkError as excError:
                objTurn.enmStep, objTurn.strNote = Step.FAILED, str(excError)
                strTitle = f"The world was not moved: {objTurn.strName}"
                self.objEngine.announce_event(Kind.TASK_FAILED, strTitle, str(excError), Level.WARNING)
            finally:
                objRound.dblEnded = time.time()
                self._changed()

        self._objPlay = asyncio.run_coroutine_threadsafe(all_of_it(), self._objLoop)
        self._changed()
        return objRound

    # Looking inside

    def open(self, strId: str) -> str:
        """Opens the window of a server here. For one elsewhere it gives the address to open in the browser."""
        if strId.startswith(HERE):
            neighbours.open_window(strId.removeprefix(HERE))
            return ""
        return self._wait(self._open_gateway(strId))

    async def _open_gateway(self, strId: str) -> str:
        """Makes the way in to a linked server's site."""
        objLine = self._need(strId)
        if objLine.enmReach is not Reach.HERE:
            raise LinkError(objLine.strProblem or "There is no connection to this server yet.")
        if strId not in self._dicGateways:
            self._dicGateways[strId] = Gateway(objLine)
        return await self._dicGateways[strId].open()


def create(objEngine: Engine) -> Servers:
    """Makes the feature."""
    return Servers(objEngine)
