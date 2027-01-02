"""One server of another game, from its start to its end: what it says, who plays, its settings and its backups.

Anything slow is a job. A server does one job at a time, in a thread of its own, so that one that hangs holds up nobody.
"""

from __future__ import annotations

import contextlib
import logging
import re
import shutil
import socket
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .. import addresses, programs
from ..download import DownloadError
from ..events import Kind, Level
from ..files import from_row, read_json, remove_tree, to_row, write_json
from ..hosting.kit import KitError
from ..layout import WINDOWS
from ..process import LaunchError, Usage
from ..schedule import WEEKDAYS, next_daily
from ..settings import GameServerSettings
from ..steamcmd import SteamError, installed
from ..tasks import Cancelled, Task
from ..text import count, size, when
from ..websites import copies, ports
from . import (
    asking,
    care,
    fence,
    fetch,
    halo2,
    helper,
    houserules,
    ladder,
    listening,
    loaders,
    manners,
    mining,
    neighbours,
    profiles,
    ranks,
    rating,
    reasons,
    sapp,
    sheets,
    signs,
    talking,
    votes,
    warding,
    words,
    workshop,
    worlds,
)
from .catalog import MOST, PASSWORD, Field, Game
from .mods import Mods
from .runner import Runner

if TYPE_CHECKING:
    from ..parts.games import Games

logApp = logging.getLogger(__name__)

OFF, STARTING, ON, STOPPING = "Off", "Starting", "Running", "Stopping"
ASLEEP = "Asleep"  # Off, and whoever wants to join wakes it.
# What can go wrong here, each with words the user can read.
PROBLEMS = (
    fetch.FetchError,
    talking.TalkError,
    LaunchError,
    SteamError,
    KitError,
    DownloadError,
    programs.ProgramError,
    OSError,
)
# Games that only start once somebody agreed to the rules of Minecraft.
RULES = frozenset(care.MINECRAFT)
RULES_PAGE = "https://aka.ms/MinecraftEULA"

_ROOM = 500 * 1024**2  # No server is started with less than this on the disk.
_DIG_EVERY = 300  # Seconds between two looks at what was mined. The server writes it down that often.
_LONGEST_SAID = 200  # Letters of a line from Discord.
_ASK_EVERY = 15
_LEVEL_EVERY = 600  # Seconds before the game is asked again for the level of the same character.
_ASKS_AGAIN = 30.0  # Seconds before the same player hears their rank once more.
_SURELY_ON = 45  # Seconds after which one that says nothing counts as running.
_TRIES, _TRY_TIME = 3, 15 * 60
_FORCED = 15
_LINES = 500
_SIGNS = 500
# Minutes before a restart at which the players hear of it.
_WARN = (10, 5, 1)
_TALK_PORT = re.compile(r"RCON|RemoteAdmin|Telnet|BattlEye|ConsolePort|AdminPort", re.IGNORECASE)


class GameError(LaunchError):
    """Why something cannot be done with a server now."""


