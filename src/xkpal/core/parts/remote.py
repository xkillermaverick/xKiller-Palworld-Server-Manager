"""Reports to the website and carries out the seven things it may ask for."""

from __future__ import annotations

import logging
import platform
import re
import threading
import time
import uuid
from collections import deque
from typing import Any

from .. import ini, remote, vault
from ..engine import PROBLEMS, Busy, Engine, State
from ..events import Kind, Level
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..layout import SYSTEM
from ..remote import Order, Pairing, RemoteError, SignIn
from ..tasks import Task

logApp = logging.getLogger(__name__)

STATES = {
    State.RUNNING: "up",
    State.STOPPED: "down",
    State.STARTING: "starting",
    State.STOPPING: "stopping",
    State.INSTALLING: "updating",
}
DONE = {
    "start": "Started",
    "stop": "Stopped",
    "restart": "Restarted",
    "save": "Saved",
    "backup": "Backed up",
    "update": "Updated",
    "announce": "Shown to the players",
}
REMEMBERED = 500
_ADDRESS = re.compile(r"\d{1,3}(\.\d{1,3}){3}")
_FOLDER = re.compile(r"[A-Za-z]:[\\/]|\\\\|(^|\s)/\w")


def machine(objEngine: Engine) -> str:
    """A random name for this computer, made once."""
    objOptions = objEngine.settings.objRemote
    if not objOptions.strMachine:
        objOptions.strMachine = str(uuid.uuid4())
        objEngine.objStore.save()
    return objOptions.strMachine


def pair(objEngine: Engine, strCode: str) -> Pairing:
    """Swap a product key or a pair code for a token. Nothing is kept or reported until ``allow`` is called."""
    return remote.pair(strCode, machine(objEngine), _computer())


def ask_sign_in(objEngine: Engine) -> SignIn:
    """Opens a sign-in on the website for this computer."""
    return remote.ask_sign_in(machine(objEngine), _computer())


def _computer() -> str:
    """This computer's own name, so that its owner recognizes it on the website."""
    return (platform.node() or f"{SYSTEM} PC")[:60]


def allow(objEngine: Engine, objMade: Pairing, *, blnRemote: bool = True) -> None:
    """The person at this computer said yes. An account can also be signed in with remote control left off."""
    vault.put(machine(objEngine), objMade.strToken)
    # Order numbers belong to one key or code, so an earlier one's numbers no longer mean anything.
    _memory(objEngine).unlink(missing_ok=True)
    objEngine.settings.objRemote.strAccount = objMade.strAccount
    objEngine.settings.objRemote.strEnded = ""
    objEngine.settings.dicFeatures["remote"] = blnRemote
    objEngine.save_settings()


def refuse(objMade: Pairing) -> None:
    """The person said no, so the key or code is given back."""
    try:
        remote.leave(objMade.strToken)
    except RemoteError:
        logApp.info("The website could not be told that the key or code was refused")


def disconnect(objEngine: Engine) -> bool:
    """Take the key or code off this computer. False when the website could not be told."""
    strToken = vault.get(machine(objEngine))
    forget(objEngine)
    try:
        if strToken:
            remote.leave(strToken)
    except RemoteError as excError:
        return excError.intStatus == 401
    return True


def forget(objEngine: Engine) -> None:
    """Turns remote control off and deletes the token."""
    vault.forget(machine(objEngine))
    objEngine.settings.objRemote.strAccount = ""
    objEngine.settings.dicFeatures["remote"] = False
    objEngine.save_settings()


def _memory(objEngine: Engine):
    """The file with the orders that were already done."""
    return objEngine.objPaths.pthRoot / "remote-orders.json"


