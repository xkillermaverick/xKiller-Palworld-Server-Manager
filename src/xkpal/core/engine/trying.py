"""Tries a new Palworld on a hidden copy of the server first."""

from __future__ import annotations

import functools
import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import psutil

from .. import account, addons, backup, saves, versions
from ..addons import PALDEFENDER, Addons
from ..backup import BackupError
from ..events import Kind, Level
from ..files import read_json
from ..layout import COPY_FOLDER, ServerLayout
from ..paths import AppPaths, profiles
from ..process import LaunchError
from ..steamcmd import SteamError
from ..tasks import Task
from ..text import size
from ..versions import VersionError
from .states import LogLine
from .steps import Steps

if TYPE_CHECKING:
    from ..modstore.keeper import Origin
    from ..trial import Verdict
    from ..trial.double import Double

logApp = logging.getLogger(__name__)

# What a small world needs. A server that runs says itself how much more it is.
_LEAST_MEMORY = 2 * 1024**3


def _others(objTarget: ServerLayout) -> list[ServerLayout]:
    """The other servers this app looks after on this computer, for the same system as this one."""
    lstFound = []
    for strProfile in ("", *profiles()):
        varRead = read_json(AppPaths.default(strProfile).settings)
        varServer = varRead.get("server") if isinstance(varRead, dict) else None
        strFolder = varServer.get("folder") if isinstance(varServer, dict) else None
        if isinstance(strFolder, str) and strFolder and Path(strFolder).resolve() != objTarget.pthRoot.resolve():
            lstFound.append(ServerLayout(Path(strFolder), objTarget.blnWindows))
    return lstFound


