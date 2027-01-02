"""Reports to the website and carries out the seven things it may ask for.

Servers of other games are told only when somebody turned that on for each of them.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import deque
from typing import Any

from .. import account, actions, ini, remote
from ..engine import PROBLEMS, Busy, Engine, State
from ..events import Kind
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..games import server as gameserver
from ..games.ranks import group
from ..games.talking import TalkError
from ..remote import Order, RemoteError
from ..tasks import Task
from ..whom import asked_by

logApp = logging.getLogger(__name__)

STATES = {
    State.RUNNING: "up",
    State.STOPPED: "down",
    State.STARTING: "starting",
    State.STOPPING: "stopping",
    State.INSTALLING: "updating",
}
GAME_STATES = {
    gameserver.ON: "up",
    gameserver.OFF: "down",
    gameserver.STARTING: "starting",
    gameserver.STOPPING: "stopping",
}
# Before the number of a server of another game, so that it is never taken for one of Palworld.
GAME = "game:"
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


def ranking(objServer: gameserver.GameServer) -> list[dict[str, Any]]:
    """The best ones on a server, for the website."""
    return [
        {
            "name": objOne.strName[:80],
            # A guess about somebody new stays here.
            "rank": objOne.intRank if objOne.intRated else 0,
            "mmr": objOne.intXp if objOne.intRated else 0,
            "level": objOne.level,
            "rounds": objOne.intRounds,
            "wins": objOne.intWins,
            "game_rank": objOne.strGameRank,
            "on": objOne.strFrom,
        }
        for objOne in objServer.objLadder.best(100)
    ]


def _memory(objEngine: Engine):
    """The file with the orders that were already done."""
    return objEngine.objPaths.pthRoot / "remote-orders.json"


class Remote(BaseRuntime):
    """Reports to the website and carries out its orders, for the one account that the user here allowed."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads which orders were already done, so that none is done twice."""
        super().__init__(objEngine)
        self.blnConnected = False
        self.strProblem = ""
        self._objHalt = threading.Event()
        self._objSoon = threading.Event()
        self._thrWorker: threading.Thread | None = None
        self._strToken = ""
        self._lstWaiting: deque[Order] = deque()
        self._tupCurrent: tuple[Order, Task] | None = None
        # The ranking of each server as the website has it. It is only sent again when it changed.
        self._dicRanks: dict[str, str] = {}
        varSaved = read_json(_memory(objEngine))
        # Results by order number, kept so an order that arrives twice is done once.
        self._dicResults: dict[str, dict[str, Any]] = varSaved if isinstance(varSaved, dict) else {}
        self._lstUnsent: list[int] = [
            int(strNumber) for strNumber, dicItem in self._dicResults.items() if not dicItem.get("sent")
        ]

    def _ready(self) -> tuple[str, str]:
        """The sign-in to report with, and what is missing when it cannot be used."""
        objOptions = self.objEngine.settings.objRemote
        strAccount = objOptions.objAccount.strAccount
        if not strAccount:
            return "", "Sign in to use this."
        if objOptions.strAllowed != strAccount:
            return "", f"{strAccount} is not allowed to control this app. Turn this off and on."
        if objOptions.blnOffline:
            return "", "Offline mode is on, so the website cannot control this app."
        if strHacked := self.objEngine.objWebsite.hacked:
            return "", strHacked
        if objOptions.objAccount.strRefused:
            return "", objOptions.objAccount.strRefused
        if not objOptions.blnWebsiteCan:
            return "", "The website cannot control this app yet. This starts by itself once it can."
        if not (strToken := account.token(self.objEngine, account.SIGN_IN)):
            return "", "The sign-in could not be read from the password store. Sign out and in again."
        return strToken, ""

    def start(self) -> None:
        """Starts reporting when somebody is signed in, was allowed to, and the website is ready for it."""
        self._strToken, self.strProblem = self._ready()
        if self._strToken:
            # Each worker has its own sign to stop, so one that still waits for the website cannot wake up again.
            self._objHalt = threading.Event()
            self._thrWorker = threading.Thread(target=self._run, args=(self._objHalt,), name="remote", daemon=True)
            self._thrWorker.start()

    def reload(self) -> None:
        """Starts or stops when somebody signed in or out, or when the website changed its mind."""
        if self._thrWorker is not None and self._thrWorker.is_alive() and self._ready()[0] == self._strToken:
            return
        self.stop()
        self.start()

    def stop(self) -> None:
        """Stops at once. Nothing more is sent."""
        self._objHalt.set()
        self._objSoon.set()
        if self._thrWorker is not None and self._thrWorker is not threading.current_thread():
            self._thrWorker.join(timeout=3)
        self._thrWorker, self.blnConnected = None, False

    # Talking

    def _run(self, objHalt: threading.Event) -> None:
        """Reports again and again, and waits longer after every failure."""
        dblWait = 20.0
        while not objHalt.is_set():
            try:
                dblPause = self._report()
                self.blnConnected, self.strProblem, dblWait = True, "", 20.0
            except RemoteError as excError:
                self.blnConnected, self.strProblem = False, str(excError)
                if objHalt.is_set():
                    return
                if excError.intStatus == 401:
                    # The website signed this computer out. That deletes the token and turns this off.
                    account.forget(self.objEngine, account.SIGN_IN, excError.strWebsite or account.SIGNED_OUT)
                    return
                dblPause, dblWait = dblWait, min(300.0, dblWait * 2)
            except Exception:
                logApp.exception("Remote control failed once and will continue")
                dblPause = 60.0
            self._pause(dblPause, objHalt)

    def _pause(self, dblSeconds: float, objHalt: threading.Event) -> None:
        """Wait for the next report, doing the orders meanwhile. A finished order ends the wait."""
        dblUntil = time.monotonic() + dblSeconds
        while not objHalt.is_set() and (dblLeft := dblUntil - time.monotonic()) > 0:
            intBefore = len(self._lstUnsent)
            self._work()
            if len(self._lstUnsent) > intBefore and self.blnConnected and not self._lstWaiting and self._tupCurrent is None:
                return
            varBusy = self._tupCurrent is not None or self._lstWaiting
            self._objSoon.wait(min(dblLeft, 0.5) if varBusy else dblLeft)
            self._objSoon.clear()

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
        dicRanks = {objServer.objOwn.strId: json.dumps(ranking(objServer)) for objServer in self._games()}
        dicShared, dicParcels = self._shared(), dict[str, dict[str, Any]]()
        for strGroup, lstServers in dicShared.items():
            # Who was banned for the rank may have another one by now, won on another computer.
            itrHere = (
                strName for objServer in lstServers for strName in [*objServer.objOwn.lstRankBanned, *objServer.names]
            )
            objRanks = lstServers[0].shared_ranks()
            dicParcels[strGroup] = objRanks.parcel(itrHere) | {"name": lstServers[0].objGame.strName}
        dblEvery, lstOrders, dblSettings, dicSaid = remote.report(self._strToken, self.servers(), lstDone, dicParcels)
        self._dicRanks = dicRanks
        for strGroup, lstServers in dicShared.items():
            if isinstance(dicAnswer := dicSaid.get(strGroup), dict):
                lstServers[0].shared_ranks().heard(dicParcels[strGroup], dicAnswer)
        self.objEngine.objWebsite.hear(dblSettings)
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
        """Everything that is ever told about the servers here."""
        return [*self._palworld(), *map(self._told, self._games())]

    def _games(self) -> list[gameserver.GameServer]:
        """The servers of other games that the website may show. It takes twenty servers in all."""
        objPart = self.objEngine.objFeatures.get("games")
        lstAll = list(objPart.dicServers.values()) if objPart is not None else []
        return [objServer for objServer in lstAll if objServer.objOwn.blnWebsite][:19]

    def _shared(self) -> dict[str, list[gameserver.GameServer]]:
        """Those that share the rank of their players, by the name of the group."""
        dicAll: dict[str, list[gameserver.GameServer]] = {}
        for objServer in self._games():
            if objServer.objOwn.blnOneRank and objServer.objOwn.blnLadder:
                dicAll.setdefault(group(objServer.objGame.strId), []).append(objServer)
        return dicAll

    def _told(self, objServer: gameserver.GameServer) -> dict[str, Any]:
        """What is told about one of them: how it is, and its ranking when that changed."""
        dicSaid = {
            "id": GAME + objServer.objOwn.strId,
            "name": objServer.objOwn.strName[:100] or objServer.objGame.strName,
            "state": GAME_STATES.get(objServer.strState, "down"),
            "players": objServer.players if objServer.strState == gameserver.ON else 0,
            "players_max": objServer.most,
            "build": "",
            "game": objServer.objGame.strId,
            "game_name": objServer.objGame.strName,
            "group": group(objServer.objGame.strId),
            "rank_low": objServer.objOwn.intRankLow,
            "rank_high": objServer.objOwn.intRankHigh,
        }
        lstRanks = ranking(objServer)
        if self._dicRanks.get(objServer.objOwn.strId) != json.dumps(lstRanks):
            dicSaid["ranks"] = lstRanks
        return dicSaid

    def _palworld(self) -> list[dict[str, Any]]:
        """The Palworld server, when there is one."""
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
            with asked_by(f"{self.objEngine.settings.objRemote.strAllowed}, on the website"):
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
        if objOrder.strOrder in objEngine.settings.objRemote.lstRefused:
            raise RemoteError("That was switched off in the app on the server's computer.")
        if objOrder.strServer.startswith(GAME):
            return self._do_game(objOrder)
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

    def _do_game(self, objOrder: Order) -> Task | None:
        """The same for a server of another game."""
        objServer = next((objOne for objOne in self._games() if GAME + objOne.objOwn.strId == objOrder.strServer), None)
        if objServer is None:
            raise RemoteError("There is no server with that name here.")
        if objOrder.strOrder == "save":
            raise RemoteError("This app does not do that.")
        try:
            if objOrder.strOrder == "announce":
                objServer.say(" ".join(objOrder.strText.split())[:200])
            else:
                actions.do_with(objServer, objOrder.strOrder)
        except (TalkError, actions.ActionError) as excError:
            raise RemoteError(str(excError)) from excError
        return objServer.objTask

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
