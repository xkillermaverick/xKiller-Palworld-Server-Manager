"""Looks for a newer Python and newer packages, once a day."""

from __future__ import annotations

import threading
import time

from .. import pieces
from ..download import DownloadError
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..tasks import Task

DAY = 86400


class PieceUpdates(BaseRuntime):
    """Knows which parts of the app have a newer version, and gets them ready if the user wants that."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with what is installed, without knowing what is newer."""
        super().__init__(objEngine)
        self.lstPieces: list[pieces.Piece] = []
        self.strPython = ""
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
        self.check()
        blnWanted = self.objEngine.settings.objPieceUpdate.blnInstall and pieces.home() is not None
        if blnWanted and self.newer and not pieces.waiting() and not pieces.refused(self.newer):
            try:
                self.get_ready()
            except DownloadError as excError:
                self.objEngine.report_problem("The newest packages were not used", str(excError))

    def check(self) -> None:
        """Asks for the newest version of everything the app is made of."""
        with self._lckWork:
            self.strProblem = ""
            for fncLook in (self._look_for_packages, self._look_for_python):
                try:
                    fncLook()
                except DownloadError as excError:
                    self.strProblem = str(excError)
            if not self.strProblem:
                self.dblCheckedAt = time.time()

    def _look_for_packages(self) -> None:
        """Finds newer packages. A finished program has none of its own to update."""
        if not pieces.is_frozen():
            self.lstPieces = pieces.look()

    def _look_for_python(self) -> None:
        """Finds a newer Python, and says so once."""
        self.strPython = "" if pieces.is_frozen() else pieces.newest_python()
        # On Linux, Python comes with the system's own updates, so a message would only be noise.
        if self.strPython and self.strPython != self._strSaid and pieces.python_command(self.strPython):
            self._strSaid = self.strPython
            self.objEngine.announce_event(
                Kind.UPDATE_AVAILABLE, f"Python {self.strPython} is out", "Open Updates to get it.", Level.INFO
            )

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
