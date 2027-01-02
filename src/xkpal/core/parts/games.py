"""The servers of other games: the list of them, and which folder and which ports a new one gets."""

from __future__ import annotations

import copy
import logging
import re
import secrets
import shutil
import string
import threading
from pathlib import Path
from uuid import uuid4

from ..engine import Engine
from ..features import BaseRuntime
from ..files import folder_size, remove_tree
from ..games import catalog, fetch, finding, sheets, words, worlds
from ..games.profiles import Profiles
from ..games.ranks import Ranks, group
from ..games.server import OFF, RULES, GameError, GameServer
from ..settings import GameServerSettings, GameServersSettings
from ..tasks import Task

logApp = logging.getLogger(__name__)

_STEP, _TRIES = 10, 200
_LOOK_EVERY = 0.5
_SPARE = 1024**3  # What stays free on the disk after a copy.


class Games(BaseRuntime):
    """Looks after every one of them."""

    def __init__(self, objEngine: Engine) -> None:
        """Finds those again that still run."""
        super().__init__(objEngine)
        self.pthOwn = objEngine.objPaths.pthRoot / "games"
        self.dicServers: dict[str, GameServer] = {}
        self._dicRanks: dict[str, Ranks] = {}
        self._lckRanks = threading.Lock()
        self.objProfiles = Profiles(
            self.pthOwn / "profiles.json",
            lambda strName: objEngine.objSecrets.get(strName) or "",
            lambda fncWork: objEngine.background(fncWork, "profiles"),
        )
        self.lckSteam = threading.Lock()
        self._evtEnd = threading.Event()
        self._read()

    @property
    def options(self) -> GameServersSettings:
        """What the user chose."""
        return self.objEngine.settings.objGames

    def ranks(self, objGame: catalog.Game) -> Ranks:
        """The ranks that the servers of a game share."""
        strGroup = group(objGame.strId)
        with self._lckRanks:
            if strGroup not in self._dicRanks:
                self._dicRanks[strGroup] = Ranks(self.pthOwn / f"ranks-{strGroup}.json")
            return self._dicRanks[strGroup]

    def _read(self) -> None:
        """Takes over the list from the settings."""
        dicNew = {}
        for objOwn in self.options.lstServers:
            objGame = catalog.own(objOwn.dicOwn) if objOwn.dicOwn else catalog.of(objOwn.strGame)
            if objGame is None or not objOwn.strId:
                continue
            objServer = self.dicServers.get(objOwn.strId)
            if objServer is None or objServer.objOwn is not objOwn:
                objServer = GameServer(self, objOwn, objGame)
            dicNew[objOwn.strId] = objServer
        for objServer in self.dicServers.values():
            if objServer not in dicNew.values():
                objServer.objCare.close()
        self.dicServers = dicNew

    def start(self) -> None:
        """Brings back those that somebody wants to run."""
        self._evtEnd.clear()
        threading.Thread(target=self._ward, name="games-ward", daemon=True).start()
        for objServer in self.dicServers.values():
            if objServer.objOwn.blnOn and objServer.strState == OFF and not objServer.objOwn.blnAsleep:
                objServer.want(True)

    def stop(self) -> None:
        """Nobody looks any more. The servers go on, like the one of Palworld does."""
        self._evtEnd.set()
        for objServer in self.dicServers.values():
            objServer.objCare.close()

    def _ward(self) -> None:
        """Looks twice a second if somebody got in. That is too often for the turns that everything else gets."""
        while not self._evtEnd.wait(_LOOK_EVERY):
            for objServer in list(self.dicServers.values()):
                try:
                    objServer.ward()
                except Exception:
                    logApp.exception("The watch over %s failed", objServer.objOwn.strName)

    def reload(self) -> None:
        """Takes over what changed."""
        self._read()

    def tick(self, dblNow: float) -> None:
        """Every one gets its turn."""
        for objServer in list(self.dicServers.values()):
            objServer.tick(dblNow)

    def new_password(self) -> str:
        """A password that every game takes: letters and numbers only."""
        strSigns = string.ascii_letters + string.digits
        return "".join(secrets.choice(strSigns) for _intSign in range(20))

    # A new one

    def folder_for(self, objGame: catalog.Game) -> Path:
        """Where a new server goes, when nobody chose a folder."""
        strName = re.sub(r"[^A-Za-z0-9 -]+", "", objGame.strName).strip() or objGame.strId
        pthAll = self.pthOwn / "servers"
        return next(pthAll / strTry for strTry in self._tries(strName) if not (pthAll / strTry).exists())

    @staticmethod
    def _tries(strName: str) -> list[str]:
        """A name, and the same with numbers behind it."""
        return [strName, *(f"{strName} {intAt}" for intAt in range(2, 1000))]

    def name_for(self, strName: str) -> str:
        """A name that no other one has."""
        setTaken = {objOwn.strName for objOwn in self.options.lstServers}
        return next(strTry for strTry in self._tries(strName) if strTry not in setTaken)

    def _ports(self) -> set[int]:
        """Every port the servers here use."""
        setTaken = {objOther.talk_port for objOther in self.dicServers.values()}
        for objOther in self.dicServers.values():
            dicChosen = objOther.objOwn.dicChosen
            setTaken |= {words.port(objOther.objGame, objPort.strRef, dicChosen) for objPort in objOther.objGame.ports}
        objLaunch = self.objEngine.settings.objServer.objLaunch
        return setTaken | {objLaunch.intPort}

    def _free_ports(self, objGame: catalog.Game) -> dict[str, str]:
        """Ports that no other server here has."""
        setTaken, dicTry = self._ports(), dict[str, str]()
        for intAt in range(_TRIES):
            dicTry = {
                f"${objPort.strRef}": str(objPort.intPort + intAt * _STEP)
                for objPort in objGame.ports
                if intAt and not objPort.strOf and objPort.intPort + intAt * _STEP < 65536
            }
            if setTaken.isdisjoint(words.port(objGame, objPort.strRef, dicTry) for objPort in objGame.ports):
                break
        return dicTry

    def add(
        self,
        objGame: catalog.Game,
        strName: str,
        strFolder: str,
        *,
        blnAgreed: bool = False,
        strAccount: str = "",
        dicOwn: dict[str, str] | None = None,
    ) -> GameServer:
        """Puts a server on the list. What lies in its folder already is taken over as it is.

        ``dicOwn`` is what its host says about a game that the app does not know.
        """
        if dicOwn and (strWhy := catalog.wrong(dicOwn)):
            raise GameError(strWhy)
        pthRoot = Path(strFolder).expanduser() if strFolder else self.folder_for(objGame)
        if not pthRoot.is_absolute():
            raise GameError("Choose a folder.")
        pthData = self.objEngine.objPaths.pthRoot.resolve()
        if pthData.is_relative_to(pthRoot.resolve()) or (
            pthRoot.resolve().is_relative_to(pthData) and not self._ours(pthRoot)
        ):
            raise GameError("The app keeps its own files there.")
        if not objGame.program:
            raise GameError(f"There is no server of {objGame.strName} for this system.")
        blnThere = (pthRoot / objGame.program).is_file()
        if not blnThere and not objGame.installs:
            raise GameError(f"There is no server of {objGame.strName} in this folder.")
        if not blnThere and pthRoot.is_dir() and any(pthRoot.iterdir()):
            raise GameError("There is something else in this folder. Choose an empty one.")
        if any(Path(objOwn.strFolder) == pthRoot for objOwn in self.options.lstServers):
            raise GameError("This server is on the list already.")
        if objGame.strId in RULES and not blnAgreed and not fetch.agreed(pthRoot / objGame.text("in")):
            raise GameError("Agree to the rules of Minecraft first.")
        pthRoot.mkdir(parents=True, exist_ok=True)
        if objGame.strId in RULES and blnAgreed:
            fetch.agree(pthRoot / objGame.text("in"))
        dicTheirs = sheets.theirs(objGame, pthRoot) if blnThere else {}
        dicSecrets = {objField.strId for objField in objGame.fields if objField.strKind == "secret"}
        dicChosen = {
            strId: strIs for strId, strIs in dicTheirs.items() if strId not in dicSecrets and strId != catalog.PASSWORD
        }
        if not any(strId.startswith("$") and strId != catalog.MOST for strId in dicChosen):
            dicChosen |= self._free_ports(objGame)
        objOwn = GameServerSettings(
            strId=uuid4().hex[:12],
            strGame=objGame.strId,
            strName=" ".join(strName.split())[:60] or self.name_for(objGame.strName),
            strFolder=str(pthRoot),
            dicChosen=dicChosen,
            strAccount=strAccount,
            dicOwn=dicOwn or {},
        )
        for strId in dicSecrets & dicTheirs.keys():
            self.objEngine.objSecrets.set(f"game {objOwn.strId} {strId}", dicTheirs[strId])
        if strPassword := dicTheirs.get(catalog.PASSWORD):
            self.objEngine.objSecrets.set(f"game {objOwn.strId} {catalog.PASSWORD}", strPassword)
        self.options.lstServers.append(objOwn)
        self._read()
        self.objEngine.save_settings()
        return self.dicServers[objOwn.strId]

    def explain(self, objServer: GameServer, dicOwn: dict[str, str]) -> None:
        """Takes over what somebody changed about a game that is not on the list."""
        if strWhy := catalog.wrong(dicOwn):
            raise GameError(strWhy)
        if objServer.objRunner.running or objServer.objTask is not None:
            raise GameError("Stop it first.")
        objServer.objCare.close()
        objServer.objOwn.dicOwn, objServer.objOwn.strGame = dicOwn, catalog.own(dicOwn).strId
        self.dicServers.pop(objServer.objOwn.strId, None)
        self._read()
        self.objEngine.save_settings()

    def copy(self, objServer: GameServer) -> bool:
        """Makes another one like it: its files, its world, its mods, its settings and its passwords, on free ports."""
        if objServer.objRunner.running or not objServer.there:
            raise GameError("Stop it first." if objServer.there else "It is not installed yet.")
        if objServer.worlds and not objServer.worlds.is_relative_to(objServer.root):
            raise GameError("Its world is not in its folder, so the copy would play in the same one.")
        objGame, objOld = objServer.objGame, objServer.objOwn
        pthRoot = self.folder_for(objGame)

        def work(objTask: Task) -> None:
            """Copies the files. Only a complete copy gets on the list."""
            objTask.update("Copying", blnCanCancel=True)
            pthRoot.parent.mkdir(parents=True, exist_ok=True)
            intSize = folder_size(objServer.root)
            if shutil.disk_usage(pthRoot.parent).free < intSize + _SPARE:
                raise GameError("There is not enough room on the disk for a copy.")
            intDone = 0

            def one(strFrom: str, strTo: str) -> str:
                """One file, unless somebody stopped it."""
                nonlocal intDone
                objTask.check()
                shutil.copy2(strFrom, strTo)
                intDone += Path(strTo).stat().st_size
                objTask.update(dblPercent=min(intDone * 100 / max(intSize, 1), 100.0))
                return strTo

            try:
                shutil.copytree(objServer.root, pthRoot, symlinks=True, copy_function=one)
            except BaseException:
                remove_tree(pthRoot)
                raise
            self._take_copy(objServer, objOld, pthRoot)

        return objServer.begin("Copying", work)

    def _take_copy(self, objServer: GameServer, objOld: GameServerSettings, pthRoot: Path) -> None:
        """Puts a copy on the list. What belongs to the first one alone stays there."""
        objGame, objNew = objServer.objGame, copy.deepcopy(objOld)
        objNew.strId, objNew.strName = uuid4().hex[:12], self.name_for(objOld.strName)
        objNew.strFolder, objNew.strChannel, objNew.lstBanLater = str(pthRoot), "", []
        objNew.blnOn = objNew.blnAsleep = objNew.blnWebsite = False
        setPorts = {f"${objPort.strRef}" for objPort in objGame.ports}
        dicKept = {strId: strIs for strId, strIs in objNew.dicChosen.items() if strId not in setPorts}
        objNew.dicChosen = dicKept | self._free_ports(objGame)
        for objField in objGame.fields:
            if objField.strKind == "secret" and (strIs := self.objEngine.objSecrets.get(objServer.secret(objField.strId))):
                self.objEngine.objSecrets.set(f"game {objNew.strId} {objField.strId}", strIs)
        # Which loader its mods have. Its ranking, its log and its signs are about the players of the first one.
        pthNotes = objServer.own / "loader.json"
        if pthNotes.is_file():
            (self.pthOwn / objNew.strId).mkdir(parents=True, exist_ok=True)
            shutil.copy2(pthNotes, self.pthOwn / objNew.strId / pthNotes.name)
        self.options.lstServers.append(objNew)
        self._read()
        self.objEngine.save_settings()

    def spread(self, objFrom: GameServer, strWhat: str, strName: str, strWhy: str = "") -> None:
        """A ban, or its end, on every server of the same game whose host wants that."""
        if objFrom.objOwn.strBans != "all":
            return
        for objServer in list(self.dicServers.values()):
            if (
                objServer is not objFrom
                and objServer.objOwn.strBans == "all"
                and objServer.objGame.text(strWhat)
                and group(objServer.objGame.strId) == group(objFrom.objGame.strId)
            ):
                objServer.follow(strWhat, strName, strWhy)
        self.objEngine.save_settings()

    def remove(self, objServer: GameServer, *, blnFiles: bool) -> None:
        """Takes one off the list. Its backups always stay, and its folder unless somebody wants it gone."""
        if objServer.objRunner.running or objServer.objTask is not None:
            raise GameError("Stop it first.")
        objOwn = objServer.objOwn
        if blnFiles and not self._ours(objServer.root):
            raise GameError("The app did not make this folder, so it does not delete it.")
        self.options.lstServers = [objOne for objOne in self.options.lstServers if objOne.strId != objOwn.strId]
        objTimes = self.objEngine.settings.objTimetable
        objTimes.lstPlans = [objPlan for objPlan in objTimes.lstPlans if objPlan.strServer != objOwn.strId]
        self._read()
        self.objEngine.save_settings()
        for strId in (
            catalog.PASSWORD,
            *(objField.strId for objField in objServer.objGame.fields if objField.strKind == "secret"),
        ):
            self.objEngine.objSecrets.set(objServer.secret(strId), "")
        shutil.rmtree(objServer.own, ignore_errors=True)
        if blnFiles and objServer.root.is_dir():
            remove_tree(objServer.root)

    def _ours(self, pthRoot: Path) -> bool:
        """Says if the app made this folder."""
        return pthRoot.resolve().parent == (self.pthOwn / "servers").resolve()

    def may_delete(self, objServer: GameServer) -> bool:
        """Says if its folder can be deleted with it."""
        return self._ours(objServer.root) and objServer.root.is_dir()

    def find(self) -> list[finding.Place]:
        """Servers on this computer that are not on the list yet."""
        return finding.look([objServer.root for objServer in self.dicServers.values()])

    def folders(self) -> list[Path]:
        """Every folder that a service has to be able to write to."""
        lstAll = [objServer.root for objServer in self.dicServers.values()]
        return [
            *lstAll,
            *(pthOne for objOne in self.dicServers.values() if (pthOne := worlds.folder(objOne.objGame, objOne.root))),
        ]


def create(objEngine: Engine) -> Games:
    """Makes the feature."""
    return Games(objEngine)
