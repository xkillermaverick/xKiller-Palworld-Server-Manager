"""Looks for new versions of the add-ons that are installed, once a day."""

from __future__ import annotations

import threading
import time

from .. import addons
from ..addons import SAVE_TOOLS, Addon
from ..download import DownloadError
from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime

DAY = 86400


class AddonUpdates(BaseRuntime):
    """Knows which add-ons have a newer version, and installs them if the user wants that."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without knowing of any version."""
        super().__init__(objEngine)
        self.dicNewest: dict[str, str] = {}
        self.dblCheckedAt: float | None = None
        self.strProblem = ""
        self._dblNext = time.time() + 45
        self._setSaid: set[tuple[str, str]] = set()
        self._lckChecking = threading.Lock()

    def tick(self, dblNow: float) -> None:
        """Looks once a day, and installs when nobody is playing."""
        if dblNow >= self._dblNext:
            self._dblNext = dblNow + DAY
            self.objEngine.background(self.check, "addon-update-check")
        elif self.objEngine.settings.objAddonUpdate.blnInstall and not self.objEngine.busy:
            self._install()

    def installed(self) -> list[tuple[Addon, str]]:
        """The add-ons this app installed, with their versions."""
        objEngine = self.objEngine
        lstFound = [(objAddon, objEngine.objAddons.version(objAddon, objEngine.objLayout)) for objAddon in addons.ALL]
        return [(objAddon, strHave) for objAddon, strHave in lstFound if strHave]

    def newer(self) -> list[tuple[Addon, str]]:
        """The add-ons with a newer version that the server was not seen to fail with."""
        return [
            (objAddon, self.dicNewest[objAddon.strId])
            for objAddon, strHave in self.installed()
            if self.dicNewest.get(objAddon.strId, strHave)
            not in (strHave, self.objEngine.objAddons.failed_version(objAddon))
        ]

    def check(self) -> None:
        """Asks for the newest version of everything that is installed."""
        objEngine = self.objEngine
        with self._lckChecking:
            self.strProblem = ""
            blnWindows = objEngine.objLayout.blnWindows if objEngine.objLayout else addons.WINDOWS
            for objAddon, _ in self.installed():
                try:
                    objRelease = addons.latest(objAddon, addons.WINDOWS if objAddon is SAVE_TOOLS else blnWindows)
                except DownloadError as excError:
                    self.strProblem = str(excError)
                    continue
                self.dicNewest[objAddon.strId] = objRelease.strVersion
            if not self.strProblem:
                self.dblCheckedAt = time.time()
            for objAddon, strNewest in self.newer():
                if (objAddon.strId, strNewest) not in self._setSaid:
                    self._setSaid.add((objAddon.strId, strNewest))
                    objEngine.announce_event(Kind.UPDATE_AVAILABLE, f"{objAddon.strName} {strNewest} is out", "", Level.INFO)

    def _install(self) -> None:
        """Installs one new version. The next one waits its turn."""
        objMetrics = self.objEngine.objSnapshot.objMetrics
        if objMetrics is not None and objMetrics.intPlayers:
            return
        for objAddon, _ in self.newer()[:1]:
            # When the download fails, it is not tried again until the next look.
            self.dicNewest.pop(objAddon.strId)
            try:
                self.objEngine.install_addon(objAddon)
            except Busy:
                self._dblNext = 0.0


def create(objEngine: Engine) -> AddonUpdates:
    """Makes this feature for the engine."""
    return AddonUpdates(objEngine)
