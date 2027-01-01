"""Keeps all websites running: one web server for them, a PHP for each one that wants it, and the database."""

from __future__ import annotations

import contextlib
import logging
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil

from ..files import read_json, write_json
from ..hosting import backends, front
from ..hosting.helper import Helper
from ..hosting.kit import Kit, KitError
from ..hosting.makers import CADDY, Program
from ..layout import WINDOWS
from ..settings import WebsiteSettings, WebsitesSettings
from . import php, webserver
from .database import Database
from .ports import answers, is_free

logApp = logging.getLogger(__name__)

_PAUSES = (5.0, 20.0, 60.0, 300.0)  # Seconds until the next try, longer each time.
_WORDS = 15.0  # Seconds the web server has to answer.
_PROVED = 600.0  # Seconds everything has to run before the versions before are deleted.


@dataclass(slots=True)
class _Running:
    """The PHP of one website, and what it was started with."""

    objHelper: Helper
    objPlace: webserver.Place
    tupChoice: tuple[object, ...]


def server_for(strServer: str) -> Program:
    """The web server somebody chose."""
    return next((objOne for objOne in front.SERVERS if objOne.strId == strServer), CADDY)


def needed(objSettings: WebsitesSettings) -> list[Program]:
    """The programs the websites need that are turned on."""
    lstOn = [objSite for objSite in objSettings.lstSites if objSite.blnOn]
    lstAll = [server_for(objSettings.strWebServer)] if lstOn else []
    lstAll += [objOne for objOne in backends.ALL_PHPS if any(objSite.strPhp == objOne.strId for objSite in lstOn)]
    blnOurs = not objSettings.blnTheirs and any(objSite.strDatabase for objSite in lstOn)
    return [*lstAll, backends.MARIADB] if blnOurs else lstAll


