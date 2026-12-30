"""The website's address on the internet: keeps the program behind it running, and knows if visitors get through."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping

from ..layout import WINDOWS
from ..tasks import Task
from . import front, tunnel, words
from .helper import Helper
from .kit import Kit, KitError
from .makers import CADDY, CLOUDFLARED, Program
from .renewal import Renewal

logApp = logging.getLogger(__name__)

QUICK, TUNNEL, DIRECT = "quick", "tunnel", "direct"
# A web server that the user runs. The app only gives the settings for it.
OWN = "own"
# How long to wait before the next try, longer each time. Cloudflare refuses who asks for too many addresses.
_PAUSES = (5.0, 20.0, 60.0, 300.0)
_KNOWN = 45.0  # Seconds until a new name has to be found. Some that Cloudflare gives never are.
_OTHERS = 2  # How many other names are asked for then. The last one is told even when it cannot be found yet.
_PATIENCE = 60.0  # Seconds until something has to work.
_PROVED = 600.0  # Seconds a new version has to work before the old one goes.


def program_for(strWay: str, strServer: str = "") -> Program:
    """The program behind one kind of address. ``strServer`` is the web server the user chose."""
    if strWay != DIRECT:
        return CLOUDFLARED
    return next((objOne for objOne in front.SERVERS if objOne.strId == strServer), CADDY)


class Door:
    """The way in from the internet: one address for this computer's website, and more names for other ones."""

    def __init__(self, objKit: Kit, fncChanged: Callable[[], None]) -> None:
        """``fncChanged`` is called when the address or its state is another one."""
        self.objKit, self._fncChanged = objKit, fncChanged
        self.strWay = ""
        self.objProgram = CLOUDFLARED
        # The name visitors type, as soon as it is known.
        self.strName = ""
        self.strProblem = ""
        # More names that come in here, each with the port it leads to, and the ones that work.
        self.dicMore: dict[str, int] = {}
        self.setOpen: set[str] = set()
        self._intPort = 0
        self._intFailed = self._intOthers = 0
        self._dblStarted = self._dblAgain = self._dblOpened = self._dblReady = 0.0
        self._objHelper = Helper("door", self._heard)
        self._objRenewal = Renewal(self._new_certificate, self._say)
        self._lckWork = threading.RLock()
        self._blnProving = False

    @property
    def blnOpen(self) -> bool:
        """Says if visitors get through under the main address."""
        return bool(self.strName) and self.strName in self.setOpen

    @property
    def dicNames(self) -> dict[str, int]:
        """All names and where they lead, the main one first. Only an address of one's own can have more of them."""
        dicMain = {"" if self.strWay == QUICK else self.strName: self._intPort}
        return dicMain if self.strWay == QUICK else {**dicMain, **self.dicMore}

    @property
    def address(self) -> str:
        """What visitors type, or nothing while it does not work."""
        return f"https://{self.strName}" if self.blnOpen and self.strName else ""

    def start(self, strWay: str, strName: str, intPort: int, strServer: str = "") -> None:
        """Opens the address and leads it to ``intPort`` on this computer."""
        with self._lckWork:
            self.stop()
            self.strWay, self._intPort, self.objProgram = strWay, intPort, program_for(strWay, strServer)
            self._intFailed = self._intOthers = 0
            self.strName = "" if strWay == QUICK else strName
            if strWay == OWN:
                # shortcut: it counts as open at once. Only the user's web server knows if it is.
                self._opened()
                return
            self.objKit.end_leftovers(self.objProgram)
            self._objRenewal.start()
            self._begin()

    def lead(self, dicMore: Mapping[str, int]) -> None:
        """Lets other names in here too, each to a port of its own. The main address is away for a second."""
        with self._lckWork:
            if dict(dicMore) == self.dicMore:
                return
            self.dicMore = dict(dicMore)
            if self.strWay in (DIRECT, TUNNEL):
                self._objHelper.stop()
                self._begin()

    def _begin(self) -> None:
        """Starts the program behind it."""
        self.setOpen.clear()
        self._dblStarted, self._dblAgain, self._dblReady = time.monotonic(), 0.0, 0.0
        try:
            if self.strWay == DIRECT:
                lstWords, dicMore = front.command(self.objKit, self.objProgram, self.dicNames), None
            else:
                lstWords = tunnel.command(self.objKit, self.dicNames)
                dicMore = tunnel.surroundings(self.objKit.data(CLOUDFLARED))
            self._objHelper.start(lstWords, self.objKit.data(self.objProgram), dicMore)
        except (KitError, OSError) as excError:
            self._fail(str(excError) if isinstance(excError, KitError) else self._refused(excError))

    def _refused(self, excError: OSError) -> str:
        """Words for a program that the system does not start."""
        strWhy = f"{self.objProgram.strName} could not be started: {excError.strerror or excError}."
        return f"{strWhy} A virus scanner may have removed it." if WINDOWS else strWhy

    def stop(self) -> None:
        """Closes the address."""
        with self._lckWork:
            self._objRenewal.stop()
            self._objHelper.stop()
            self.strWay, self.strName, self.strProblem = "", "", ""
            self.setOpen.clear()

    # What the program says

    def _heard(self, strLine: str) -> None:
        """Reads from one line how it is going."""
        if self.strWay == DIRECT:
            if strProblem := words.problem_in(strLine):
                self._say(strProblem)
            return
        if self.strWay == QUICK and (objFound := tunnel.QUICK.search(strLine)):
            self.strName = objFound[1]
        if tunnel.READY not in strLine:
            return
        if self.strWay == QUICK and not self.blnOpen:
            # The name is so new that it cannot be found everywhere yet. The tick finds out when it can.
            self._dblReady = self._dblReady or time.monotonic()
        else:
            self._opened()

    def _opened(self, setWork: set[str] | None = None) -> None:
        """Visitors get through now. ``setWork`` has the names that work, when not all of them do."""
        setAll = {self.strName, *(self.dicMore if self.strWay != QUICK else ())}
        setBefore, self.setOpen = self.setOpen, setAll if setWork is None else setWork & setAll
        self._intFailed, self._dblOpened = 0, time.monotonic()
        if self.setOpen == setAll:
            self.strProblem = ""
        if self.setOpen != setBefore:
            self._fncChanged()

    def _say(self, strProblem: str) -> None:
        """Keeps what is wrong for the page."""
        if strProblem != self.strProblem:
            self.strProblem = strProblem
            logApp.warning("The address on the internet does not work: %s", strProblem)
            self._fncChanged()

    def _fail(self, strProblem: str) -> None:
        """Plans the next try."""
        self.setOpen.clear()
        self._objHelper.stop()
        self._dblAgain = time.monotonic() + _PAUSES[min(self._intFailed, len(_PAUSES) - 1)]
        self._intFailed += 1
        # A version that never worked goes, and the one before comes back.
        if self._intFailed == 2 and (strBefore := self.objKit.back(self.objProgram)):
            logApp.warning("Back to %s %s", self.objProgram.strName, strBefore)
            self._dblAgain = time.monotonic()
        self._say(self.strProblem if self.strWay == DIRECT and self.strProblem else strProblem)

    # Keeping it open

    def tick(self) -> None:
        """Starts it again when it ended, and finds out if it works. Called every few seconds."""
        with self._lckWork:
            if self.strWay in ("", OWN):
                return
            dblNow = time.monotonic()
            if self._dblAgain:
                if dblNow >= self._dblAgain:
                    self._begin()
                return
            if not self._objHelper.running:
                self._fail(self._why_ended())
                return
            if self.objProgram in front.HELPED:
                self._objRenewal.look(self.objKit.data(self.objProgram), self.dicNames)
            blnAll = self.setOpen.issuperset(self.dicNames)
            if self.strWay == DIRECT and not self._blnProving and (not blnAll or dblNow - self._dblOpened > 60):
                self._blnProving = True
                threading.Thread(target=self._prove, args=(tuple(self.dicNames),), name="door-proof", daemon=True).start()
            if self._dblReady and not self.blnOpen and self.strName and not self._blnProving:
                self._blnProving = True
                threading.Thread(target=self._find, args=(self.strName,), name="door-name", daemon=True).start()
            if self.blnOpen:
                if dblNow - self._dblStarted > _PROVED:
                    self.objKit.settle(self.objProgram)
            elif self.strWay != DIRECT and not self._dblReady and dblNow - self._dblStarted > _PATIENCE:
                self._fail("Cloudflare cannot be reached. A firewall may block port 7844.")

    def _find(self, strName: str) -> None:
        """Opens a new address as soon as its name can be found."""
        try:
            blnKnown = tunnel.known(strName)
        finally:
            self._blnProving = False
        with self._lckWork:
            if strName != self.strName or not self._dblReady or self.strWay != QUICK:
                return
            dblWaited = time.monotonic() - self._dblReady
            if blnKnown or (blnKnown is None and dblWaited > 10):
                self._opened()
            elif blnKnown is False and dblWaited > _KNOWN:
                if self._intOthers >= _OTHERS:
                    self._opened()
                    return
                self._intOthers += 1
                logApp.warning("Nobody can find %s, so Cloudflare is asked for another name", strName)
                self._objHelper.stop()
                self.strName = ""
                self._begin()

    def _prove(self, tupNames: tuple[str, ...]) -> None:
        """Asks every website for its certificate, like a browser would."""
        try:
            setWork = {strName for strName in tupNames if front.proved(strName)}
        finally:
            self._blnProving = False
        if tupNames != tuple(self.dicNames) or self.strWay != DIRECT:
            return
        blnLost = bool(self.setOpen - setWork)
        if setWork:
            self._opened(setWork)
        elif blnLost:
            self.setOpen.clear()
        if blnLost:
            self._say("The website has no valid certificate any more.")

    def _new_certificate(self) -> None:
        """Starts the web server again, because it reads its certificate only then."""
        with self._lckWork:
            if self.objProgram in front.HELPED and self.strWay == DIRECT:
                self._objHelper.stop()
                self.strProblem = ""
                self._begin()

    def _why_ended(self) -> str:
        """Words for a program that ended by itself."""
        strAll = "\n".join(self._objHelper.objLast)
        if self.strWay == DIRECT:
            lstLines = [*self._objHelper.objLast, *front.last_words(self.objKit, self.objProgram)]
            lstFound = [strWords for strLine in lstLines if (strWords := words.problem_in(strLine))]
            return lstFound[-1] if lstFound else f"{self.objProgram.strName} ended. The app starts it again."
        if self.strWay == QUICK and "quick Tunnel" in strAll and not self.strName:
            return "Cloudflare gave no address. The app tries again."
        if "SRV" in strAll or "dial" in strAll or "lookup" in strAll:
            return "Cloudflare cannot be reached. A firewall may block port 7844."
        if "Unauthorized" in strAll or "not found" in strAll.lower():
            return "Cloudflare does not know this tunnel any more. Connect it again."
        return "The tunnel ended. The app starts it again."

    def update(self, objTask: Task, strLine: str | None = None) -> str:
        """Gets the newest version of the program behind it, or of the line somebody chose, and starts it with that."""
        with self._lckWork:
            strWay, strName, intPort, objProgram = self.strWay, self.strName, self._intPort, self.objProgram
        strVersion = self.objKit.install(objProgram, objTask, strLine)
        if strWay == DIRECT:
            front.give_rights(self.objKit, objProgram, objTask)
        with self._lckWork:
            if strWay and self.strWay == strWay and self.objProgram is objProgram:
                self.start(strWay, "" if strWay == QUICK else strName, intPort, objProgram.strId)
        return strVersion