class Remote(BaseRuntime):
    """Reports to the website and carries out its orders, only after the user said yes."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads which orders were already done, so that none is done twice."""
        super().__init__(objEngine)
        self.blnConnected = False
        self.strProblem = ""
        self._objHalt = threading.Event()
        self._objSoon = threading.Event()
        self._thrWorker: threading.Thread | None = None
        self._lstWaiting: deque[Order] = deque()
        self._tupCurrent: tuple[Order, Task] | None = None
        varSaved = read_json(_memory(objEngine))
        # Results by order number, kept so an order that arrives twice is done once.
        self._dicResults: dict[str, dict[str, Any]] = varSaved if isinstance(varSaved, dict) else {}
        self._lstUnsent: list[int] = [
            int(strNumber) for strNumber, dicItem in self._dicResults.items() if not dicItem.get("sent")
        ]

    def start(self) -> None:
        """Starts reporting if there is a token."""
        if not self.objEngine.settings.objRemote.strAccount or not vault.get(machine(self.objEngine)):
            self.strProblem = "Sign in, or enter a product key or a pair code, to connect."
            return
        self._thrWorker = threading.Thread(target=self._run, name="remote", daemon=True)
        self._thrWorker.start()

    def stop(self) -> None:
        """Stops at once. Nothing more is sent."""
        self._objHalt.set()
        self._objSoon.set()
        if self._thrWorker is not None and self._thrWorker is not threading.current_thread():
            self._thrWorker.join(timeout=3)

    # Talking

    def _run(self) -> None:
        """Reports again and again, and waits longer after every failure."""
        dblWait = 20.0
        while not self._objHalt.is_set():
            try:
                dblPause = self._report()
                self.blnConnected, self.strProblem, dblWait = True, "", 20.0
            except RemoteError as excError:
                self.blnConnected, self.strProblem = False, str(excError)
                if self._objHalt.is_set():
                    return
                if excError.intStatus == 401:
                    self._removed()
                    return
                dblPause, dblWait = dblWait, min(300.0, dblWait * 2)
            except Exception:
                logApp.exception("Remote control failed once and will continue")
                dblPause = 60.0
            self._pause(dblPause)

    def _pause(self, dblSeconds: float) -> None:
        """Wait for the next report, doing the orders meanwhile. A finished order ends the wait."""
        dblUntil = time.monotonic() + dblSeconds
        while not self._objHalt.is_set() and (dblLeft := dblUntil - time.monotonic()) > 0:
            intBefore = len(self._lstUnsent)
            self._work()
            if len(self._lstUnsent) > intBefore and self.blnConnected and not self._lstWaiting and self._tupCurrent is None:
                return
            varBusy = self._tupCurrent is not None or self._lstWaiting
            self._objSoon.wait(min(dblLeft, 0.5) if varBusy else dblLeft)
            self._objSoon.clear()

    def _removed(self) -> None:
        """The website no longer accepts the token: turn off, delete it and say so."""
        self.strProblem = "The product key or pair code was removed on the website, so remote control was turned off."
        self.objEngine.settings.objRemote.strEnded = self.strProblem
        forget(self.objEngine)
        self.objEngine.announce_event(Kind.NOTE, "Remote control ended", self.strProblem, Level.WARNING)

    def _report(self) -> float:
        """Sends how the server is doing and takes in new orders."""
        lstSending = list(self._lstUnsent)
        lstDone = [
            {
                "id": intNumber,
                "ok": bool(self._dicResults[str(intNumber)]["ok"]),
                "text": str(self._dicResults[str(intNumber)]["text"]),
            }
            for intNumber in lstSending
        ]
        dblEvery, lstOrders = remote.report(vault.get(machine(self.objEngine)), self.servers(), lstDone)
        self._lstUnsent = [intNumber for intNumber in self._lstUnsent if intNumber not in lstSending]
        for intNumber in lstSending:
            self._dicResults[str(intNumber)]["sent"] = True
        setKnown = {objOrder.intId for objOrder in self._lstWaiting} | (
            {self._tupCurrent[0].intId} if self._tupCurrent else set()
        )
        for objOrder in lstOrders:
            if str(objOrder.intId) in self._dicResults:
                if objOrder.intId not in lstSending and objOrder.intId not in self._lstUnsent:
                    self._lstUnsent.append(objOrder.intId)
            elif objOrder.intId not in setKnown:
                self._lstWaiting.append(objOrder)
                setKnown.add(objOrder.intId)
        if lstSending:
            self._keep()
        return dblEvery

    def servers(self) -> list[dict[str, Any]]:
        """Everything that is ever told about this server."""
        objEngine, objNow = self.objEngine, self.objEngine.objSnapshot
        if objEngine.objLayout is None or objNow.enmState is State.NO_SERVER:
            return []
        strName = objNow.objInfo.strName if objNow.objInfo else ""
        if not strName and objEngine.objWorld:
            strName = ini.unquote(objEngine.objWorld.raw().get("ServerName", ""))
        return [
            {
                "id": self.server_id,
                "name": strName[:100] or "Palworld server",
                "state": STATES.get(objNow.enmState, "down"),
                "players": objNow.objMetrics.intPlayers if objNow.objMetrics else 0,
                "players_max": objNow.objMetrics.intMaxPlayers if objNow.objMetrics else 0,
                "build": objEngine.objLayout.installed_build(),
            }
        ]

    @property
    def server_id(self) -> str:
        """The name of this server on the website."""
        return self.objEngine.objPaths.strProfile or "main"

    # Doing

    def _work(self) -> None:
        """Moves the orders along: ends the finished one and starts the next."""
        if self._tupCurrent is not None:
            objOrder, objTask = self._tupCurrent
            if not objTask.objFinished.is_set():
                return
            self._tupCurrent = None
            self._finish(objOrder, not objTask.strProblem, objTask.strProblem or DONE[objOrder.strOrder])
        if not self._lstWaiting:
            return
        if self.objEngine.busy:
            return
        objOrder = self._lstWaiting.popleft()
        # Written down first, so closing the app part-way cannot make it happen twice.
        self._dicResults[str(objOrder.intId)] = {"ok": False, "text": "The app was closed before this finished."}
        self._keep()
        logApp.info("The website asked for %r on %r", objOrder.strOrder, objOrder.strServer)
        try:
            objTask = self._do(objOrder)
        except (Busy, RemoteError, *PROBLEMS) as excError:
            self._finish(objOrder, False, str(excError))
            return
        if objTask is None:
            self._finish(objOrder, True, DONE[objOrder.strOrder])
        else:
            self._tupCurrent = (objOrder, objTask)

    def _do(self, objOrder: Order) -> Task | None:
        """Carries out one order. Only the seven known ones are possible."""
        objEngine = self.objEngine
        if objOrder.strOrder not in DONE:
            raise RemoteError("This app does not do that.")
        if objOrder.strServer != self.server_id:
            raise RemoteError("There is no server with that name here.")
        intOnline = objEngine.objSnapshot.objMetrics.intPlayers if objEngine.objSnapshot.objMetrics else 0
        intWarn = objEngine.settings.objRemote.intWarnMinutes * 60 if intOnline else 0
        blnRunning = objEngine.objSnapshot.running
        match objOrder.strOrder:
            case "announce":
                strMessage = " ".join(objOrder.strText.split())[:200]
                if not strMessage:
                    raise RemoteError("There was no text to show.")
                objEngine.say(strMessage)
            case "save":
                objEngine.save_world()
            case "backup":
                return objEngine.back_up()
            case "start":
                return None if blnRunning else objEngine.start_server()
            case "stop":
                return objEngine.stop_server(intWarn, strReason="Asked for on the website") if blnRunning else None
            case "restart":
                strReason = "Asked for on the website"
                return objEngine.restart_server(intWarn, strReason=strReason) if blnRunning else objEngine.start_server()
            case "update":
                return objEngine.install_server(intSeconds=intWarn)
        return None

    def _finish(self, objOrder: Order, blnOk: bool, strMessage: str) -> None:
        """Writes down how an order ended, for the website."""
        if blnOk:
            self.objEngine.announce_event(Kind.NOTE, f"Website: {strMessage.lower()}")
        self._dicResults[str(objOrder.intId)] = {"ok": blnOk, "text": self.clean(strMessage)}
        self._lstUnsent.append(objOrder.intId)
        while len(self._dicResults) > REMEMBERED:
            strOldest = next(iter(self._dicResults))
            if int(strOldest) in self._lstUnsent:
                break
            self._dicResults.pop(strOldest)
        self._keep()

    def _keep(self) -> None:
        """Keeps the finished orders in a file."""
        write_json(_memory(self.objEngine), self._dicResults)

    def clean(self, strMessage: str) -> str:
        """Never let a folder, a network address or the admin password leave this computer."""
        strPassword = self.objEngine.objWorld.connection().strPassword if self.objEngine.objWorld else ""
        if _ADDRESS.search(strMessage) or _FOLDER.search(strMessage) or (strPassword and strPassword in strMessage):
            return "It did not work. The app on the server PC shows why."
        return strMessage[:200]


def create(objEngine: Engine) -> Remote:
    """Makes this feature for the engine."""
    return Remote(objEngine)