class House:
    """Everything that runs for the websites."""

    def __init__(
        self, objKit: Kit, pthData: Path, fncChanged: Callable[[], None], fncPassword: Callable[[WebsiteSettings], str]
    ) -> None:
        """``fncChanged`` is called when a website opened or closed. ``fncPassword`` gives the one of its database."""
        self.objKit, self.pthData = objKit, pthData
        self._fncChanged, self._fncPassword = fncChanged, fncPassword
        # Why a website does not work, or nothing when it does. One that is not in here is not started yet.
        self.dicStates: dict[str, str] = {}
        self.strProblem = ""
        # Websites that stay closed for a moment, because their files are being changed. Their database goes on.
        self.setHeld: set[str] = set()
        self.objDatabase = Database(objKit, pthData / "database")
        self._objServer = Helper("websites", self._heard)
        self._objProgram = CADDY
        self._strSettings = ""
        self._dicPhps: dict[str, _Running] = {}
        self._pthRun: Path | None = None
        self._lckWork = threading.RLock()
        self._blnWanted = False
        # Set as soon as somebody wants it to end, so that nothing waits any longer for a program to open.
        self._evtEnding = threading.Event()
        self._intFailed = 0
        self._dblAgain = 0.0
        self._dblStarted = 0.0
        self._pthNotes = pthData / "running.json"
        # The programs in use with their versions. The control panel can update the one they share.
        self._lstPrograms: list[Program] = []
        self._tupVersions: tuple[str, ...] = ()
        # How often each program did not start in a row, and since when all of them run. Nothing means they do not.
        self._dicFailed: dict[str, int] = {}
        self._dblWell = 0.0

    def own(self, strId: str) -> Path:
        """The folder of the app for one website: its settings, its errors and what it keeps for a moment."""
        return self.pthData / strId

    def works(self, strId: str) -> bool:
        """Says if a website answers."""
        return self.dicStates.get(strId) == ""

    # Starting

    def bring(self, objSettings: WebsitesSettings) -> None:
        """Makes everything as it is chosen. What did not change goes on without a break."""
        with self._lckWork:
            self._blnWanted, self._dblAgain = True, 0.0
            if self._pthRun is None:
                self._end_leftovers()
                # Short and only for this user. The systems do not allow long names for the files programs talk through.
                strShort = None if WINDOWS else "/tmp"  # noqa: S108 - mkdtemp makes a folder there that is only ours.
                self._pthRun = Path(tempfile.mkdtemp(prefix="xkw-", dir=strShort))
            dicProblems, lstPlaces, self.strProblem = {}, [], ""
            self._lstPrograms = needed(objSettings)
            self._tupVersions = self._versions()
            lstOn = [objSite for objSite in objSettings.lstSites if objSite.blnOn]
            strDatabase = self._bring_database(objSettings, lstOn)
            lstOn = [objSite for objSite in lstOn if objSite.strId not in self.setHeld]
            for strId in set(self._dicPhps) - {objSite.strId for objSite in lstOn if objSite.strPhp}:
                self._dicPhps.pop(strId).objHelper.stop()
            for objSite in lstOn:
                try:
                    self._check(objSite, lstPlaces)
                    lstPlaces.append(self._place(objSite))
                    if objSite.strDatabase and strDatabase:
                        dicProblems[objSite.strId] = strDatabase
                except (KitError, OSError) as excError:
                    dicProblems[objSite.strId] = str(excError)
            try:
                self._serve(server_for(objSettings.strWebServer), lstPlaces)
                self._wait(lstPlaces)
            except (KitError, OSError) as excError:
                self.strProblem = str(excError)
                self._later()
            for objPlace in lstPlaces:
                strId = objPlace.objSite.strId
                dicProblems[strId] = self.strProblem or dicProblems.get(strId) or self._ask(objPlace)
            if strDatabase or any(not self.works_now(objPlace) for objPlace in lstPlaces):
                self._later()
                self._dblWell = 0.0
            else:
                self._intFailed = 0
                self._dblWell = time.monotonic()
            self.dicStates, dicBefore = dicProblems, self.dicStates
            self._note()
        if dicBefore != dicProblems:
            self._fncChanged()

    def _bring_database(self, objSettings: WebsitesSettings, lstOn: list[WebsiteSettings]) -> str:
        """Lets the database run when a website wants it. Returns why it does not, or nothing."""
        lstWith = [objSite for objSite in lstOn if objSite.strDatabase]
        if not lstWith:
            self.objDatabase.stop()
            return ""
        assert self._pthRun is not None
        try:
            dicUsers = {objSite.strDatabase: self._fncPassword(objSite) for objSite in lstWith}
            self.objDatabase.bring(objSettings.intDatabasePort, objSettings.intDatabaseMb, dicUsers, self._pthRun)
        except (KitError, OSError) as excError:
            logApp.warning("The database does not run: %s", excError)
            return str(excError)
        return ""

    def _check(self, objSite: WebsiteSettings, lstPlaces: list[webserver.Place]) -> None:
        """Finds what would keep a website closed. The others go on without it."""
        if not objSite.strFolder or not Path(objSite.strFolder).is_dir():
            raise KitError("Its folder is not there.")
        if any(objOther.objSite.intPort == objSite.intPort for objOther in lstPlaces):
            raise KitError(f"Another website already uses port {objSite.intPort}.")
        blnOurs = self._objServer.running and self.dicStates.get(objSite.strId) is not None and answers(objSite.intPort)
        if not blnOurs and not is_free(objSite.intPort):
            raise KitError(f"Another program uses port {objSite.intPort}.")

    def _place(self, objSite: WebsiteSettings) -> webserver.Place:
        """Starts the PHP of a website when it has one, and says where to find it."""
        if not objSite.strPhp:
            return webserver.Place(objSite)
        objProgram = backends.php(objSite.strPhp)
        if objProgram is None or not self.objKit.version(objProgram):
            raise KitError(f"{objProgram.strName if objProgram else 'This PHP'} is not installed.")
        intDatabase = self.objDatabase.intPort if objSite.strDatabase and self.objDatabase.running else 0
        # A WordPress that is set up now goes on without a break. Somebody is looking at it at this moment.
        dicChoice = {**asdict(objSite), "blnSetup": False}
        tupChoice = (dicChoice, str(self.objKit.file(objProgram)), self.objKit.version(objProgram), intDatabase)
        objHave = self._dicPhps.get(objSite.strId)
        if objHave is not None and objHave.objHelper.running and objHave.tupChoice == tupChoice:
            return objHave.objPlace
        if objHave is not None:
            objHave.objHelper.stop()
        assert self._pthRun is not None
        objReady = php.prepare(
            self.objKit, objSite, self.own(objSite.strId), self._pthRun, intDatabase, self.objDatabase.pthSocket
        )
        objHelper = Helper(f"php-{objSite.strId}", lambda _strLine: None)
        objHelper.start(objReady.lstCommand, self.own(objSite.strId), objReady.dicMore, blnAlone=True)
        self._dicPhps[objSite.strId] = _Running(objHelper, objReady.objPlace, tupChoice)
        dblEnd = time.monotonic() + 10
        while not self.php_open(objReady.objPlace):
            if self._evtEnding.is_set() or not objHelper.running or time.monotonic() > dblEnd:
                strLast = objHelper.objLast[-1] if objHelper.objLast else ""
                objHelper.stop()
                self._did_not_start(objProgram)
                raise KitError(f"{objProgram.strName} does not start. {strLast}".strip())
            time.sleep(0.05)
        self._dicFailed.pop(objProgram.strId, None)
        return objReady.objPlace

    def _did_not_start(self, objProgram: Program) -> None:
        """Counts it. A new version that does not start twice in a row gives way to the one before."""
        if self._evtEnding.is_set():
            return
        intTimes = self._dicFailed[objProgram.strId] = self._dicFailed.get(objProgram.strId, 0) + 1
        if intTimes == 2 and (strBefore := self.objKit.back(objProgram)):
            logApp.warning("Back to %s %s", objProgram.strName, strBefore)

    def prepare(self, objSite: WebsiteSettings) -> php.Ready:
        """Gets one more PHP for a website ready, beside the one for its visitors. Somebody else starts and ends it."""
        if self._pthRun is None:
            raise KitError("Turn the website on first.")
        intDatabase = self.objDatabase.intPort if objSite.strDatabase and self.objDatabase.running else 0
        pthSocket = self.objDatabase.pthSocket
        return php.prepare(self.objKit, objSite, self.own(objSite.strId), self._pthRun, intDatabase, pthSocket)

    def visit(self, strId: str) -> str:
        """Opens a website like a visitor. Returns what is wrong, or nothing."""
        objHave = self._dicPhps.get(strId)
        return self._ask(objHave.objPlace) if objHave is not None else "PHP does not answer."

    def php_open(self, objPlace: webserver.Place) -> bool:
        """Says if the PHP of a website can be reached."""
        return objPlace.pthSocket.exists() if objPlace.pthSocket is not None else answers(objPlace.intPhpPort)

    def _serve(self, objProgram: Program, lstPlaces: list[webserver.Place]) -> None:
        """Lets the web server run with these websites. It only starts again when its settings are other ones."""
        if not lstPlaces:
            self._objServer.stop()
            return
        lstCommand = webserver.command(self.objKit, objProgram, lstPlaces)
        pthSettings = next(Path(strOne) for strOne in lstCommand[1:] if strOne.endswith(("Caddyfile", ".conf")))
        strSettings = f"{lstCommand[0]}\n{pthSettings.read_text('utf-8')}"
        if self._objServer.running and strSettings == self._strSettings:
            return
        self._objServer.stop()
        self._strSettings, self._objProgram = strSettings, objProgram
        # Caddy wants a home of its own for its small files, and would complain without one.
        dicMore = {**php.surroundings(pthSettings.parent), "HOME": str(pthSettings.parent)}
        self._objServer.start(lstCommand, pthSettings.parent, dicMore, blnAlone=True)
        self._dblStarted = time.monotonic()

    def _wait(self, lstPlaces: list[webserver.Place]) -> None:
        """Waits until every website can be reached."""
        dblEnd = time.monotonic() + _WORDS
        while lstPlaces and not all(answers(objPlace.objSite.intPort) for objPlace in lstPlaces):
            if self._evtEnding.is_set() or not self._objServer.running or time.monotonic() > dblEnd:
                self._did_not_start(self._objProgram)
                raise KitError(f"{self._objProgram.strName} does not start. {self._last_words()}".strip())
            time.sleep(0.05)
        self._dicFailed.pop(self._objProgram.strId, None)

    def _last_words(self) -> str:
        """What the web server said last. Apache on Windows writes it down instead."""
        lstLines = list(self._objServer.objLast)
        with contextlib.suppress(OSError):
            pthErrors = self.objKit.data(self._objProgram) / "websites" / "errors.log"
            lstLines += pthErrors.read_bytes()[-4096:].decode("utf-8", "replace").splitlines()
        return lstLines[-1][-300:] if lstLines else ""

    def _ask(self, objPlace: webserver.Place, intAgain: int = 5) -> str:
        """Opens the start page like a visitor. Returns what is wrong, or nothing.

        A database that only just started turns some away, so a website with one is asked again after an error.
        """
        objAsk = urllib.request.Request(f"http://127.0.0.1:{objPlace.objSite.intPort}/", headers={"Host": "localhost"})
        objOpener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay())
        try:
            with objOpener.open(objAsk, timeout=20):
                return ""
        except urllib.error.HTTPError as excError:
            if excError.code in (502, 503, 504) and objPlace.php:
                return "PHP does not answer."
            if excError.code == 500:
                if intAgain and objPlace.objSite.strDatabase and not self._evtEnding.wait(1):
                    return self._ask(objPlace, intAgain - 1)
                return "It answers with an error. Look at its errors."
            if excError.code in (403, 404):
                return "It has no start page yet."
            return ""
        except OSError:
            # Slow is not broken. It answered at the port a moment ago.
            return ""

    def works_now(self, objPlace: webserver.Place) -> bool:
        """Says if the programs behind a website run at this moment."""
        objHave = self._dicPhps.get(objPlace.objSite.strId)
        return self._objServer.running and (not objPlace.php or (objHave is not None and objHave.objHelper.running))

    # Watching

    def _later(self) -> None:
        """Plans the next try."""
        self._dblAgain = time.monotonic() + _PAUSES[min(self._intFailed, len(_PAUSES) - 1)]
        self._intFailed += 1

    def due(self) -> bool:
        """Says if something ended by itself and has to be started again. Called every few seconds, so it is quick."""
        if not self._blnWanted or not self._lckWork.acquire(blocking=False):
            return False
        try:
            if self._dblAgain:
                return time.monotonic() >= self._dblAgain
            blnServer = bool(self._strSettings) and any(strWhy == "" for strWhy in self.dicStates.values())
            return (
                (blnServer and not self._objServer.running)
                or any(not objOne.objHelper.running for objOne in self._dicPhps.values())
                or self._tupVersions != self._versions()
                or (bool(self.objDatabase.intPort) and bool(self.objDatabase._tupChoice) and not self.objDatabase.running)
            )
        finally:
            self._lckWork.release()

    def proved(self) -> bool:
        """Says if everything has run long enough that nobody has to go back. Only once for each start."""
        return bool(self._dblWell) and time.monotonic() - self._dblWell > _PROVED

    def settle(self) -> None:
        """Deletes the versions before the ones in use."""
        self._dblWell = 0.0
        for objProgram in self._lstPrograms:
            self.objKit.settle(objProgram)

    def _versions(self) -> tuple[str, ...]:
        """What is installed of the programs in use."""
        return tuple(self.objKit.version(objProgram) for objProgram in self._lstPrograms)

    def _heard(self, strLine: str) -> None:
        """Keeps what the web server says in the log."""
        logApp.debug("Websites: %s", strLine)

    def restart(self, objProgram: Program) -> None:
        """Ends what uses a program, so that the next look starts it with the new version."""
        with self._lckWork:
            if objProgram is backends.MARIADB:
                self.objDatabase.stop()
            elif objProgram is self._objProgram:
                self._objServer.stop()
            for objOne in self._dicPhps.values():
                if objOne.objPlace.objSite.strPhp == objProgram.strId:
                    objOne.objHelper.stop()

    # Ending

    def stop(self) -> None:
        """Ends everything."""
        self._evtEnding.set()
        with self._lckWork:
            self._evtEnding.clear()
            self._blnWanted, self._dblAgain, self._intFailed = False, 0.0, 0
            self._objServer.stop()
            for objOne in self._dicPhps.values():
                objOne.objHelper.stop()
            self._dicPhps.clear()
            self.objDatabase.stop()
            self.dicStates, self._strSettings, self.strProblem, self._dblWell = {}, "", "", 0.0
            if self._pthRun is not None:
                shutil.rmtree(self._pthRun, ignore_errors=True)
                self._pthRun = None
                self._pthNotes.unlink(missing_ok=True)

    def _note(self) -> None:
        """Writes down what runs, in case the app is cut off."""
        dicAll: dict[str, float] = {}
        for intOne in (
            self._objServer.pid,
            self.objDatabase.pid,
            *(objOne.objHelper.pid for objOne in self._dicPhps.values()),
        ):
            with contextlib.suppress(psutil.Error):
                if intOne:
                    dicAll[str(intOne)] = psutil.Process(intOne).create_time()
        self.pthData.mkdir(parents=True, exist_ok=True)
        write_json(self._pthNotes, dicAll)

    def _end_leftovers(self) -> None:
        """Ends what still runs from the last time, because the app was cut off.

        A number alone would not be enough: the system gives it to another program later.
        """
        varRaw = read_json(self._pthNotes)
        lstEnding: list[psutil.Process] = []
        for strPid, varSince in varRaw.items() if isinstance(varRaw, dict) else ():
            with contextlib.suppress(psutil.Error, ValueError, TypeError):
                prcOne = psutil.Process(int(strPid))
                if abs(prcOne.create_time() - float(varSince)) < 1:
                    lstMore = prcOne.children(recursive=True)
                    for prcEach in (prcOne, *lstMore):
                        prcEach.terminate()
                    lstEnding += [prcOne, *lstMore]
        for prcOne in psutil.wait_procs(lstEnding, timeout=20)[1]:
            with contextlib.suppress(psutil.Error):
                prcOne.kill()
        self._pthNotes.unlink(missing_ok=True)


class _Stay(urllib.request.HTTPRedirectHandler):
    """Does not follow to other addresses. A website that sends somebody on works."""

    def redirect_request(self, *_tupMore: object) -> None:
        """Says no."""
        return