class Trying(Steps):
    """Tries a new Palworld on a hidden copy of the server first."""

    @functools.cached_property
    def _dicVerdict(self) -> dict[str, Verdict | None]:
        """The last answer, read once. It is asked for with every look at the server."""
        from ..trial import Verdict

        return {"last": Verdict.read(self.objPaths.pthRoot / "test-run.json")}

    @property
    def verdict(self) -> Verdict | None:
        """What the last test found out."""
        return self._dicVerdict["last"]

    def verdict_on(self, strBuild: str) -> Verdict | None:
        """The answer about this build with the mods that are on now, if it was tested."""
        objVerdict = self.verdict
        if objVerdict is None or objVerdict.strBuild != strBuild or self.objLayout is None:
            return None
        from ..trial import fingerprint

        return objVerdict if objVerdict.about(strBuild, fingerprint(self.objLayout)) else None

    @property
    def can_try(self) -> bool:
        """Says if a copy can run here. A server that another program looks after has its files and ports from there."""
        return self.objLayout is not None and not self.distant and self.settings.objServer.objWay.strWay != "kept"

    def try_update(self) -> Task:
        """Tests the newest version, or the installed one with its mods when there is no newer one."""
        if not self.can_try:
            raise LaunchError("Another program looks after this server, so it cannot be copied.")

        def work(objTask: Task) -> None:
            """The job itself."""
            objVerdict = self._try(objTask, self._newest(objTask))
            if objVerdict.blnGood:
                self.announce_event(Kind.NOTE, "Test passed", objVerdict.words, Level.GOOD)
            else:
                self.announce_event(Kind.NOTE, "Test failed", objVerdict.words, Level.WARNING)

        return self._begin("Testing the update", None, work)

    def _newest(self, objTask: Task) -> str:
        """The newest build, or nothing when Steam does not say."""
        objTask.update("Looking for the newest version")
        with self.lckSteamLock:
            return self.steamcmd.latest_build(objTask)

    def _bring_here(self, objTask: Task, objTarget: ServerLayout) -> bool:
        """Copies the newest version from another server on this computer, when one has it already.

        Steam still looks at every file afterwards, and then has nothing to send. When this does not work, everything is
        done the usual way, so nobody has to know about it.
        """
        if self.settings.objServer.objWay.strWay == "kept":
            return False
        objTested = versions.tested(objTarget) if objTarget.installed else None
        if objTested is not None and self._put_in_place(objTask, objTarget, objTested):
            return True
        if not self.settings.objServerUpdate.blnFromHere:
            return False
        lstOthers = [objOne for objOne in _others(objTarget) if versions.whole(objOne)]
        if not lstOthers:
            return False
        strNewest = self._newest(objTask)
        objFrom = next((objOne for objOne in lstOthers if objOne.installed_build() == strNewest), None)
        if not strNewest or objFrom is None or objTarget.installed_build() == strNewest:
            return False
        try:
            versions.bring(objFrom, objTarget, objTask)
            versions.thin(objTarget, self.objVersions, self.settings.objServerUpdate.intKeepVersions)
        except (VersionError, OSError) as excError:
            logApp.info("The new version was not copied from %s: %s", objFrom.pthRoot, excError)
            return False
        return True

    def _put_in_place(self, objTask: Task, objTarget: ServerLayout, objTested: versions.Kept) -> bool:
        """Uses the version that was downloaded for the test, as long as Steam has no newer one."""
        strNewest = self._newest(objTask)
        if not strNewest or objTested.objVersion.strBuild != strNewest:
            versions.forget_tested(objTarget)
            return False
        objTask.update("Changing the version", blnCanCancel=False)
        try:
            versions.swap(objTarget, objTested)
            versions.thin(objTarget, self.objVersions, self.settings.objServerUpdate.intKeepVersions)
        except (VersionError, OSError) as excError:
            logApp.info("The tested version was not used: %s", excError)
            versions.forget_tested(objTarget)
            return False
        finally:
            objTask.update(blnCanCancel=True)
        return True

    def _try_first(self, objTask: Task) -> None:
        """Tests an update before it is installed, if the owner wants that. Stops the update when it does not work."""
        if not self.settings.objServerUpdate.blnTryFirst or not self.can_try or self.objLayout is None:
            return
        if not account.works(self, "tool.trial"):
            return
        if not saves.list_worlds(self.objLayout):
            return
        strNewest = self._newest(objTask)
        if strNewest in ("", self.objLayout.installed_build()):
            return
        objVerdict = self.verdict_on(strNewest) or self._try(objTask, strNewest)
        if not objVerdict.blnGood:
            raise LaunchError(f"{objVerdict.words} Your server stays as it is.")

    def refused(self, strBuild: str) -> bool:
        """Says if a test already found out that this build does not work here, so nobody tries it over and over."""
        objVerdict = self.verdict_on(strBuild) if self.settings.objServerUpdate.blnTryFirst else None
        return objVerdict is not None and not objVerdict.blnGood

    def _try(self, objTask: Task, strNewest: str) -> Verdict:
        """The test of a new Palworld, from the backup to the answer."""
        objLayout = self._need()[0]

        def update(objCopy: Double, pthFolder: Path) -> None:
            """Puts the new version into the copy, and the PalDefender that goes with it."""
            if strNewest not in ("", objCopy.objLayout.installed_build()):
                self._bring_here(objTask, objCopy.objLayout)
                with self.lckSteamLock:
                    objCopy.objProcess.install(self.steamcmd, objTask, lambda strLine: self.objBus.publish(LogLine(strLine)))
                self._need_runtime(objTask, objCopy.objLayout)
                self._renew_guard_of(objCopy, pthFolder, objTask)

        def keep(objCopy: Double) -> None:
            """Saves the download for the real update."""
            if objCopy.objLayout.installed_build() != objLayout.installed_build():
                versions.set_aside(objCopy.objLayout, objLayout)

        objVerdict = self._fly(objTask, update, keep)
        objVerdict.keep(self.objPaths.pthRoot / "test-run.json")
        self._dicVerdict["last"] = objVerdict
        return objVerdict

    def _try_mod(self, pthFile: Path, objFrom: Origin, strReplaces: str, objTask: Task) -> None:
        """Tests a new version of a mod on a copy, if the owner wants that. Raises LaunchError when it does not run."""
        if not self.settings.objModStore.blnTryFirst or not self.can_try or not account.works(self, "tool.trial"):
            return
        objLayout = self._need()[0]
        if not saves.list_worlds(objLayout):
            return

        def update(objCopy: Double, pthFolder: Path) -> None:
            """Puts the new version in the place of the old one, in the copy only."""
            objKeeper = self.objMods.carried(objLayout, objCopy.objLayout, pthFolder / "mods.json")
            objKeeper.put(objCopy.objLayout, pthFile, objFrom, strReplaces=strReplaces)

        objVerdict = self._fly(objTask, update, lambda _objCopy: None, blnBlame=False)
        if not objVerdict.blnGood:
            raise LaunchError(
                f"The server does not run with the new {objFrom.strName}, so the old one stays. {objVerdict.words}"
            )

    def _fly(
        self,
        objTask: Task,
        fncUpdate: Callable[[Double, Path], None],
        fncKeep: Callable[[Double], None],
        *,
        blnBlame: bool = True,
    ) -> Verdict:
        """One test run with a fresh copy of the server and of its world. The copy is gone afterwards."""
        from ..trial import Flight, TrialError
        from ..trial.double import Double

        objLayout, objProcess, _ = self._need()
        objUsage = objProcess.usage() if objProcess.running() else None
        intNeed = max(_LEAST_MEMORY, objUsage.intMemory if objUsage else 0)
        if psutil.virtual_memory().available < intNeed:
            raise LaunchError(f"The test needs {size(intNeed)} of free memory for a second server.")

        def look() -> None:
            """Ends the test when the real server closes, because bringing that back comes first."""
            if objUsage is not None and not objProcess.running():
                raise TrialError("Your server closed during the test, so the test ended.")

        with tempfile.TemporaryDirectory(prefix="xkpal-") as strFolder:
            if objUsage is not None:
                self._save_now(objTask)
            try:
                objWorld = backup.create(objLayout, Path(strFolder), "test", objTask)
                objDouble = Double(objLayout, self.settings.objServer, self.objPaths.pthRoot, self.objPaths.logs)
                return Flight(objDouble, objWorld, objTask, look).run(
                    lambda objCopy: fncUpdate(objCopy, Path(strFolder)), fncKeep, blnBlame=blnBlame
                )
            except (TrialError, BackupError, SteamError) as excError:
                raise LaunchError(str(excError)) from excError

    def _renew_guard_of(self, objCopy: Double, pthFolder: Path, objTask: Task) -> None:
        """The real server would get a new PalDefender together with the new Palworld, so the copy does as well."""
        if not objCopy.objGuard.installed or not self.settings.objServerUpdate.blnGuardToo:
            return
        blnWindows = objCopy.objLayout.blnWindows
        if addons.latest(PALDEFENDER, blnWindows).strVersion != self.objAddons.version(PALDEFENDER, self.objLayout):
            Addons(pthFolder / "addons.json", pthFolder).install(PALDEFENDER, objCopy.objLayout, objTask)

    @property
    def copied(self) -> bool:
        """Says if there is a copy now."""
        return self.objLayout is not None and (self.objLayout.pthRoot / COPY_FOLDER).is_dir()

    def _forget_copy(self) -> None:
        """Deletes a copy that is still there, for example after a power cut."""
        if self.objLayout is not None and self.copied:
            from ..trial import clear

            clear(self.objLayout)
            shutil.rmtree(self.objPaths.logs / "test-run", ignore_errors=True)