class GameServer:
    """One server on the list."""

    def __init__(self, objPart: Games, objOwn: GameServerSettings, objGame: Game) -> None:
        """Finds it again when it still runs from before."""
        self.objPart, self.objEngine, self.objOwn, self.objGame = objPart, objPart.objEngine, objOwn, objGame
        self.objRunner = Runner(objGame, self.root, self.own)
        self.strState = ON if self.objRunner.running else OFF
        self.strProblem = ""
        # What it started that no server starts.
        self.strStrange = ""
        self._objWatch = warding.Watch()
        # Signs of cheating, read when the first one comes, and what was advised about whom.
        self._lstSigns: list[signs.Sign] | None = None
        self._dicAdvised: dict[str, str] = {}
        # When the timetable closes it, and for what.
        self._tupClosing: tuple[float, str] | None = None
        # Its world was damaged, so somebody has to decide.
        self.blnHurt = False
        self.objTask: Task | None = None
        self._lckJob = threading.Lock()
        self._lckHear = threading.Lock()
        # For its channel on Discord: who said what, and what came from there.
        self.lstNews: deque[tuple[str, str]] = deque(maxlen=60)
        self._lstPassed: deque[str] = deque(maxlen=10)
        # What the app said there lately.
        self._lstSaid: deque[str] = deque(maxlen=20)
        # Who came from where, and how many diamonds and stones somebody had at the last look.
        self._objNeighbours = neighbours.Neighbours(self.own / "addresses.json")
        self._dicMined: dict[str, tuple[int, int]] = {}
        self._dblDug = 0.0
        self._objEar: listening.Ear | None = None
        self._objNotes = sapp.Notes(self.root) if objOwn.strGame in sapp.GAMES else None
        self._objHelper = helper.Helper(self.own / "helper.json")
        self.lstLines: deque[str] = deque(self.objRunner.last(_LINES), maxlen=_LINES)
        # What a job waits for in the log.
        self._lstHeard: list[str] = []
        self.objNow: asking.Now | None = None
        self.objLadder = ladder.Ladder(self.own / "ladder.json", self.shared_ranks, objOwn)
        self._dicAsked: dict[str, float] = {}
        self._lstBanned = list(objOwn.lstRankBanned)
        self._objManners = manners.Manners(objOwn, self._mind, self.objLadder.of)
        # Who is there as far as the log says, and since when.
        self.dicHere: dict[str, tuple[str, float]] = {}
        # The Steam account and the shop or console of whoever joined, and the level of their character, by name.
        self._dicAccounts: dict[str, tuple[str, str]] = {}
        self._dicLevels: dict[str, tuple[int, float]] = {}
        self._dblAsked = self._dblStarted = 0.0
        self._lstCrashes: list[float] = []
        # Somebody typed the word that ends it.
        self._blnEnded = False
        self._dblCopied = time.time()
        self._dblRestart = self._next_restart()
        self._intWarned = 0
        self.objUse: Usage | None = None
        self.objCare = care.Care(self)
        self._objVotes = votes.Votes(self)

    # Where things are

    @property
    def root(self) -> Path:
        """Its folder."""
        return Path(self.objOwn.strFolder)

    @property
    def own(self) -> Path:
        """What the app keeps about it."""
        return self.objPart.pthOwn / self.objOwn.strId

    @property
    def kept(self) -> Path:
        """Its backups."""
        return self.objEngine.backup_folder / "games" / self.objOwn.strId

    @property
    def there(self) -> bool:
        """Says if its program is there."""
        return bool(self.objGame.program) and (self.root / self.objGame.program).is_file()

    @property
    def worlds(self) -> Path | None:
        """The folder with its worlds."""
        return worlds.folder(self.objGame, self.root, self.objOwn.strWorld)

    @property
    def mods(self) -> Mods:
        """What lies in the folder for its mods."""
        return Mods(self.objGame, self.root, self.own, self.choices)

    # What was chosen

    def secret(self, strId: str) -> str:
        """The name under which one of its passwords is kept."""
        return f"game {self.objOwn.strId} {strId}"

    def choices(self) -> dict[str, str]:
        """What was chosen, with the passwords."""
        dicAll = dict(self.objOwn.dicChosen)
        for objField in self.objGame.fields:
            if objField.strKind == "secret" and self.objEngine.objSecrets.has(self.secret(objField.strId)):
                dicAll[objField.strId] = self.objEngine.objSecrets.get(self.secret(objField.strId))
        return dicAll

    def password(self) -> str:
        """The password for commands. The app makes it up, and nobody has to know it."""
        objSecrets, strName = self.objEngine.objSecrets, self.secret(PASSWORD)
        if not objSecrets.has(strName):
            objSecrets.set(strName, self.objPart.new_password())
        if not (strPassword := objSecrets.get(strName)):
            # Another account of this computer saved it.
            raise GameError("The app cannot read the password of this server.")
        return strPassword

    def _port_like(self, intUsual: int) -> int:
        """A port of the game where it is now, from where it usually is."""
        objPort = next((objOne for objOne in self.objGame.ports if objOne.intPort == intUsual), None)
        return words.port(self.objGame, objPort.strRef, self.objOwn.dicChosen) if objPort else intUsual

    @property
    def port(self) -> int:
        """The port players type."""
        intUsual = self.objGame.number("port") or (self.objGame.ports[0].intPort if self.objGame.ports else 0)
        return self._port_like(intUsual)

    @property
    def ask_port(self) -> int:
        """The port that says who plays."""
        if intUsual := self.objGame.number("query"):
            return self._port_like(intUsual)
        objPort = next(
            (objOne for objOne in self.objGame.ports if "query" in f"{objOne.strRef}{objOne.strName}".casefold()), None
        )
        return words.port(self.objGame, objPort.strRef, self.objOwn.dicChosen) if objPort else self.port

    @property
    def talk_port(self) -> int:
        """The port for commands."""
        objPort = next((objOne for objOne in self.objGame.ports if _TALK_PORT.search(objOne.strRef)), None)
        if objPort is not None:
            return words.port(self.objGame, objPort.strRef, self.objOwn.dicChosen)
        return self._port_like(self.objGame.number("talkPort"))

    def doors(self) -> list[tuple[int, str]]:
        """The ports at which somebody knocks who wants to join, each with udp, tcp or both."""
        dicKinds = {
            words.port(self.objGame, objOne.strRef, self.objOwn.dicChosen): objOne.strKind for objOne in self.objGame.ports
        }
        return [(intPort, dicKinds.get(intPort, "both")) for intPort in dict.fromkeys((self.port, self.ask_port)) if intPort]

    @property
    def state(self) -> str:
        """How it is, for people."""
        return ASLEEP if self.strState == OFF and self.objOwn.blnAsleep else self.strState

    @property
    def from_start(self) -> bool:
        """Says if the app saw everybody who came. One that it found again had players before."""
        return self._dblStarted > 0

    def form(self) -> tuple[dict[str, str], str]:
        """Every setting as it is now: what the game's own files say goes before what was chosen here. And what is wrong."""
        dicNow = {objField.strId: words.now(objField, self.choices()) for objField in self.objGame.shown}
        objRead = sheets.read(self.objGame, self.root, self.choices())
        return dicNow | {strId: strIs for strId, strIs in objRead.dicValues.items() if strId in dicNow}, objRead.strTrouble

    def change(self, dicNew: dict[str, str], *, blnHidden: bool = False) -> str:
        """Takes over changes from a form. Gives why not, or nothing. ``blnHidden`` also takes what no form shows."""
        lstFields = self.objGame.fields if blnHidden else self.objGame.shown
        dicFields = {objField.strId: objField for objField in lstFields}
        for strId, strIs in dicNew.items():
            if (strWhy := self._wrong(strId, strIs, dicFields.get(strId))) is not None:
                return strWhy
        dicKept = dict(self.objOwn.dicChosen)
        for strId, strIs in dicNew.items():
            if (objField := dicFields.get(strId)) is not None and objField.strKind == "secret":
                self.objEngine.objSecrets.set(self.secret(strId), strIs)
            elif objField is None and not strIs:
                dicKept.pop(strId, None)
            else:
                dicKept[strId] = strIs
        self.objOwn.dicChosen = dicKept
        if self.there:
            try:
                self._write(dicNew)
            except sheets.TROUBLE as excError:
                return f"The settings could not be written: {excError}"
        else:
            # Everything goes into its files as soon as the server is there.
            self.objOwn.lstWaiting = sorted({*self.objOwn.lstWaiting, *dicNew})
        self.objEngine.save_settings()
        return ""

    def _wrong(self, strId: str, strIs: str, objField: Field | None) -> str | None:
        """Why a value cannot be taken over, or None."""
        if objField is not None:
            # Quotes would end a word of the start line early, and so become another word.
            if '"' in strIs and f"{{{{{strId}}}}}" in self.objGame.line:
                return f"{objField.strName}: without quotes."
            return objField.wrong(strIs) or None
        if strId == MOST:
            strName, intMost = "Players", 10000
        elif any(strId == f"${objPort.strRef}" for objPort in self.objGame.ports):
            strName, intMost = strId[1:], 65535
        else:
            return "That setting does not exist."
        return None if not strIs or (strIs.isdecimal() and 0 < int(strIs) <= intMost) else f"{strName}: a number."

    def _place_items(self, lstItems: list[str]) -> None:
        """Puts what came from the Workshop where the game looks for it, when that is another place.

        What is not on the list any more is taken out of there again.
        """
        pthFrom = self.root / "steamapps" / "workshop" / "content" / str(self.objGame.number("shop"))
        if not (strInto := self.objGame.text("shopInto")) or not pthFrom.is_dir():
            return
        pthInto, blnPacked = self.root / strInto, self.objGame.strId == "garrys-mod"
        pthInto.mkdir(parents=True, exist_ok=True)
        for pthItem in [pthOne for pthOne in pthFrom.iterdir() if pthOne.is_dir() and pthOne.name.isdecimal()]:
            blnWanted = pthItem.name in lstItems
            pthPacked, pthPlace = pthInto / f"workshop_{pthItem.name}.gma", pthInto / pthItem.name
            if blnPacked:
                pthPacked.unlink(missing_ok=True)
                # Each item is one packed file, which the server loads as it is.
                if blnWanted and (pthFile := next(pthItem.glob("*.gma"), None)) is not None:
                    shutil.copyfile(pthFile, pthPacked)
                continue
            if pthPlace.is_dir():
                remove_tree(pthPlace)
            if blnWanted:
                shutil.copytree(pthItem, pthPlace)
        if blnPacked:
            # Players need the items too. Their game fetches what is named here.
            pthList = self.root / "garrysmod" / "lua" / "autorun" / "server" / "xkiller_outpost_workshop.lua"
            pthList.parent.mkdir(parents=True, exist_ok=True)
            pthList.write_text("".join(f'resource.AddWorkshop("{strItem}")\n' for strItem in lstItems), "utf-8")

    def _write(self, dicNew: dict[str, str]) -> None:
        """Writes settings into the game's own files. The first time each of them is kept as it was.

        What belongs into a file that only the game can make waits until that is there.
        """

        def keep(pthFile: Path) -> None:
            """A copy beside the app's own notes."""
            pthCopy = self.own / "files" / pthFile.name
            if not pthCopy.exists():
                pthCopy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(pthFile, pthCopy)

        setDone = sheets.write(self.objGame, self.root, self.choices(), dicNew, self.password(), keep)
        setFiles = {str(tupRule[0]) for objSheet in self.objGame.sheets for tupRule in objSheet.tupRules}
        setWait = (set(self.objOwn.lstWaiting) | dicNew.keys()) & setFiles - setDone
        self.objOwn.lstWaiting = sorted(strId for strId in setWait if not strId.startswith("$"))

    # One job at a time

    def begin(self, strTitle: str, fncDo: Callable[[Task], object]) -> bool:
        """Does something slow beside everything else. Says if it could begin."""
        with self._lckJob:
            if self.objTask is not None:
                return False
            objTask = self.objTask = Task(strTitle)

        def work() -> None:
            """The slow part, and what is told when it did not work."""
            blnDone = False
            try:
                self.strProblem, self.blnHurt = "", False
                fncDo(objTask)
                blnDone = True
            except Cancelled:
                logApp.info("%s: %s was cancelled", self.objOwn.strName, strTitle)
            except PROBLEMS as excError:
                self.strProblem = objTask.strProblem = str(excError)
                self.objEngine.report_problem(f"{self.objOwn.strName}: {strTitle}", str(excError))
            finally:
                # One that was started and has ended already is still "starting" for tick(), which says that it crashed.
                blnFell = blnDone and self.strState == STARTING and self.objOwn.blnOn
                if self.strState in (STARTING, STOPPING) and not self.objRunner.running and not blnFell:
                    self.strState = OFF
                self.objTask = None
                objTask.objFinished.set()

        self.objEngine.background(work, f"game-{self.objOwn.strGame}", blnHeavy=True)
        return True

    def want(self, blnOn: bool) -> bool:
        """Somebody wants it to run, or not any more."""
        self.objOwn.blnOn = blnOn
        self.objCare.wake()
        self._lstCrashes.clear()
        self.objEngine.save_settings()
        return self.begin("Starting", self._start) if blnOn else self.begin("Stopping", self.end)

    def restart(self) -> bool:
        """Ends it and starts it again."""
        return self.begin("Restarting", self._again)

    def update(self) -> bool:
        """Gets the newest version now. One that runs ends for that, and comes back."""

        def work(objTask: Task) -> None:
            """Update, and start again when it ran."""
            blnRan = self.objRunner.running
            if blnRan:
                self.end(objTask)
            self._install(objTask)
            if blnRan:
                self._start(objTask, blnLook=False)

        return self.begin("Updating", work)

    def _install(self, objTask: Task) -> None:
        """Gets the server, or what is new."""
        if not self.objGame.installs:
            raise GameError(
                f"The app cannot get the server of {self.objGame.strName} by itself. Put it into its folder first."
            )
        blnNew = not self.there
        if self.objGame.steam and not self.objGame.elsewhere:
            if self.objGame.needs_account and not self.objOwn.strAccount:
                raise GameError("Steam gives this server only to people who own the game.")
            lstItems = workshop.opened(self.objOwn.lstItems) if self.objGame.number("shop") else []
            strWas = installed(self.root, self.objGame.steam)[1] or "public"
            if self.there and self.worlds and strWas != (self.objOwn.strBranch.partition(" ")[0] or "public"):
                # Another version may write the world in another way, and an older one may not read it any more.
                self.copy_now(objTask, copies.BEFORE)
            # SteamCMD is one program with one folder, so one server gets its turn after the other.
            objTask.update("Waiting for another download")
            with self.objPart.lckSteam:
                self.objEngine.steamcmd.install_game(
                    self.objGame.steam,
                    self.root,
                    lambda: self.there,
                    objTask,
                    objTask.update,
                    self.objOwn.strAccount,
                    (self.objGame.number("shop"), lstItems),
                    strBranch=self.objOwn.strBranch,
                )
            self._place_items(lstItems)

        def bring(intApp: int, pthTo: Path, blnFree: bool) -> None:
            """Files of a game from Steam that its server needs."""
            if not blnFree and not self.objOwn.strAccount:
                raise GameError(
                    "The server needs files of the game. Enter your Steam account, or copy them into its folder."
                )
            objTask.update("Waiting for another download")
            with self.objPart.lckSteam:
                self.objEngine.steamcmd.install_game(
                    intApp,
                    pthTo,
                    lambda: any(pthTo.iterdir()),
                    objTask,
                    objTask.update,
                    "" if blnFree else self.objOwn.strAccount,
                    blnWindows=True,
                )

        pthTools = self.objPart.pthOwn.parent / "7-zip"
        fetch.Fetcher(self.objGame, self.root, self.choices(), objTask, pthTools, bring).run()
        if not self.there:
            raise GameError(f"The server of {self.objGame.strName} did not arrive complete. Try again.")
        loaders.again(self.root, self.own, objTask)
        if blnNew:
            self.announce(Kind.UPDATED, f"{self.objOwn.strName} is installed", "", Level.GOOD)

    def _start(self, objTask: Task, *, blnLook: bool = True) -> None:
        """Gets what is new, looks at the worlds, writes the settings and starts it."""
        if self.objRunner.running:
            self.strState = ON
            return
        self.strState = STARTING
        self.objCare.wake()
        objTask.update(blnCanCancel=True)
        if not self.there or (self.objOwn.blnUpdate and blnLook and self.objGame.installs):
            try:
                self._install(objTask)
            except PROBLEMS as excError:
                if not self.there:
                    raise
                # Better the version from yesterday than none.
                self.objEngine.report_problem(f"{self.objOwn.strName} was not updated", str(excError))
        if self.objGame.strId in RULES and not fetch.agreed(self.root / self.objGame.text("in")):
            raise GameError("Agree to the rules of Minecraft first.")
        if shutil.disk_usage(self.root).free < _ROOM:
            raise GameError("The disk is nearly full. Make some room first.")
        self._look_at_ports()
        self._look_at_worlds(objTask)
        objTask.update("Starting")
        dicChosen, strPassword = self.choices(), self.password()
        try:
            # What somebody changed in a file by hand stays. Only what the server itself has is always written.
            dicWait = {strId: dicChosen[strId] for strId in self.objOwn.lstWaiting if strId in dicChosen}
            self._write(dicWait | sheets.own_values(self.objGame, dicChosen, strPassword))
        except sheets.TROUBLE as excError:
            raise GameError(f"A file with its settings cannot be read: {excError}") from excError
        if self.objOwn.blnSandbox and (strWhy := self.no_fence()):
            raise GameError(strWhy)
        if self._objNotes is not None:
            self._objNotes.begin()
            try:
                sapp.prepare(self.root, self.objOwn.blnHearSapp)
            except OSError as excError:
                # The game goes on without it.
                logApp.warning("The script for SAPP could not be written: %s", excError)
        self.dicHere.clear()
        self.objNow, self._blnEnded = None, False
        with self._lckHear:
            self.lstLines.clear()
        dicMore = words.surroundings(self.objGame, self.root, dicChosen, strPassword)
        self.objRunner.start(
            words.arguments(self.objGame, self.root, dicChosen, strPassword, self.objOwn.strMore),
            dicMore | loaders.surroundings(self.root, dicMore),
            self.objOwn.blnSandbox,
        )
        (self.own / "up").touch()
        self._dblStarted = time.time()
        self._dblRestart, self._intWarned, self._tupClosing = self._next_restart(), 0, None

    def no_fence(self) -> str:
        """Why it cannot run in the sandbox, or nothing."""
        if not WINDOWS and self.worlds is None and self.objRunner.pthLog.exists():
            # It may lie in the home of the user, which it would not see any more.
            return "Nobody knows yet where its world is. Start it once, or choose the folder."
        return fence.problem(self.objGame.program, self.root, self.worlds)

    def _look_at_ports(self) -> None:
        """Says which port is taken. The game itself would only end, or play where nobody finds it."""
        for objPort in self.objGame.ports:
            intPort = words.port(self.objGame, objPort.strRef, self.objOwn.dicChosen)
            tupKinds = {"tcp": (socket.SOCK_STREAM,), "udp": (socket.SOCK_DGRAM,)}.get(
                objPort.strKind, (socket.SOCK_STREAM, socket.SOCK_DGRAM)
            )
            if intPort and not all(ports.is_free(intPort, enmKind) for enmKind in tupKinds):
                raise GameError(f"Another program uses port {intPort}. Choose another one under Settings.")

    def _look_at_worlds(self, objTask: Task) -> None:
        """After a crash: a game that finds a damaged world often begins a new one. So it waits for somebody."""
        pthWorld = self.worlds
        if not (self.own / "up").exists() or pthWorld is None:
            return
        objTask.update("Checking the world")
        if lstBad := worlds.hurt(pthWorld):
            self.blnHurt = True
            self.objOwn.blnOn = False
            self.objEngine.save_settings()
            strBad = ", ".join(lstBad[:3])
            raise GameError(f"Its world was damaged, so it stays off: {strBad}. Restore a backup.")

    def anyway(self) -> bool:
        """Somebody looked at the world and wants it to start with it."""
        with contextlib.suppress(OSError):
            (self.own / "up").unlink(missing_ok=True)
        return self.want(True)

    def end(self, objTask: Task, strWhy: str = "") -> None:
        """Ends it the way its game wants it, and only by force when nothing else helps."""
        if self.objRunner.running:
            self.strState = STOPPING
            objTask.update("Stopping", blnCanCancel=False)
            self._learn()
            strStop = self.objGame.text("stop").split("\\n")[0]
            for strLine in (self.objGame.text("save"), strStop):
                if strLine:
                    self._tell_quietly(strLine)
            if not strStop or not self.objRunner.wait_gone(self.objGame.patience):
                self.objRunner.ask_to_end()
                if not self.objRunner.wait_gone(_FORCED if strStop else self.objGame.patience):
                    self.objRunner.end()
            self.hear()
            self.announce(Kind.STOPPED, f"{self.objOwn.strName} stopped", strWhy)
        self.strState, self.objNow, self.objUse = OFF, None, None
        self._hang_up()
        self.objLadder.close()
        self.dicHere.clear()
        with contextlib.suppress(OSError):
            (self.own / "up").unlink(missing_ok=True)

    def _again(self, objTask: Task) -> None:
        """Ends it and starts it, with what is new."""
        self.end(objTask)
        self._start(objTask)

    def _learn(self) -> None:
        """Remembers where its world is, when the list does not know it and the server showed it."""
        if self.worlds is None and (strFound := worlds.learn(self.root, self.objRunner.started_at)):
            self.objOwn.strWorld = strFound
            self.objEngine.save_settings()

    # Backups

    def skip(self, strName: str) -> bool:
        """What stays out of its backups."""
        return worlds.skip(strName)

    def copy_now(self, objTask: Task, strWhy: str = copies.BY_HAND) -> copies.Copy | None:
        """Makes a backup of the worlds, in a moment in which the game writes nothing."""
        pthWorld = self.worlds
        if pthWorld is None or not pthWorld.is_dir():
            raise GameError("Nobody knows yet where its world is. Start it once, or choose the folder.")
        blnHold = self.objRunner.running and worlds.holds(self.objGame)
        try:
            if blnHold:
                objTask.update("Saving")
                worlds.hold(self.objGame, self._tell_quietly, self._heard, objTask)
            elif self.objRunner.running and self.objGame.text("save"):
                self._tell_quietly(self.objGame.text("save"))
            if self.objRunner.running:
                worlds.settle(pthWorld, objTask)
            objCopy = copies.pack(
                pthWorld, self.objOwn.strName, self.kept, objTask, strWhy, blnEvenSame=bool(strWhy), fncSkip=self.skip
            )
        finally:
            if blnHold:
                worlds.let_go(self.objGame, self._tell_quietly)
        copies.thin(self.kept, self.objOwn.intKeep)
        strOther = self.objEngine.settings.objBackup.strCopyTo.strip()
        if objCopy is not None and strOther:
            pthOther = Path(strOther) / "games" / self.objOwn.strId
            try:
                copies.carry(objCopy.pthFile, pthOther)
                copies.thin(pthOther, self.objOwn.intKeep)
            except OSError as excError:
                self.announce(Kind.BACKUP_FAILED, "Second copy failed", str(excError), Level.WARNING)
        return objCopy

    def put_back(self, objCopy: copies.Copy, objTask: Task) -> None:
        """Makes the worlds as they were, after a backup of how they are now. The server ends for that, and comes back."""
        pthWorld = self.worlds
        if pthWorld is None:
            raise GameError("Nobody knows yet where its world is. Start it once, or choose the folder.")
        blnRan = self.objRunner.running
        if blnRan:
            self.end(objTask)
        pthWorld.mkdir(parents=True, exist_ok=True)
        if any(pthWorld.iterdir()):
            self.copy_now(objTask, copies.BEFORE)
        copies.lay_back(pthWorld, objCopy, objTask, fncSkip=self.skip)
        with contextlib.suppress(OSError):
            (self.own / "up").unlink(missing_ok=True)
        strAt = when(objCopy.dblMadeAt)
        self.announce(Kind.RESTORED, f"{self.objOwn.strName} was restored", strAt, Level.GOOD)
        if blnRan:
            self._start(objTask, blnLook=False)

    def _copy_due(self, dblNow: float) -> None:
        """Makes the backup that is due. One that fails is tried again at the next time, and not every few seconds."""
        intHours = self.objOwn.intCopyHours
        if not intHours or dblNow < self._dblCopied + intHours * 3600 or self.worlds is None:
            return

        def work(objTask: Task) -> None:
            """The backup, with its own words when it fails."""
            try:
                self.copy_now(objTask, "")
            except PROBLEMS as excError:
                strTitle = f"{self.objOwn.strName} was not backed up"
                self.announce(Kind.BACKUP_FAILED, strTitle, str(excError), Level.ERROR)

        if self.begin("Backing up", work):
            self._dblCopied = dblNow

    # Talking

    def _tell(self, strLine: str) -> str:
        """Sends one command."""
        return talking.tell(self.objGame, self.talk_port, self.password(), strLine, self.objRunner.press)

    def _tell_quietly(self, strLine: str) -> None:
        """Sends one command, and types it when the game cannot be reached the other way."""
        try:
            self._tell(strLine)
        except talking.TalkError:
            self.objRunner.press(strLine)

    def tell(self, strLine: str) -> str:
        """Sends what somebody typed, and gives what the server answered."""
        if not self.objRunner.running:
            raise talking.TalkError("The server is not running.")
        if strLine.strip().casefold() in {self.objGame.text("stop").split("\\n")[0].casefold(), "stop", "quit", "exit"}:
            # It will be gone in a moment, and that is no crash.
            self._blnEnded = True
        strSaid = self._tell(strLine)
        with self._lckHear:
            self.lstLines.append(f"> {strLine}")
            self.lstLines.extend(strSaid.splitlines())
        return strSaid

    def say(self, strText: str) -> None:
        """Says something to everybody in the game."""
        if not (strHow := self.objGame.text("say")):
            raise talking.TalkError(f"{self.objGame.strName} has no way to do that.")
        self._lstSaid.append(talking.one_line(strText))
        self._tell(strHow.replace("{0}", self._lstSaid[-1]))

    def act(self, strWhat: str, strWho: str, strWhy: str = "") -> None:
        """Kicks or bans somebody, or lets them back in: kick, ban or unban."""
        if not (strHow := self.objGame.text(strWhat)) or not (strName := talking.one_line(strWho)):
            raise talking.TalkError(f"{self.objGame.strName} has no way to do that.")
        self._tell(strHow.replace("{0}", strName))
        if strWhat in ("ban", "unban"):
            getattr(self._objNeighbours, strWhat)(strName)
            self._note_ban(strWhat, strName, strWhy)
            self.objPart.spread(self, strWhat, strName, strWhy)

    @property
    def banned(self) -> list[tuple[str, float, str]]:
        """Whom the app banned here, the last one first: the name, when, and why."""
        varAll = read_json(self.own / "bans.json")
        return [
            (str(varOne[0]), float(varOne[1]), str(varOne[2]))
            for varOne in reversed(varAll if isinstance(varAll, list) else [])
            if isinstance(varOne, list) and len(varOne) == 3 and isinstance(varOne[1], int | float)
        ]

    def _note_ban(self, strWhat: str, strName: str, strWhy: str) -> None:
        """Remembers it. Hardly any game can be asked who is banned."""
        lstAll = [list(tupOne) for tupOne in reversed(self.banned) if tupOne[0].casefold() != strName.casefold()]
        if strWhat == "ban":
            lstAll.append([strName, time.time(), " ".join(strWhy.split())[:200]])
        self.own.mkdir(parents=True, exist_ok=True)
        write_json(self.own / "bans.json", lstAll[-1000:])

    def follow(self, strWhat: str, strName: str, strWhy: str = "") -> None:
        """Somebody was banned on another server of the same game, or let back in. One that is off does it later."""
        lstLater = [strOne for strOne in self.objOwn.lstBanLater if strOne.partition(" ")[2] != strName]
        try:
            if self.strState != ON:
                raise talking.TalkError("The server is not running.")
            self._tell(self.objGame.text(strWhat).replace("{0}", strName))
            self._note_ban(strWhat, strName, strWhy)
        except talking.TalkError:
            lstLater = [*lstLater, f"{strWhat} {strName}"][-_LINES:]
        self.objOwn.lstBanLater = lstLater

    def _catch_up(self) -> None:
        """Does what came while it was off."""
        lstLater = list(self.objOwn.lstBanLater)
        for strWhat, _, strName in (strOne.partition(" ") for strOne in lstLater):
            self.follow(strWhat, strName)
        if self.objOwn.lstBanLater != lstLater:
            self.objEngine.save_settings()

    # Telling

    def announce(self, strKind: str, strTitle: str, strDetail: str = "", strLevel: str = Level.INFO) -> None:
        """Says what happened: to everybody who listens, and in the channel of this server."""
        self.objEngine.announce_event(strKind, strTitle, strDetail, strLevel)
        if self.objOwn.strChannel and self.objOwn.blnChannelNews:
            self.lstNews.append(("", f"{strTitle}\n{strDetail}".strip()))

    def news(self) -> list[tuple[str, str]]:
        """What its channel does not know yet: who said it, or nobody, and the words."""
        lstNew = []
        with contextlib.suppress(IndexError):
            while True:
                lstNew.append(self.lstNews.popleft())
        return lstNew

    def say_for(self, strWho: str, strText: str) -> None:
        """Brings what somebody wrote in the channel into the game."""
        if self.strState == ON:
            self._lstPassed.append(strText)
            self.say(f"{strWho}: {strText}"[:_LONGEST_SAID])

    def _chatted(self, strLine: str) -> bool:
        """Is it something that a player wrote? Then the channel gets it. What came from there does not go back."""
        strHow = self.objGame.says("chat")
        if not strHow or not (mchLine := re.search(strHow, strLine)):
            return False
        dicSaid = {strKey.rstrip("0123456789"): strIs for strKey, strIs in mchLine.groupdict().items() if strIs}
        strName, strText = asking.clean(dicSaid.get("username", "")), asking.clean(dicSaid.get("message", ""))
        intText = max((mchLine.start(strKey) for strKey in mchLine.groupdict() if strKey.startswith("message")), default=0)
        self._wrote(strName, strText, profiles.proven(dicSaid.get("userid", ""), strLine[: max(intText, 0)]))
        self._pass_on(strName, strText)
        return bool(self.objOwn.strChannel)

    def _pass_on(self, strName: str, strText: str) -> None:
        """The channel gets what somebody wrote. What came from there does not go back."""
        if not self.objOwn.strChannel or not self.objOwn.blnChannelChat:
            return
        if strName and strText and not any(strOne in strText for strOne in self._lstPassed):
            self.lstNews.append((strName, strText))

    def _spoke(self, strName: str, strText: str) -> None:
        """Somebody wrote something in a game whose log says nothing about that."""
        strName, strText = asking.clean(strName), asking.clean(strText)
        self._wrote(strName, strText)
        self._pass_on(strName, strText)

    def _wrote(self, strName: str, strText: str, strAccount: str = "") -> None:
        """Somebody wrote something. ``strAccount`` is only there when the game itself tells whose words these are."""
        if talking.one_line(strText) in self._lstSaid:
            return  # The app said this itself, and the game wrote it down like the words of a player.
        self._asked(strName, strText)
        if self._objVotes.heard(strName, strText):
            return
        for strPart in ("chat_commands", "assistant"):
            if strName and strText and (objPart := self.objEngine.objFeatures.get(strPart)) is not None:
                objPart.heard_in(self, strName, strText, strAccount)

    def _asked(self, strName: str, strText: str) -> None:
        """Somebody wrote !rank. Everybody in the game reads the answer, but not again and again."""
        if strText.strip().casefold() not in ("!rank", "!mmr") or not self.objOwn.blnLadder:
            return
        strKey, dblNow = strName.casefold(), time.time()
        if dblNow - self._dicAsked.get(strKey, 0.0) < _ASKS_AGAIN:
            return
        self._dicAsked = {strOne: dblAt for strOne, dblAt in self._dicAsked.items() if dblNow - dblAt < _ASKS_AGAIN}
        self._dicAsked[strKey] = dblNow
        objHis = self.objLadder.of(strName)
        if objHis and objHis.intRank:
            strUsual = f"{strName}: rank {objHis.intRank}, MMR {objHis.intXp}"
        else:
            strUsual = f"{strName}: no rank yet"
        self.objEngine.background(lambda: self.say_quietly(self._worded("asked", strName, strUsual)), "game-rank")

    @property
    def hears(self) -> bool:
        """Says if it knows what players write: from the log, or over the remote control of Halo."""
        if self._objNotes is not None:
            return self.objOwn.blnHearSapp and sapp.there(self.root)
        return bool(self.objGame.says("chat")) or self.objGame.talk in listening.HALO

    def facts(self, strName: str, *, blnServer: bool = True, blnRank: bool = True) -> list[str]:
        """What somebody may know about it, for the assistant. Of whoever asks it has the rank, but not the name."""
        objOwn, objHis = self.objOwn, self.objLadder.of(strName) if self.objOwn.blnLadder and blnRank else None
        strGame = f"Game: {self.objGame.strName}"
        lstAll = self._public() if blnServer else []
        if blnServer and (objOwn.intRankLow or objOwn.intRankHigh):
            lstAll.append(f"Only ranks {objOwn.intRankLow or 1} to {objOwn.intRankHigh or rating.TOP} may play here")
        if objHis:
            strRank = f"rank {objHis.intRank} of {rating.TOP}, MMR {objHis.intXp}" if objHis.intRank else "no rank yet"
            lstAll.append(f"Whoever asks has {strRank} and level {objHis.level} here")
        return [strGame, *lstAll]

    def _public(self) -> list[str]:
        """How it is right now, for everybody."""
        objOwn = self.objOwn
        lstAll = [
            f"Name of the server: {objOwn.strName}",
            f"Players: {self.players} of {self.most}",
            f"Map: {self.objNow.strMap}" if self.objNow and self.objNow.strMap else "",
            f"It restarts every day at {objOwn.strRestartAt}" if objOwn.strRestartAt else "No restart is planned",
            f"Highest ping allowed: {objOwn.intPing} ms" if objOwn.intPing else "",
        ]
        return [strOne for strOne in lstAll if strOne]

    def say_as(self, strId: str, strName: str, strUsual: str, dicMore: dict[str, object]) -> None:
        """Says one of the sentences that the host can write anew."""
        self.say_quietly(self._worded(strId, strName, strUsual, dicMore))

    def say_quietly(self, strText: str) -> None:
        """Says something in the game, and lets it be when that does not work."""
        with contextlib.suppress(talking.TalkError):
            self.say(strText)

    # Hearing

    def _heard(self) -> list[str]:
        """What it said since the last time a job asked."""
        self.hear()
        with self._lckHear:
            lstNew, self._lstHeard = self._lstHeard, []
        return lstNew

    def hear(self) -> None:
        """Reads what is new in its log, and understands what it knows."""
        with self._lckHear:
            lstNew = self.objRunner.hear()
            self.lstLines.extend(lstNew)
            self._lstHeard = [*self._lstHeard, *lstNew][-_LINES:]
        for strLine in lstNew:
            self._understand(strLine)
        for strName, strText in self._objNotes.fresh() if self._objNotes is not None else ():
            self._spoke(strName, strText)

    def _understand(self, strLine: str) -> None:
        """Ready, somebody came, or somebody left."""
        if self.strState == STARTING and (strReady := self.objGame.says("ready")) and re.search(strReady, strLine):
            self._is_on()
        for strWhat in ("in", "out"):
            strHow = self.objGame.says(strWhat)
            if not strHow or not (mchLine := re.search(strHow, strLine)):
                continue
            dicSaid = {strKey.rstrip("0123456789"): strIs for strKey, strIs in mchLine.groupdict().items() if strIs}
            strName = asking.clean(dicSaid.get("username", ""))
            strMark = dicSaid.get("sessionid") or dicSaid.get("userid") or strName
            if strWhat == "in":
                self._came(strMark, strName or strMark)
                if len(self._dicAccounts) >= 1000:
                    self._dicAccounts.clear()
                self._dicAccounts[(strName or strMark).casefold()] = (
                    profiles.steam_of(strLine),
                    profiles.from_of(strLine, strName),
                )
                self._neighbour(strName or strMark, dicSaid.get("endpoint") or dicSaid.get("ip") or "")
            else:
                self._left(strMark, strName)
            return
        self._chatted(strLine)
        self._suspect(strLine)

    def _suspect(self, strLine: str) -> None:
        """Does it say that somebody cheats? The same sign again within a minute is one."""
        objRules, dblNow = self.objEngine.objWebsite.objSigns, time.time()
        if objRules is None or not self.objOwn.strCheaters:
            return
        if objSign := objRules.read(self.objGame, strLine, self.names, dblNow):
            self._sign(objSign, objRules, dblNow)

    def _sign(self, objSign: signs.Sign, objRules: signs.Rules, dblNow: float) -> None:
        """Adds a sign to the others of the same person, and does what follows from all of them."""
        if objSign.strWho.casefold() in {strOne.casefold() for strOne in self.objOwn.lstTrusted}:
            return
        if self._lstSigns is None:
            self._lstSigns = self._signs_before()
        lstHis = [objOne for objOne in self._lstSigns if objOne.strWho == objSign.strWho]
        if any(objOne.strCheat == objSign.strCheat and objOne.dblAt > dblNow - 60 for objOne in lstHis):
            return
        self._lstSigns = [*signs.fresh(self._lstSigns), objSign][-_SIGNS:]
        write_json(self.own / "signs.json", [to_row(objOne) for objOne in self._lstSigns])
        objAdvice = objRules.judge([*lstHis, objSign], dblNow)
        # Somebody hears of it when the advice is another one than before, and not for every line.
        if self._dicAdvised.get(objSign.strWho) == objAdvice.strDo and objAdvice.strDo == signs.WATCH:
            return
        self._dicAdvised[objSign.strWho] = objAdvice.strDo
        self._do_about(objSign, objAdvice)

    def _overhear(self) -> None:
        """Keeps the line open to a server that tells of cheats by itself."""
        if self._objEar is None or not self._objEar.open:
            self._objEar = listening.Ear(self.objGame.talk, self.talk_port, self.password(), self._told, self._spoke)

    def _told(self, strWho: str, strSeen: str, blnSure: bool) -> None:
        """It told of somebody."""
        objRules, dblNow = self.objEngine.objWebsite.objSigns, time.time()
        if objRules is not None and self.objOwn.strCheaters:
            self._sign(objRules.told(strWho, strSeen, blnSure, dblNow), objRules, dblNow)

    def _hang_up(self) -> None:
        """Ends that line."""
        if self._objEar is not None:
            self._objEar.close()
            self._objEar = None
        self._objHelper.end()

    def _help(self) -> None:
        """Looks after the program beside it."""
        objOwn, prcIs = self.objOwn, self.objRunner.process
        dicFacts = {"process": str(prcIs.pid if prcIs else 0), "port": str(self.port), "folder": str(self.root)}
        dicFacts["players"] = str(objOwn.intHelperPlayers)
        if strWhy := self._objHelper.look(objOwn.strHelper, objOwn.strHelperWords, dicFacts):
            self.objEngine.report_problem(f"{Path(objOwn.strHelper).name} did not start", strWhy)
        if self.strState != ON:
            # The server was stopped in this very moment.
            self._objHelper.end()

    def _dig(self, dblNow: float) -> None:
        """Looks at what those who play mined since the last look."""
        objRules, pthWorld = self.objEngine.objWebsite.objSigns, self.worlds
        if objRules is None or not self.objOwn.strCheaters or pthWorld is None:
            return
        for strName, tupIs in mining.counts(self.root, pthWorld, self.names).items():
            blnAnew, strOdd = objRules.dig(self._dicMined.setdefault(strName, tupIs), tupIs)
            if blnAnew:
                self._dicMined[strName] = tupIs
            if strOdd:
                self._sign(objRules.dug(strName, strOdd, dblNow), objRules, dblNow)

    def _signs_before(self) -> list[signs.Sign]:
        """What was seen before the app was opened."""
        varRows = read_json(self.own / "signs.json")
        lstSigns = []
        for varRow in varRows if isinstance(varRows, list) else ():
            with contextlib.suppress(TypeError):
                lstSigns.append(from_row(signs.Sign, varRow))
        return signs.fresh(lstSigns)

    def _do_about(self, objSign: signs.Sign, objAdvice: signs.Advice) -> None:
        """Tells it, and sends somebody off when that is wanted and the advice. Only a certain server bans."""
        strName, strMost = objSign.strWho, self.objOwn.strCheaters
        strDo = objAdvice.strDo if strMost == signs.BAN else signs.KICK if strMost == signs.KICK else signs.WATCH
        strDone = "Nothing was done."
        if objAdvice.strDo != signs.WATCH and strDo != signs.WATCH:
            try:
                self.act(strDo, strName)
                strDone = f"{strName} was banned." if strDo == signs.BAN else f"{strName} was removed."
            except talking.TalkError as excError:
                strDone = str(excError)
        strDetail = f"{objSign.strFrom}: {objSign.strText}"
        self.announce(
            Kind.PLAYER_RULE,
            f"{strName} probably uses {objAdvice.strCheat} on {self.objOwn.strName}",
            f"{count(objAdvice.intSigns, 'sign')}. {strDone} {strDetail}",
            Level.WARNING,
        )

    def _came(self, strMark: str, strName: str) -> None:
        """Somebody is there now."""
        if strMark and strMark not in self.dicHere and len(self.dicHere) < 1000:
            self.dicHere[strMark] = (strName, time.time())
            # What it answered before is old now. Until the next answer the log counts.
            self.objNow = None
            self.announce(Kind.PLAYER_JOINED, f"{strName} joined {self.objOwn.strName}")

    def _neighbour(self, strName: str, strFrom: str) -> None:
        """Tells when somebody comes from the same address as a banned one."""
        if strOther := self._objNeighbours.came(strName, strFrom):
            self.announce(
                Kind.PLAYER_RULE,
                f"{strName} has the same address as {strOther}, who is banned",
                "It can be the same person, or somebody who lives there too.",
                Level.WARNING,
            )

    def _left(self, strMark: str, strName: str) -> None:
        """Somebody is gone. Some games name them another way than when they came."""
        strWho = (
            strMark
            if strMark in self.dicHere
            else next((strKey for strKey, (strIs, _) in self.dicHere.items() if strIs == strName), "")
        )
        if strWho:
            strName, _dblSince = self.dicHere.pop(strWho)
            self.objNow = None
            self.announce(Kind.PLAYER_LEFT, f"{strName} left {self.objOwn.strName}")

    def _is_on(self) -> None:
        """Players can come in now."""
        self.strState = ON
        self.objCare.dblBusy = time.time()
        self.announce(Kind.STARTED, f"{self.objOwn.strName} is running", "", Level.GOOD)

    @property
    def players(self) -> int:
        """How many play."""
        return max(self.objNow.intPlayers if self.objNow else 0, len(self.dicHere) if self.objNow is None else 0)

    @property
    def most(self) -> int:
        """How many may play."""
        if self.objNow is not None and self.objNow.intMost:
            return self.objNow.intMost
        strMost = self.objOwn.dicChosen.get(MOST, "")
        return int(strMost) if strMost.isdecimal() else self.objGame.most

    def shared_ranks(self) -> ranks.Ranks | None:
        """The ranks it shares with other servers of the same game, unless it keeps its own."""
        return self.objPart.ranks(self.objGame) if self.objOwn.blnOneRank else None

    @property
    def names(self) -> list[str]:
        """Who plays, as far as the game tells."""
        lstAsked = self.objNow.lstNames if self.objNow else []
        return lstAsked or [strName for strName, _dblSince in self.dicHere.values()]

    def _ask(self) -> None:
        """Asks it who plays, which can take a few seconds."""
        strTalk = self.objGame.text("talk")
        objNow = (
            talking.who(strTalk, self.talk_port, self.password())
            if strTalk in talking.HALO
            else halo2.look(self.objRunner.process)
            if strTalk == "h2admin"
            else asking.look(self.objGame, self.ask_port)
        )
        if self.strState not in (STARTING, ON):
            return
        self.objNow = objNow
        if self.strState == ON:
            self._look_at_players()
            self._catch_up()
        self.objUse = self.objRunner.usage()
        self.objRunner.keep_to(self.objOwn.intCores)
        self._mind_memory()
        if self.strState == STARTING:
            # One that says when it is ready is believed first, but not for ever.
            blnSays = bool(self.objGame.says("ready"))
            dblSince = time.time() - self._dblStarted
            if (objNow is not None and not blnSays) or dblSince > _SURELY_ON * (10 if blnSays else 1):
                self._is_on()

    def _look_at_players(self) -> None:
        """Counts what they did, and looks after the house rules. A game that tells no points still tells who is there."""
        objNow, dblNow = self.objNow, time.time()
        lstNow = objNow.lstHere if objNow and objNow.lstHere else [asking.Player(strName) for strName in self.names]
        strMap = objNow.strMap if objNow else ""
        if self.objOwn.blnLadder:
            lstSay = [
                ("level", objOne.strName, f"{objOne.strName} reached level {objOne.level}")
                for objOne in self.objLadder.look(lstNow, strMap, dblNow)
            ]
            self._ask_about(lstNow)
            lstSay += [
                ("risen", objOne.strName, f"{objOne.strName} reached rank {objOne.intRank}")
                for objOne in self.objLadder.lstRose
            ]
            for tupOne in lstSay if self.objOwn.blnLevels else ():
                self.say_quietly(self._worded(*tupOne))
        self._objManners.look(lstNow, strMap, dblNow, blnFull=0 < self.most <= self.players)
        self._objVotes.look(dblNow)

    def _ask_about(self, lstNow: list[asking.Player]) -> None:
        """What the game or an account tells about everybody here. Nobody waits for it: what is missing comes later."""
        self._ask_level(lstNow)
        for objOne in lstNow:
            strKey = objOne.strName.casefold()
            strSteam, strFrom = self._dicAccounts.get(strKey, ("", ""))
            objKnown = self.objPart.objProfiles.of(profiles.app_of(self.objGame), strSteam) or profiles.Profile()
            intLevel, _dblAt = self._dicLevels.get(strKey, (0, 0.0))
            if objOne.intGameRank:
                objKnown = replace(objKnown, strShown=str(objOne.intGameRank), intRank=objOne.intGameRank)
            elif intLevel and not objKnown.strShown:
                objKnown = replace(objKnown, strShown=f"Level {intLevel}")
            self.objLadder.know(objOne.strName, replace(objKnown, strFrom=strFrom))

    def _ask_level(self, lstNow: list[asking.Player]) -> None:
        """Asks the game for the level of a character, where it tells that. One question each time, and rarely the same."""
        dblNow, tupHow = time.time(), profiles.LEVELS.get(self.objGame.strId)
        lstDue = [
            objOne.strName
            for objOne in lstNow
            if dblNow - self._dicLevels.get(objOne.strName.casefold(), (0, 0.0))[1] > _LEVEL_EVERY
        ]
        if tupHow is None or not lstDue:
            return
        if len(self._dicLevels) >= 1000:
            self._dicLevels.clear()
        strAsk, strHow, strSaid = *tupHow, ""
        self._dicLevels[lstDue[0].casefold()] = (self._dicLevels.get(lstDue[0].casefold(), (0, 0.0))[0], dblNow)
        with contextlib.suppress(talking.TalkError, GameError):
            strSaid = self._tell(strAsk.replace("{0}", talking.one_line(lstDue[0])))
        for strName in lstDue:
            if mchLevel := re.search(strHow.replace("{0}", re.escape(strName)), strSaid):
                self._dicLevels[strName.casefold()] = (int(mchLevel[1]), dblNow)

    def _mind(self, objOrder: manners.Order) -> None:
        """Warns somebody or sends them off, and tells the owner."""
        strName, strDone = objOrder.strWho, ""
        strWords = self._worded(objOrder.strRule, strName, objOrder.strWords, objOrder.dicMore)
        try:
            if objOrder.strDo == manners.WARN:
                self.say(strWords)
                strDone = f"{strName} was warned."
            elif objOrder.strDo == manners.KICK:
                if strWords:
                    self.say_quietly(strWords)
                self.act("kick", strName)
                strDone = f"{strName} was removed."
        except talking.TalkError as excError:
            strDone = str(excError)
        if objOrder.strTitle:
            self.announce(Kind.PLAYER_RULE, objOrder.strTitle, strDone, Level.WARNING)
        if self.objOwn.lstRankBanned != self._lstBanned:
            self._lstBanned = list(self.objOwn.lstRankBanned)
            self.objEngine.save_settings()

    def _worded(self, strId: str, strName: str, strUsual: str, dicMore: dict[str, object] | None = None) -> str:
        """What the host wrote for this, with everything filled in, or the usual words."""
        strOwn = self.objOwn.dicSayings.get(strId, "")
        if not strOwn:
            return self.objEngine.told(strUsual)
        objHis, objNow = self.objLadder.of(strName), self.objNow
        dicIs = {
            "player": strName,
            "name": strName,
            "rank": objHis.intRank if objHis and objHis.intRank else "-",
            "mmr": objHis.intXp if objHis else 0,
            "level": objHis.level if objHis else 1,
            "ingame": objHis.about if objHis else profiles.NOTHING,
            "hours": (objHis.intHours if objHis else 0) or profiles.NOTHING,
            "low": self.objOwn.intRankLow or 1,
            "high": self.objOwn.intRankHigh or rating.TOP,
            "server": self.objOwn.strName,
            "game": self.objGame.strName,
            "map": objNow.strMap if objNow else "",
            "players": self.players,
            "most": self.most,
        }
        if "{address}" in strOwn.casefold():
            # Only now somebody wants to know it, and it is asked of a page on the internet.
            dicIs["address"] = f"{addresses.internet_lately() or addresses.home_lately()}:{self.port}"
        return houserules.fill(strOwn, dicIs | (dicMore or {}))

    def _mind_memory(self) -> None:
        """Starts it again when it uses more memory than somebody allows. Many games only ever take more."""
        intMost = self.objOwn.intMemory * 1024**3
        if not intMost or self.strState != ON or self.objUse is None or self.objUse.intMemory <= intMost:
            return
        strDetail = size(self.objUse.intMemory)
        self.announce(Kind.MEMORY_HIGH, f"{self.objOwn.strName} uses too much memory", strDetail, Level.WARNING)
        self.restart()

    # Has somebody got in?

    def ward(self) -> None:
        """Looks at what it starts, twice a second. A command line ends it at once, without saving."""
        prcServer = self.objRunner.process if self.objOwn.strWard else None
        if prcServer is None:
            return
        for objAlarm in self._objWatch.look(prcServer, self.objGame.program, self.root, self.objOwn.lstUsual):
            strName, objChild = self.objOwn.strName, objAlarm.objChild
            strDetail = " ".join(filter(None, (objChild.strPath or objChild.strName, objChild.strLine[:300])))
            if objAlarm.strHow == warding.ODD:
                strTitle = f"{strName} started {objChild.strName}"
                self.announce(Kind.WATCH, strTitle, strDetail, Level.WARNING)
                continue
            self.strStrange = objChild.strName
            strTitle = f"Somebody may have got in through {strName}"
            if self.objOwn.strWard == "stop":
                # Off first, so that nobody takes its end for a crash and starts it again.
                self.objOwn.blnOn = False
                self.strState, self.objNow, self.objUse = OFF, None, None
                self.strProblem = f"It opened {objChild.strName}, which no game server does, so it was stopped."
                self.objLadder.close()
                self.dicHere.clear()
                self.objRunner.end(blnAtOnce=True)
                self.objEngine.save_settings()
            self.announce(Kind.THREAT, strTitle, strDetail, Level.ERROR)

    def belongs(self) -> None:
        """Somebody says that the strange program belongs to it."""
        if self.strStrange and self.strStrange not in self.objOwn.lstUsual:
            self.objOwn.lstUsual.append(self.strStrange)
            self.objEngine.save_settings()
        self.strStrange = self.strProblem = ""

    # Every few seconds

    def tick(self, dblNow: float) -> None:
        """Hears it, and does what is due."""
        if self.strState == OFF and self.objTask is None:
            self._copy_due_off(dblNow)
            self.objCare.off(dblNow)
            return
        self.hear()
        if self.strState not in (STARTING, ON) or self.objTask is not None:
            return
        if not self.objRunner.running:
            if self.objOwn.blnOn or self._blnEnded:
                self._gone(dblNow)
            return
        if dblNow >= self._dblAsked + _ASK_EVERY:
            self._dblAsked = dblNow
            self.objEngine.background(self._ask, "game-ask")
            if (
                self.strState == ON
                and self.objGame.talk in talking.HALO
                and (self.objOwn.strCheaters or self.objOwn.blnLadder)
            ):
                self._overhear()
        if self.strState == ON:
            self._help()
            if self.objGame.strId in mining.GAMES and dblNow >= self._dblDug + _DIG_EVERY:
                self._dblDug = dblNow
                self.objEngine.background(lambda: self._dig(dblNow), "game-mined")
            self._restart_due(dblNow)
            self._copy_due(dblNow)
            self.objCare.on(dblNow)

    def _copy_due_off(self, dblNow: float) -> None:
        """One that is off changes nothing, so its next backup is made once it has run again."""
        if self.objOwn.intCopyHours and dblNow > self._dblCopied + self.objOwn.intCopyHours * 3600:
            self._dblCopied = dblNow

    def _gone(self, dblNow: float) -> None:
        """It ended, and the app did not do that."""
        self.hear()
        self.strState, self.objNow, self.objUse = OFF, None, None
        self._hang_up()
        self.objLadder.close()
        self.dicHere.clear()
        strName, intCode = self.objOwn.strName, self.objRunner.exit_code
        if self._blnEnded:
            self.objOwn.blnOn = False
            self.objEngine.save_settings()
            with contextlib.suppress(OSError):
                (self.own / "up").unlink(missing_ok=True)
            self.announce(Kind.STOPPED, f"{strName} stopped")
            return
        strLast = next((strLine for strLine in reversed(self.lstLines) if strLine.strip()), "")
        self.strProblem = reasons.why(list(self.lstLines)[-80:], intCode) or "It ended by itself."
        strDetail = " ".join(strOne for strOne in (f"Code {intCode}." if intCode else "", strLast[:300]) if strOne)
        self.announce(Kind.CRASHED, f"{strName} crashed", strDetail, Level.ERROR)
        self._lstCrashes = [dblAt for dblAt in self._lstCrashes if dblAt > dblNow - _TRY_TIME] + [dblNow]
        if not self.objOwn.blnAgain:
            return
        if len(self._lstCrashes) >= _TRIES:
            self.objOwn.blnOn = False
            self.objEngine.save_settings()
            strDetail = "It crashed again and again, so it stays off."
            self.announce(Kind.GAVE_UP, f"{strName} stays off", strDetail, Level.ERROR)
            return
        self.begin("Starting", lambda objTask: self._start(objTask, blnLook=False))

    def _next_restart(self) -> float:
        """When it starts again by itself, or 0."""
        dtmNext = next_daily(datetime.now(), [self.objOwn.strRestartAt], WEEKDAYS) if self.objOwn.strRestartAt else None
        return dtmNext.timestamp() if dtmNext else 0.0

    def replan(self) -> None:
        """Another time was chosen."""
        self._dblRestart, self._intWarned = self._next_restart(), 0

    def close_at(self, dblAt: float, strDo: str) -> None:
        """It restarts, stops or updates itself then: restart, stop or update. Players hear of it from now on."""
        self._tupClosing = dblAt, strDo
        self._intWarned = max(1, round((dblAt - time.time()) / 60))
        if dblAt - time.time() > 30:
            self._warn(self._intWarned, strDo)

    def _warn(self, intMinutes: int, strDo: str) -> None:
        """Tells the players how long it still runs."""
        if self.players and self.objGame.text("say"):
            strText = (
                f"The server closes in {count(intMinutes, 'minute')}."
                if strDo == "stop"
                else f"Restart in {count(intMinutes, 'minute')}."
            )
            with contextlib.suppress(talking.TalkError):
                self.say(self.objEngine.told(strText))

    def _restart_due(self, dblNow: float) -> None:
        """Tells the players before, and restarts when it is time."""
        if self._tupClosing is None and not self._dblRestart:
            return
        dblAt, strDo = self._tupClosing or (self._dblRestart, "restart")
        dblLeft = dblAt - dblNow
        if dblLeft <= 0:
            self._dblRestart, self._intWarned, self._tupClosing = self._next_restart(), 0, None
            if strDo == "stop":
                self.want(False)
                return
            self.announce(Kind.RESTARTING, f"{self.objOwn.strName} restarts", "Scheduled restart")
            (self.update if strDo == "update" else self.restart)()
            return
        for intMinutes in _WARN:
            if dblLeft <= intMinutes * 60 and (not self._intWarned or intMinutes < self._intWarned):
                self._intWarned = intMinutes
                if dblLeft > (intMinutes - 1) * 60:
                    self._warn(intMinutes, strDo)
