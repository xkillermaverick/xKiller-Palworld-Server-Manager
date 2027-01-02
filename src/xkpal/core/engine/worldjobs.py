"""Backups, worlds and the settings of the game."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from .. import account, away, backup, doctor, gamecopies, mending, presets, saves, seasons, text
from ..addons import SAVE_TOOLS
from ..backup import Backup, BackupError
from ..catalog import SECRET_KEYS
from ..events import Kind, Level
from ..process import LaunchError
from ..rcon import RconError
from ..schedule import NO_START
from ..tasks import Task
from ..websites import copies
from .states import Busy, State
from .steps import Steps

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)
MOST_BACK = 10  # So many backups come back from the internet at once.


class WorldJobs(Steps):
    """Backups, worlds and the settings of the game."""

    def back_up(self, strReason: str = "manual") -> Task:
        """Backs up the world."""
        if strReason == "manual":
            self.objAllowance.check_backup()
        return self._begin("Backing up the world", None, lambda objTask: self._backup(objTask, strReason), blnAlways=True)

    @property
    def can_clear(self) -> bool:
        """Says if the server can hear of it now. It only hears over RCON."""
        return (
            self.objWorld is not None
            and not self.distant
            and self.objSnapshot.running
            and self.objWorld.raw(blnIncludeWaiting=False).get("RCONEnabled", "").strip().lower() == "true"
        )

    def clear_buildings(self, strUserId: str, strName: str = "") -> Task:
        """Removes everything somebody built, also when they are not there. A backup is made first."""
        if not re.fullmatch(r"\w{3,80}", strUserId):
            raise RconError("That is no player ID.")
        if not self.can_clear:
            raise RconError("The server has to run, with RCON in the world settings.")

        def work(objTask: Task) -> None:
            """The job itself."""
            self._backup(objTask, "before")
            objTask.update("Removing the buildings", blnCanCancel=False)
            strSaid = self.run_command(f"DestroyPlayerBuilding {strUserId}").strip()
            if "unknown" in strSaid.casefold():
                raise RconError("This version of the server does not know that. It came with version 1.1.")
            self.announce_event(
                Kind.PLAYER_MODERATED, f"The buildings of {strName or strUserId} were removed", strSaid[:200]
            )

        return self._begin("Removing the buildings", None, work, blnAlways=True)

    def restore(self, objItem: Backup) -> Task:
        """Puts a backup back, after backing up the world as it is now."""

        def work(objTask: Task) -> None:
            """The job itself. A damaged backup is noticed while the players are still in the world."""
            objLayout = self._need()[0]
            objTask.update("Checking the backup")
            # Palworld deletes its own copies after a while. The one that is used is kept, as a backup of this app.
            objSource = self._keep_copy(objItem, objTask) if objItem.strReason == backup.FROM_GAME else objItem
            backup.check(objSource.pthLocation)
            with self._pause(objTask, "Restoring a backup"):
                if saves.list_worlds(objLayout):
                    backup.create(objLayout, self.backup_folder, "restore", objTask)
                backup.restore(objLayout, objSource.pthLocation, objTask)
                strWhen = text.when(objItem.dblMadeAt)
                self.announce_event(Kind.RESTORED, "World restored", f"From the backup made {strWhen}", Level.GOOD)

        return self._begin("Restoring the world", State.STOPPING, work)

    def start_over(self, intSeconds: int = 0) -> Task:
        """Puts the starting world back. How the world ended is backed up first."""
        objStart = backup.starting_world(self.backup_folder)
        if objStart is None:
            raise LaunchError(NO_START)

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            objTask.update("Checking the backup")
            backup.check(objStart.pthLocation)
            with self._pause(objTask, "The world starts over", intSeconds):
                if saves.list_worlds(objLayout):
                    backup.create(objLayout, self.backup_folder, "restore", objTask)
                backup.restore(objLayout, objStart.pthLocation, objTask)
                self.announce_event(Kind.RESTORED, "The world started over", "With the starting world.", Level.GOOD)

        return self._begin("Putting the starting world back", State.STOPPING, work)

    def _keep_copy(self, objCopy: Backup, objTask: Task) -> Backup:
        """Turns one of Palworld's own copies into a backup of this app. It is opened first."""
        if not objCopy.pthLocation.is_dir():
            # It was kept before, or it is gone. The check says which.
            return objCopy
        gamecopies.check(objCopy)
        pthWorld = gamecopies.world_of(objCopy)
        return backup.create(
            self._need()[0], self.backup_folder, backup.FROM_GAME, objTask, pthWorld, pthCopy=objCopy.pthLocation
        )

    def keep_copy(self, objCopy: Backup) -> Task:
        """Keeps one of Palworld's own copies as a backup of this app, before Palworld deletes it."""
        self.objAllowance.check_backup()

        def work(objTask: Task) -> None:
            """The job itself."""
            objMade = self._keep_copy(objCopy, objTask)
            strDetail = f"From {text.when(objCopy.dblMadeAt)}, {text.size(objMade.intSize)}"
            self.announce_event(Kind.BACKUP_DONE, "Palworld's copy is kept", strDetail, Level.GOOD)

        return self._begin("Keeping a copy", None, work, blnAlways=True)

    def mend(self, objDamaged: Backup) -> Task:
        """Saves what can still be read of a damaged backup, as a new one."""

        def work(objTask: Task) -> None:
            """The job itself."""
            strActive = saves.active_world(self.objLayout) if self.objLayout else ""
            objNew, lstLost, blnCut = mending.mend(objDamaged.pthLocation, strActive, objTask)
            strWhat = f"The rest of the backup from {text.when(objNew.dblMadeAt)} is saved"
            enmLevel = Level.WARNING if lstLost or blnCut else Level.GOOD
            self.announce_event(Kind.BACKUP_DONE, strWhat, mending.lost_words(lstLost, blnCut), enmLevel)

        return self._begin("Saving the rest of a backup", None, work, blnAlways=True)

    def bring_backups(self) -> Task:
        """Brings the newest backups back from the place on the internet."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objPlace = away.place_of(self)
            if objPlace is None:
                raise BackupError("Write the address first.")
            intMany = away.bring_back(objPlace, self.backup_folder, MOST_BACK, objTask)
            strMany = text.count(intMany, "backup") if intMany else "Nothing new was there"
            self.announce_event(Kind.BACKUP_DONE, "Backups brought back", strMany, Level.GOOD)

        return self._begin("Bringing backups back", None, work, blnAlways=True)

    def move_backups(self, pthTo: Path) -> Task:
        """Uses another folder for backups and takes the ones that are there along. Each is checked before the old one goes."""
        pthFrom = self.backup_folder

        def work(objTask: Task) -> None:
            """The job itself. The new folder counts from the start, so nothing is made in the old one meanwhile."""
            pthTo.mkdir(parents=True, exist_ok=True)
            self.settings.objBackup.strFolder = str(pthTo)
            self.save_settings()
            lstAll = backup.list_backups(pthFrom) if pthFrom.resolve() != pthTo.resolve() else []
            for intIndex, objOne in enumerate(lstAll):
                objTask.check()
                objTask.update(f"Moving backup {intIndex + 1} of {len(lstAll)}", intIndex * 100 / len(lstAll))
                backup.copy_elsewhere(objOne, pthTo)
                backup.remove(objOne.pthLocation)
            if pthFrom.resolve() != pthTo.resolve():
                copies.move(pthFrom / "websites", pthTo / "websites")
            self.announce_event(Kind.NOTE, "Backups moved", f"{text.count(len(lstAll), 'backup')} → {pthTo}", Level.GOOD)

        return self._begin("Moving the backups", None, work, blnAlways=True)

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

    def next_season(self, strNext: str = "", intSeconds: int = 0) -> Task:
        """Ends the season: its table is written down, its world is kept, and the server begins with a new one."""

        def work(objTask: Task) -> None:
            """The job itself. The table is read after the server has closed, so the last minute counts too."""
            from ..worlds.savefile import SaveError

            objLayout = self._need()[0]
            strWorldId = saves.active_world(objLayout)
            pthWorld = objLayout.worlds / strWorldId
            if not strWorldId or not (pthWorld / "Level.sav").is_file():
                raise LaunchError("There is no world yet, so there is no season to end.")
            with self._pause(objTask, "The season is over", intSeconds):
                backup.create(objLayout, self.backup_folder, "season", objTask)
                objTask.update("Writing down the table", blnCanCancel=False)
                strTrouble = ""
                try:
                    tupTable = seasons.table(pthWorld)
                except (SaveError, OSError) as excWhy:
                    tupTable, strTrouble = ([], []), f"Its table could not be read. {excWhy}"
                saves.set_active_world(objLayout, saves.new_id())
                objOver = self.objSeasons.turn(strWorldId, *tupTable, strNext)
                if (objLog := self.objFeatures.get("player_log")) is not None:
                    objLog.forget_levels()
                if (objRewards := self.objFeatures.get("rewards")) is not None:
                    objRewards.new_world()
                strBest = (
                    f"{tupTable[0][0]['name']} came first, with level {tupTable[0][0]['level']}." if tupTable[0] else ""
                )
                self.announce_event(
                    Kind.NOTE,
                    f"{objOver.strName} is over, {self.objSeasons.objNow.strName} begins",
                    strTrouble or strBest,
                    Level.WARNING if strTrouble else Level.GOOD,
                )

        return self._begin("Ending the season", State.STOPPING, work)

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
        blnRunning = objProcess.running()
        (objWorld.hold if blnRunning else objWorld.write)(dicChanges)
        self._objWake.set()
        if self.objAmp is not None:
            self.background(self.tell_amp, "amp-settings")
        return not blnRunning

    def settings_in_amp(self) -> presets.Found:
        """The world settings as AMP has them, which are the ones that count at the next start."""
        if self.objAmp is None:
            raise LaunchError("AMP does not run this server.")
        return presets.sort_out(self.objAmp.theirs())

    def give_amp_everything(self) -> None:
        """Makes the settings in AMP the same as here."""
        if self.objAmp is None:
            raise LaunchError("AMP does not run this server.")
        self.objAmp.note(self._need()[2].raw())
        lstMissing = self.objAmp.send()
        strDetail = f"Without a place there: {', '.join(lstMissing)}" if lstMissing else ""
        self.announce_event(Kind.NOTE, "AMP has every world setting now", strDetail, Level.GOOD)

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
