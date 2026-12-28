"""Looks after Microsoft's parts that the server needs on Windows."""

from __future__ import annotations

import time

from .. import runtimes
from ..events import Kind, Level
from ..layout import WINDOWS, ServerLayout
from ..process import LaunchError
from ..runtimes import Runtime, RuntimeProblem
from ..tasks import Task
from .distant import Distant

_AGAIN = 30.0  # The window asks every second or two, and a missing part does not come back by itself.


class RuntimeJobs(Distant):
    """Looks after Microsoft's parts that the server needs on Windows."""

    _tupMissing: tuple[float, bool] = (0.0, False)

    @property
    def runtime_missing(self) -> bool:
        """Says if this server cannot start before Microsoft Visual C++ is installed or renewed."""
        if not WINDOWS or self.objLayout is None or not self.objLayout.blnWindows or not self.objLayout.installed:
            return False
        dblNow = time.monotonic()
        if not self._tupMissing[0] or dblNow - self._tupMissing[0] > _AGAIN:
            self._tupMissing = (dblNow, runtimes.missing(runtimes.VISUAL, self.objLayout))
        return self._tupMissing[1]

    def add_runtime(self, objRuntime: Runtime, *, intSeconds: int = 0) -> Task:
        """Installs or updates one part. A running server uses it, so it restarts."""

        def work(objTask: Task) -> None:
            """The job itself."""
            try:
                with self._pause(objTask, "Server restarting", intSeconds, blnStartAnyway=True):
                    self._add_runtime(objRuntime, self.objLayout, objTask)
            except RuntimeProblem as excError:
                raise LaunchError(str(excError)) from excError
            strVersion = runtimes.said(runtimes.version_here(objRuntime))
            self.announce_event(Kind.UPDATED, f"{objRuntime.strName} is ready", f"Version {strVersion}", Level.GOOD)

        return self._begin(f"Installing {objRuntime.strName}", None, work)

    def _add_runtime(self, objRuntime: Runtime, objLayout: ServerLayout | None, objTask: Task) -> None:
        """Installs one part, and looks again the next time somebody asks what is missing."""
        try:
            runtimes.add(objRuntime, objLayout, self.objPaths.downloads, objTask)
        finally:
            self._tupMissing = (0.0, False)

    def _need_runtime(self, objTask: Task, objLayout: ServerLayout | None) -> None:
        """Makes sure that the server can start. Without this part Windows would only show a strange error."""
        if objLayout is None or not objLayout.blnWindows or not runtimes.missing(runtimes.VISUAL, objLayout):
            return
        try:
            self._add_runtime(runtimes.VISUAL, objLayout, objTask)
        except RuntimeProblem as excError:
            raise LaunchError(f"The server needs {runtimes.VISUAL.strName}. {excError}") from excError

    def _offer_runtime(self, objTask: Task, objLayout: ServerLayout) -> bool:
        """Installs what is missing while the server is installed. It can wait until the first start when that fails."""
        try:
            self._need_runtime(objTask, objLayout)
        except LaunchError as excError:
            self.announce_event(Kind.NOTE, f"{runtimes.VISUAL.strName} is still missing", str(excError), Level.WARNING)
            return False
        return True
