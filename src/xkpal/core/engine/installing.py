"""Installs and updates the server, and goes back to an older version of it."""

from __future__ import annotations

import logging
import shlex
from pathlib import Path
from typing import TYPE_CHECKING

from .. import account, backup, saves, versionlist, versions, ways
from ..backup import Backup
from ..events import Kind, Level
from ..layout import MAC
from ..process import LaunchError
from ..programs import open_console
from ..steamcmd import SteamCmd, SteamError, check_space
from ..tasks import Task
from ..versions import VersionError
from .states import PROBLEMS, LogLine, SettingsChanged, State
from .trying import Trying

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class Installing(Trying):
    """Installs and updates the server, and goes back to an older version of it."""

    def install_server(self, pthFolder: Path | None = None, *, intSeconds: int = 0, blnTry: bool = True) -> Task:
        """Install, update or repair. A running server is stopped first and started again after.

        ``blnTry`` off skips the test on a copy, for an owner who wants the new version anyway.
        """
        if self.distant and pthFolder is None:
            return self._update_distant(intSeconds)
        if self.settings.objServerUpdate.blnStay and pthFolder is None and self.objLayout and self.objLayout.installed:
            strHave = self.objVersions.know(versions.identify(self.objLayout)).title
            raise LaunchError(
                f"The server stays on the one it has ({strHave}). Turn that off under Updates, Palworld versions."
            )
        objWay = self.settings.objServer.objWay
        if not ways.can_host(objWay):
            raise LaunchError("Palworld has no server for a Mac. Choose a container on Server setup, How it runs.")
        pthTarget = pthFolder or (self.objLayout.pthRoot if self.objLayout else None)
        if pthTarget is None:
            raise LaunchError("Choose a folder for the server first.")
        objTarget = ways.layout(pthTarget, objWay)
        blnFresh = not objTarget.installed
        objWorker = ways.make(objTarget, objWay, self.objPaths.pthRoot, self.objPaths.logs) if blnFresh else self.objProcess
        assert objWorker is not None
        if strProblem := objWorker.problem():
            raise LaunchError(strProblem)

        def work(objTask: Task) -> None:
            """The job itself: stop, back up, install, and start again if it was running."""
            strBefore = self.objLayout.installed_build() if self.objLayout else ""
            if blnTry and not blnFresh:
                # The real server goes on as usual until the new version has passed.
                self._enmTaskState = None
                self._try_first(objTask)
            with self._pause(objTask, "Server updating", intSeconds, blnStartAnyway=True):
                self._enmTaskState = State.INSTALLING
                if not blnFresh and self.objLayout is not None and saves.list_worlds(self.objLayout):
                    self._backup_or_warn(objTask, "update")
                if not self._bring_here(objTask, objTarget) and not blnFresh:
                    self._keep_version(objTask)
                # Windows asks for permission at the beginning, while somebody still sits here.
                blnFine = self._offer_runtime(objTask, objTarget)
                with self.lckSteamLock:
                    objWorker.install(self.steamcmd, objTask, lambda strLine: self.objBus.publish(LogLine(strLine)))
                if blnFine:
                    self._offer_runtime(objTask, objTarget)
                if self.objLayout is not None and strBefore != self.objLayout.installed_build():
                    self._renew_guard(objTask)
            if blnFresh:
                self.settings.objServer.strFolder = str(pthTarget)
                self.settings.objServer.strAddress = ""
                self._bind_server()
                assert self.objWorld is not None
                self.objWorld.write(self.objWorld.connection_changes())
                self.objStore.save()
                self.objBus.publish(SettingsChanged())
                self.announce_event(Kind.UPDATED, "Server installed", f"In {pthTarget}", Level.GOOD)
                return
            strAfter = self.objLayout.installed_build() if self.objLayout else ""
            blnChanged = bool(strAfter) and strBefore != strAfter
            strDetail = f"Build {strAfter}" if blnChanged else "It already had the newest version. Its files were checked."
            self.announce_event(
                Kind.UPDATED, "Server updated" if blnChanged else "Server is up to date", strDetail, Level.GOOD
            )

        strName = "Installing the server" if blnFresh else "Updating the server"
        return self._begin(strName, State.INSTALLING, work)

    def make_another(self, strName: str, pthTarget: Path) -> Task:
        """Makes one more server like this one, and opens its window. This one goes on as usual."""
        if not self.can_try or self.objLayout is None or not self.objLayout.installed:
            raise LaunchError("Another program looks after this server, so it cannot be copied.")
        from .. import another
        from ..linked import neighbours

        strName = strName.strip()
        another.check(strName, pthTarget)

        def work(objTask: Task) -> None:
            """The job itself."""
            strProfile = another.make(self, strName, pthTarget, objTask)
            self.announce_event(Kind.NOTE, f"{strName} is ready", f"In {pthTarget}", Level.GOOD)
            neighbours.open_window(strProfile)

        return self._begin("Making another server", None, work)

    def _update_before_start(self, objTask: Task) -> None:
        """Installs a newer Palworld right before the server starts, if the owner wants that. It starts either way."""
        objOptions, objLayout = self.settings.objServerUpdate, self.objLayout
        blnWanted = objOptions.blnAtStart and not objOptions.blnStay and self.objFeatures.is_on("server_updates")
        if not blnWanted or objLayout is None or self.objProcess is None or self.objProcess.running():
            return
        try:
            strBefore, strNewest = objLayout.installed_build(), self._newest(objTask)
            if strNewest in ("", strBefore):
                return
            if objOptions.blnTryFirst and self.can_try:
                objVerdict = self.verdict_on(strNewest)
                if objVerdict is None or not objVerdict.blnGood:
                    return  # The test takes too long for a start. It is done while the server runs.
            if saves.list_worlds(objLayout):
                self._backup_or_warn(objTask, "update")
            if not self._bring_here(objTask, objLayout):
                self._keep_version(objTask)
            with self.lckSteamLock:
                self.objProcess.install(self.steamcmd, objTask, lambda strLine: self.objBus.publish(LogLine(strLine)))
            if (strAfter := objLayout.installed_build()) != strBefore:
                self._renew_guard(objTask)
                self.announce_event(Kind.UPDATED, "Server updated", f"Build {strAfter}", Level.GOOD)
        except PROBLEMS as excError:
            self.announce_event(Kind.NOTE, "The server starts without its update", str(excError), Level.WARNING)

    def _keep_version(self, objTask: Task) -> None:
        """Keeps the installed version before a newer one takes its place. It is a help, so nothing waits for it."""
        objLayout, intKeep = self.objLayout, self.settings.objServerUpdate.intKeepVersions
        if objLayout is None or not intKeep or not self.can_keep_versions:
            return
        try:
            objTask.update("Looking for the newest version")
            with self.lckSteamLock:
                strNewest = self.steamcmd.latest_build(objTask)
            if strNewest in ("", objLayout.installed_build()):
                return
            objTask.update("Keeping the old version", 0.0)
            versions.keep(objLayout, objTask)
            versions.thin(objLayout, self.objVersions, intKeep)
        except (VersionError, SteamError) as excError:
            self.announce_event(Kind.NOTE, "The old version was not kept", str(excError), Level.WARNING)

    @property
    def can_keep_versions(self) -> bool:
        """Says if older versions can be kept and used. AMP and the panels look after their servers' files themselves."""
        return self.objLayout is not None and not self.distant and self.settings.objServer.objWay.strWay != "kept"

    @property
    def can_fetch_versions(self) -> bool:
        """Says if Steam can be asked for older versions here. Its program does not run on a Mac or an ARM processor."""
        return self.can_keep_versions and not MAC and not ways.arm()

    def world_for(self, objKept: versions.Kept) -> tuple[bool, Backup | None]:
        """Says if the world was played with a newer version than this one, and which backup is from before that."""
        assert self.objLayout is not None
        strWorldId, strName = saves.active_world(self.objLayout), objKept.objVersion.called
        if not strName or not versions.newer(self.objVersions.played_with(strWorldId), strName):
            return False, None
        tupTurn = self.objVersions.played_until(strWorldId, strName)
        if tupTurn is None:
            return True, None
        lstFit = [
            objBackup
            for objBackup in backup.list_backups(self.backup_folder)
            if tupTurn[0] <= objBackup.dblMadeAt < tupTurn[1]
        ]
        return True, max(lstFit, key=lambda objBackup: objBackup.dblMadeAt, default=None)

    def sign_in_to_steam(self, strAccount: str = "") -> Task:
        """Opens SteamCMD in a window of its own. The password is typed there, and this app never sees it."""
        strAccount = strAccount or self.settings.objServerUpdate.strSteamAccount

        def work(objTask: Task) -> None:
            """The job itself."""
            lstCommand = self.steamcmd.sign_in_command(strAccount)
            self.steamcmd.ensure(objTask)
            if not open_console(lstCommand, self.steamcmd.pthFolder):
                raise SteamError(f"No window could be opened. Use this in a terminal: {shlex.join(lstCommand)}")

        return self._begin("Opening Steam's sign-in", None, work)

    def _need_license_for(self, strName: str) -> None:
        """Stops here when the website's owner keeps this for activated apps."""
        if strRefusal := account.refusal(self, strName):
            raise LaunchError(strRefusal)

    def use_version(self, objKept: versions.Kept, objWorld: Backup | None = None) -> Task:
        """Goes back to an older version, and to the world of that time when a backup is given."""
        self._need_license_for("tool.versions")

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            strBefore = self.objVersions.know(versions.identify(objLayout)).title
            with self._pause(objTask, "Palworld version changing", blnStartAnyway=True):
                if saves.list_worlds(objLayout):
                    # Without a backup there is no way back for the world, so this one has to work.
                    # The older ones stay for now, because one of them may be wanted in a moment.
                    backup.create(objLayout, self.backup_folder, "version", objTask)
                objTask.update("Changing the version", blnCanCancel=False)
                versions.swap(objLayout, objKept)
                # The next look for updates would undo it at once.
                self.settings.objServerUpdate.blnStay = True
                self.objStore.save()
                self.objBus.publish(SettingsChanged())
                if objWorld is not None:
                    backup.restore(objLayout, objWorld.pthLocation, objTask)
            self.announce_event(
                Kind.UPDATED,
                "Palworld version changed",
                f"{strBefore} was replaced by {objKept.objVersion.title}.",
                Level.GOOD,
            )

        return self._begin("Changing the Palworld version", State.STOPPING, work)

    def undo_update(self) -> Task:
        """Goes back to the version from before the last update, and to the world of that time."""
        lstKept = versions.kept(self._need()[0], self.objVersions)
        if not lstKept:
            raise LaunchError("There is no older version to go back to.")
        return self.use_version(lstKept[0], self.world_for(lstKept[0])[1])

    def fetch_version(self, strManifest: str) -> Task:
        """Gets an older version from Steam, with the account that signed in. It is only put beside the others."""
        self._need_license_for("tool.versions")

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            check_space(objLayout, blnMore=True)
            intDepot = versionlist.depot(objLayout.blnWindows)
            with self.lckSteamLock:
                pthCame = SteamCmd(self.steamcmd.pthFolder).fetch_older(
                    self.settings.objServerUpdate.strSteamAccount,
                    intDepot,
                    strManifest,
                    objTask,
                    lambda strLine: self.objBus.publish(LogLine(strLine)),
                )
            objTask.update("Putting it beside the others", blnCanCancel=False)
            versions.take_in(objLayout, pthCame, strManifest)
            strTitle = versions.Version("", strManifest).title
            self.announce_event(Kind.NOTE, "An older Palworld is here", f"{strTitle} can be used now.", Level.GOOD)

        return self._begin("Getting an older Palworld", None, work)
