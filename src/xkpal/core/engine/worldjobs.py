"""Backups, worlds and the settings of the game."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from .. import account, backup, doctor, saves, text
from ..addons import SAVE_TOOLS
from ..backup import Backup
from ..catalog import SECRET_KEYS
from ..events import Kind, Level
from ..process import LaunchError
from ..tasks import Task
from .states import Busy, State
from .steps import Steps

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class WorldJobs(Steps):
    """Backups, worlds and the settings of the game."""

    def back_up(self, strReason: str = "manual") -> Task:
        """Backs up the world."""
        return self._begin("Backing up the world", None, lambda objTask: self._backup(objTask, strReason), blnAlways=True)

    def restore(self, objItem: Backup) -> Task:
        """Puts a backup back, after backing up the world as it is now."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            with self._pause(objTask, "Restoring a backup"):
                if saves.list_worlds(objLayout):
                    backup.create(objLayout, self.backup_folder, "restore", objTask)
                backup.restore(objLayout, objItem.pthLocation, objTask)
                strWhen = text.when(objItem.dblMadeAt)
                self.announce_event(Kind.RESTORED, "World restored", f"From the backup made {strWhen}", Level.GOOD)

        return self._begin("Restoring the world", State.STOPPING, work)

    def switch_world(self, strWorldId: str) -> Task:
        """Lets the server load another world."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            with self._pause(objTask, "Switching worlds"):
                saves.set_active_world(objLayout, strWorldId)
                self.announce_event(Kind.NOTE, "World switched", f"The server now loads {strWorldId}")

        return self._begin("Switching worlds", State.STOPPING, work)

    def import_world(self, pthSource: Path) -> Task:
        """Copy a world in and load it. The one in use now is backed up first."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            with self._pause(objTask, "Switching worlds"):
                if saves.list_worlds(objLayout):
                    backup.create(objLayout, self.backup_folder, "import", objTask)
                strWorldId = saves.import_world(objLayout, pthSource, objTask)
                saves.set_active_world(objLayout, strWorldId)
                self.announce_event(Kind.NOTE, "World added", "The server now loads it.", Level.GOOD)

        return self._begin("Adding a world", State.STOPPING, work)

    def set_options_aside(self, pthWorld: Path) -> Task:
        """Moves WorldOption.sav away, because it overrules the settings file."""

        def work(objTask: Task) -> None:
            """The job itself."""
            with self._pause(objTask, "Changing settings"):
                saves.set_options_aside(pthWorld)
                strDetail = "World settings apply to it again."
                self.announce_event(Kind.NOTE, "The world's own settings were set aside", strDetail)

        return self._begin("Setting the world's own settings aside", State.STOPPING, work)

    def edit_world(self, intSeconds: int = 0) -> Task:
        """Open the save editor on a stopped, backed-up world. The server stays off until the editor closes."""
        pthProgram = self.objAddons.target(SAVE_TOOLS, None) / "PalworldSaveTools.exe"
        if not pthProgram.is_file():
            raise LaunchError("Install PalworldSaveTools first.")

        def work(objTask: Task) -> None:
            """The job itself: back up, open the save editor and wait until it closes."""
            objLayout, _, _ = self._need()
            self.objWebsite.look_before()
            if strRefusal := account.refusal(self, "page.worldtools"):
                raise LaunchError(strRefusal)
            self._bring_down(objTask, intSeconds, "Server closing for changes to the world")
            pthLevel = objLayout.worlds / saves.active_world(objLayout) / "Level.sav"
            backup.create(objLayout, self.backup_folder, "edit", objTask)
            intBefore = pthLevel.stat().st_mtime_ns
            objTask.update("PalworldSaveTools is open. Close it when you are done.", blnCanCancel=False)
            self.objProcess.run_beside(pthProgram)
            blnChanged = pthLevel.stat().st_mtime_ns != intBefore
            strDetail = (
                "The world was changed. A backup from before is in your list." if blnChanged else "Nothing was changed."
            )
            self.announce_event(Kind.NOTE, "Save editor closed", strDetail, Level.GOOD if blnChanged else Level.INFO)

        return self._begin("Editing the world", State.STOPPING, work)

    def change_world_settings(self, dicChanges: Mapping[str, str]) -> bool:
        """Returns True when the changes are in place, False when they wait for the next start."""
        _, objProcess, objWorld = self._need()
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        self._note_values("World setting", dicChanges, objWorld.raw(), SECRET_KEYS)
        if objProcess.running():
            objWorld.hold(dicChanges)
            self._objWake.set()
            return False
        objWorld.write(dicChanges)
        self._objWake.set()
        return True

    def change_tuning(self, dicChanges: Mapping[str, object]) -> bool:
        """The server's speed, in Engine.ini. The answer means the same as for the world settings."""
        objProcess = self._need()[1]
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        assert self.objTuning is not None
        blnRunning = objProcess.running()
        self._note_values("Speed", dicChanges, {})
        (self.objTuning.hold if blnRunning else self.objTuning.write)(dicChanges)
        self._objWake.set()
        return not blnRunning

    def check_settings(self) -> list[doctor.Finding]:
        """Looks for mistakes in the settings files."""
        objLayout, _, objWorld = self._need()
        assert self.objTuning is not None
        return doctor.check(objLayout, objWorld, self.objTuning, self.settings.objServer.objLaunch)

    def fix_settings(self, lstFindings: Sequence[doctor.Finding]) -> bool:
        """Put these right. Returns False when that waits for the next start."""
        _, objProcess, objWorld = self._need()
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        assert self.objTuning is not None
        blnStopped = not objProcess.running()
        doctor.fix(lstFindings, objWorld, self.objTuning, self.settings.objServer.objLaunch, blnNow=blnStopped)
        self.save_settings()
        pthAside = next((objItem.pthWorld for objItem in lstFindings if objItem.pthWorld is not None), None)
        if pthAside is not None:
            self.set_options_aside(pthAside)
        return blnStopped or pthAside is not None
