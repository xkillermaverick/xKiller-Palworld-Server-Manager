"""Looks for a newer Python, newer packages and newer parts from Microsoft, once a day."""

from __future__ import annotations

import functools
import threading
import time

from .. import bundle, pieces, runtimes
from ..download import DownloadError
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..hosting.kit import KitError
from ..layout import WINDOWS
from ..tasks import Task

DAY = 86400


class PieceUpdates(BaseRuntime):
    """Knows which parts of the app have a newer version, and gets them ready if the user wants that."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with what is installed, without knowing what is newer."""
        super().__init__(objEngine)
        self.lstPieces: list[pieces.Piece] = []
        self.strPython = ""
        self.tupVisual: runtimes.Version = ()
        self.strProblem = ""
        self.strBusy = ""
        self.dblCheckedAt: float | None = None
        self._strSaid = ""
        self._dblNext = time.time() + 90
        self._lckWork = threading.Lock()

    def tick(self, dblNow: float) -> None:
        """Looks once a day."""
        if dblNow >= self._dblNext:
            self._dblNext = dblNow + DAY
            self.objEngine.background(self._daily, "piece-update-check")

    @property
    def newer(self) -> list[pieces.Piece]:
        """The packages that can be updated."""
        return [objPiece for objPiece in self.lstPieces if objPiece.newer]

    def _daily(self) -> None:
        """Looks, and gets the new packages ready when the user chose that."""
        self.check(blnDaily=True)
        blnWanted = self.objEngine.settings.objPieceUpdate.blnInstall and pieces.can_prepare()
        if blnWanted and self.newer and not pieces.waiting() and not pieces.refused(self.newer):
            try:
                self.get_ready()
            except DownloadError as excError:
                self.objEngine.report_problem("The newest packages were not used", str(excError))

    def check(self, *, blnDaily: bool = False) -> None:
        """Asks for the newest version of everything the app is made of."""
        with self._lckWork:
            self.strProblem = ""
            fncPrograms = functools.partial(self._look_for_programs, blnDaily=blnDaily)
            for fncLook in (self._look_for_packages, self._look_for_python, self._look_for_visual, fncPrograms):
                try:
                    fncLook()
                except (DownloadError, KitError) as excError:
                    self.strProblem = str(excError)
            if not self.strProblem:
                self.dblCheckedAt = time.time()
            self._try_python(blnAsked=not blnDaily)

    def _look_for_packages(self) -> None:
        """Finds newer packages."""
        self.lstPieces = pieces.look()

    def _look_for_visual(self) -> None:
        """Finds a newer Microsoft Visual C++, which the server needs on Windows."""
        if WINDOWS and not self.objEngine.distant:
            self.tupVisual = runtimes.newest()

    def _look_for_programs(self, *, blnDaily: bool) -> None:
        """Finds newer programs for the websites. Once a day they are installed too, when the user chose that."""
        for strFeature in ("site", "websites"):
            objPart = self.objEngine.objFeatures.get(strFeature)
            if objPart is not None:
                objPart.look_for_programs(blnInstall=blnDaily and self.objEngine.settings.objPieceUpdate.blnInstall)

    def _look_for_python(self) -> None:
        """Finds a newer Python, and says so once. The finished program brings its own, which comes with its download."""
        self.strPython = "" if pieces.is_finished() else pieces.newest_python()
        # On Linux, Python comes with the system's own updates, so a message would only be noise.
        if self.strPython and self.strPython != self._strSaid and pieces.python_command(self.strPython):
            self._strSaid = self.strPython
            self.objEngine.announce_event(
                Kind.UPDATE_AVAILABLE, f"Python {self.strPython} is out", "Open Updates to get it.", Level.INFO
            )

    def try_python(self) -> tuple[bool, str]:
        """Somebody chose which Python to use. Says if that went well, and what to tell them."""
        with self._lckWork:
            return self._try_python(blnAsked=True)

    def _try_python(self, *, blnAsked: bool = False) -> tuple[bool, str]:
        """Tests the finished program with the Python of this computer that was chosen, and says how that ended.

        One that failed is only tested again when somebody asks, or when it changed.
        """
        if not pieces.is_finished():
            return True, ""
        strHow = self.objEngine.settings.objPieceUpdate.strPython
        objOther = None if strHow == "own" else bundle.find_python(blnAny=strHow == "computer")
        if objOther is None:
            blnChanged = bundle.leave_python()
            if strHow == "computer":
                return False, "There is no Python on this computer that the app can use. The built-in one stays."
            return True, "The app uses its built-in Python from the next start on." if blnChanged else ""
        objLast = bundle.tested(objOther)
        if objLast is not None and not objLast.strWhy and bundle.start.read_choice(bundle.USE).strPython:
            return True, ""
        if objLast is not None and objLast.strWhy and not blnAsked:
            return False, ""
        objTask = Task(f"Testing Python {objOther.strVersion}", self._progress)
        try:
            strWhy = bundle.try_python(objOther, objTask)
        finally:
            self.strBusy = ""
        if strWhy:
            strWords = f"Python {objOther.strVersion} on this computer had an error, so the built-in one is used. {strWhy}"
            self.objEngine.announce_event(Kind.NOTE, "The built-in Python is used", strWords, Level.WARNING)
            return False, strWords
        strWords = "The app uses it from the next start on."
        self.objEngine.announce_event(Kind.APP_UPDATE, f"Python {objOther.strVersion} passed the test", strWords)
        return True, f"Python {objOther.strVersion} passed the test. {strWords}"

    def get_ready(self) -> None:
        """Downloads the newest packages and tries them out beside the ones in use."""
        with self._lckWork:
            objTask = Task("Updating packages", self._progress)
            try:
                pieces.prepare(objTask)
            finally:
                self.strBusy = ""
            self.objEngine.announce_event(
                Kind.APP_UPDATE, "New packages are ready", "They were tried out, and are used from the next start on."
            )

    def _progress(self, objTask: Task) -> None:
        """Keeps the last words of the job for the window."""
        self.strBusy = objTask.strDetail


def create(objEngine: Engine) -> PieceUpdates:
    """Makes this feature for the engine."""
    return PieceUpdates(objEngine)
