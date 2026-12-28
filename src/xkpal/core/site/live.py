"""Brings changes to the browsers that are open, each only what its person may see."""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from ..engine import LogLine, Snapshot
from ..events import Event
from ..logs import LogTail
from ..transfers import TransfersChanged
from .answers.server import event_row, may_see, player_row, state_row

if TYPE_CHECKING:
    from .host import Caller, Host

WAITING = 400  # Messages kept for a browser that reads slowly. After that it misses some.
MOST_EARS = 12  # Pages one person can have open.
LOG_START = 300  # Lines of the server's log that are shown when the console opens.


class Ear:
    """One browser that listens."""

    def __init__(self, objCaller: Caller, objLoop: asyncio.AbstractEventLoop, *, blnLog: bool) -> None:
        """Remembers who it is and what they may see."""
        self.objCaller, self.blnLog = objCaller, blnLog
        self.objLine: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(WAITING)
        self._objLoop = objLoop

    def tell(self, strKind: str, varWhat: Any) -> None:
        """Puts a message in line, from any thread."""
        with contextlib.suppress(RuntimeError):
            self._objLoop.call_soon_threadsafe(self._put, strKind, varWhat)

    def _put(self, strKind: str, varWhat: Any) -> None:
        """Puts it in line. When the line is full, the oldest message goes."""
        if self.objLine.full():
            self.objLine.get_nowait()
        self.objLine.put_nowait((strKind, varWhat))


class Live:
    """Listens to the app and passes on what happens."""

    def __init__(self, objHost: Host) -> None:
        """Nobody listens yet."""
        self._objHost, self._objEngine = objHost, objHost.objEngine
        self._lckGuard = threading.Lock()
        self._lstEars: list[Ear] = []
        self._fncLeave = lambda: None
        self._objHalt = threading.Event()
        self._thrLog: threading.Thread | None = None

    def begin(self) -> None:
        """Starts listening to the app."""
        self._fncLeave = self._objEngine.objBus.subscribe(self._heard)

    def end(self) -> None:
        """Stops listening."""
        self._fncLeave()
        self._objHalt.set()
        self._objEngine.watch_players("site", False)

    @contextlib.contextmanager
    def listen(self, objCaller: Caller, *, blnLog: bool) -> Iterator[Ear]:
        """Adds a browser for as long as it is open. The game is only asked for its players while one is."""
        objEar = Ear(objCaller, asyncio.get_running_loop(), blnLog=blnLog)
        with self._lckGuard:
            lstMine = [objOne for objOne in self._lstEars if objOne.objCaller.objMember.strId == objCaller.objMember.strId]
            for objOld in lstMine[: max(0, len(lstMine) - MOST_EARS + 1)]:
                self._lstEars.remove(objOld)
            self._lstEars.append(objEar)
        self._objEngine.watch_players("site", True)
        self._tell_state([objEar], self._objEngine.objSnapshot)
        if blnLog:
            self._follow_log(objEar)
        try:
            yield objEar
        finally:
            with self._lckGuard:
                if objEar in self._lstEars:
                    self._lstEars.remove(objEar)
                blnNobody = not self._lstEars
            if blnNobody:
                self._objEngine.watch_players("site", False)

    # What the app says

    def _heard(self, varMessage: object) -> None:
        """Something happened in the app."""
        with self._lckGuard:
            lstEars = list(self._lstEars)
        if isinstance(varMessage, Snapshot):
            self._tell_state(lstEars, varMessage)
            return
        for objEar in lstEars:
            # Looked up each time, so that a right that was taken away counts at once.
            objPerson = self._objHost.person(objEar.objCaller.objMember)
            if isinstance(varMessage, Event) and may_see(varMessage, objPerson):
                objEar.tell("event", event_row(varMessage, objPerson))
            elif isinstance(varMessage, LogLine) and objEar.blnLog and objPerson.may("command"):
                objEar.tell("log", [varMessage.strText])
            elif isinstance(varMessage, TransfersChanged) and objPerson.may("files"):
                objEar.tell("transfers", {})

    def _tell_state(self, lstEars: list[Ear], objNow: Snapshot) -> None:
        """How the server is doing, and who plays. It is put together once, however many pages are open."""
        lstMay = [objEar for objEar in lstEars if self._objHost.person(objEar.objCaller.objMember).may("view")]
        if not lstMay:
            return
        dicState = state_row(self._objEngine, objNow)
        lstPlayers = None if objNow.tupPlayers is None else [player_row(objPlayer) for objPlayer in objNow.tupPlayers]
        for objEar in lstMay:
            objEar.tell("state", dicState)
            if lstPlayers is not None:
                objEar.tell("players", lstPlayers)

    def now(self, objCaller: Caller) -> dict[str, Any]:
        """The same for a browser that asks again and again, because it cannot listen."""
        objNow, objPerson = self._objEngine.objSnapshot, self._objHost.person(objCaller.objMember)
        if not objPerson.may("view"):
            return {}
        lstPlayers = None if objNow.tupPlayers is None else [player_row(objPlayer) for objPlayer in objNow.tupPlayers]
        return {"state": state_row(self._objEngine, objNow), **({} if lstPlayers is None else {"players": lstPlayers})}

    # The server's log

    def _follow_log(self, objEar: Ear) -> None:
        """Shows the end of the log, and starts reading it when nobody did yet."""
        objProcess = self._objEngine.objProcess
        _blnFresh, lstLines = LogTail().read(objProcess.pthLogFile if objProcess else None)
        objEar.tell("log", self._clean(lstLines[-LOG_START:]))
        with self._lckGuard:
            if self._thrLog is None or not self._thrLog.is_alive():
                self._thrLog = threading.Thread(target=self._read_log, name="site-log", daemon=True)
                self._thrLog.start()

    def _read_log(self) -> None:
        """Reads what is new every second, for as long as somebody looks at it."""
        objTail, dblFetched, pthBefore = LogTail(intFirstRead=0), 0.0, None
        while not self._objHalt.wait(1):
            with self._lckGuard:
                lstEars = [objEar for objEar in self._lstEars if objEar.blnLog]
                if not lstEars:
                    self._thrLog = None
                    return
            objProcess = self._objEngine.objProcess
            if objProcess is None:
                continue
            # Another program may keep the server's words. It is asked less often, because asking takes a moment.
            if objProcess.blnKept and time.monotonic() - dblFetched > 4:
                dblFetched = time.monotonic()
                with contextlib.suppress(OSError, RuntimeError):
                    objProcess.freshen_log()
            blnFresh, lstLines = objTail.read(objProcess.pthLogFile)
            for objEar in lstEars:
                if blnFresh and pthBefore is not None:
                    objEar.tell("log-new", {})
                if lstLines and self._objHost.person(objEar.objCaller.objMember).may("command"):
                    objEar.tell("log", self._clean(lstLines))
            pthBefore = objProcess.pthLogFile

    def _clean(self, lstLines: list[str]) -> list[str]:
        """Takes passwords out of the log. The server prints its own start line, which can hold them."""
        objWorld = self._objEngine.objWorld
        lstSecret = []
        if objWorld is not None:
            from .. import ini
            from ..catalog import SECRET_KEYS

            dicValues = objWorld.raw(blnIncludeWaiting=False)
            lstSecret = [ini.unquote(dicValues.get(strKey, "")) for strKey in SECRET_KEYS]
        for strSecret in lstSecret:
            if len(strSecret) > 3:
                lstLines = [strLine.replace(strSecret, "•••") for strLine in lstLines]
        return lstLines
