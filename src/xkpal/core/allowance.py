"""What a server may use at most when somebody rents it: memory, processor cores, disk space and backups.

The server keeps to this by itself, also while the manager that decided it is away. Nothing that somebody asked for is ever
deleted to make room. Only backups the app made by itself go, the oldest first.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from . import backup, text
from .events import Kind, Level
from .files import folder_size
from .process import LaunchError
from .settings import PlanLimits, to_dict

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

GB = 1024**3
# Minutes above the limit before a restart, and minutes the players are warned.
OVER_MINUTES, WARN_MINUTES = 10, 5
MEASURES_EVERY = 600.0


class MemoryWatch:
    """Restarts a server that uses too much memory for too long."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a high reading."""
        self._objEngine = objEngine
        self._dblOverSince: float | None = None

    def look(self, dblNow: float, dblMostGb: float, intMinutes: int, intWarnMinutes: int) -> None:
        """Watches the memory and restarts after a warning."""
        from .engine.states import Busy  # The engine needs this file, so it is not there yet when this one is read.

        objEngine, objSnapshot = self._objEngine, self._objEngine.objSnapshot
        if objSnapshot.dblStartedAt is None or objSnapshot.intMemory < dblMostGb * GB:
            self._dblOverSince = None
            return
        if self._dblOverSince is None:
            self._dblOverSince = dblNow
        if dblNow - self._dblOverSince < intMinutes * 60 or objEngine.busy:
            return
        intOnline = objSnapshot.objMetrics.intPlayers if objSnapshot.objMetrics else 0
        try:
            objEngine.restart_server(intWarnMinutes * 60 if intOnline else 0, strReason="Memory limit reached")
        except Busy:
            return
        self._dblOverSince = None
        objEngine.announce_event(
            Kind.MEMORY_HIGH,
            "Memory limit reached",
            f"The server is using {text.size(objSnapshot.intMemory)}, so it is being restarted.",
            Level.WARNING,
        )


class Allowance:
    """Keeps one server inside what its plan allows."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing was measured yet."""
        self._objEngine = objEngine
        self._objMemory = MemoryWatch(objEngine)
        # One measures at a time. Two at once would each make room, and delete a backup too many.
        self._lckMeasure = threading.Lock()
        self._dblMeasuredAt = 0.0
        self._blnTold = False
        # What the world and the backups take on the disk, in bytes.
        self.intUsed = 0

    @property
    def _objPlan(self) -> PlanLimits:
        """What is allowed now."""
        return self._objEngine.settings.objServer.objPlan

    def row(self) -> dict[str, int]:
        """What is allowed, and how much of the disk is used. 0 means no limit."""
        return to_dict(self._objPlan) | {"used": self.intUsed}

    def change(self, objNew: PlanLimits) -> None:
        """Another plan. It counts at once."""
        self._objEngine.settings.objServer.objPlan = objNew
        self._objEngine.objStore.save()
        self._dblMeasuredAt, self._blnTold = 0.0, False
        self._objEngine.wake()

    def cores(self, intChosen: int) -> int:
        """How many cores the server gets: what was chosen for it, but never more than the plan has."""
        intMost = self._objPlan.intCores
        return min(intChosen or intMost, intMost) if intMost else intChosen

    def tick(self, dblNow: float) -> None:
        """One look."""
        if self._objPlan.intMemory:
            self._objMemory.look(dblNow, self._objPlan.intMemory, OVER_MINUTES, WARN_MINUTES)
        if self._objPlan.intDisk and dblNow - self._dblMeasuredAt > MEASURES_EVERY:
            self._dblMeasuredAt = dblNow
            self._objEngine.background(self.measure, "space")

    def measure(self) -> None:
        """Adds up the world and the backups, and makes room when they are too large."""
        with self._lckMeasure:
            self._measured()

    def _measured(self) -> None:
        """The same, for whoever has the turn."""
        objLayout, pthBackups = self._objEngine.objLayout, self._objEngine.backup_folder
        intMost = self._objPlan.intDisk * GB
        if objLayout is None or not intMost:
            return
        intUsed = folder_size(objLayout.saved)
        if pthBackups.is_dir() and not pthBackups.is_relative_to(objLayout.saved):
            intUsed += folder_size(pthBackups)
        if intUsed > intMost:
            intUsed -= backup.make_room(pthBackups, intUsed - intMost)
        self.intUsed = intUsed
        if intUsed <= intMost:
            self._blnTold = False
        elif not self._blnTold:
            self._blnTold = True
            self._objEngine.announce_event(
                Kind.NOTE,
                "The disk space is used up",
                f"The world and its backups take {text.size(intUsed)}. The plan allows {text.size(intMost)}.",
                Level.WARNING,
            )

    def check_backup(self) -> None:
        """Stops here when there is no room for one more backup that is kept until somebody deletes it."""
        intMost = self._objPlan.intBackups
        if intMost and backup.count_wanted(self._objEngine.backup_folder) >= intMost:
            raise LaunchError(f"The plan has room for {text.count(intMost, 'backup')}. Delete one first.")
        if self._objPlan.intDisk and self.intUsed > self._objPlan.intDisk * GB:
            raise LaunchError("The disk space of the plan is used up. Delete a backup first.")

    def tidy(self) -> None:
        """After a backup: the oldest ones the app made by itself go when there are too many."""
        if intMost := self._objPlan.intBackups:
            pthFolder = self._objEngine.backup_folder
            backup.thin(pthFolder, max(1, intMost - backup.count_wanted(pthFolder)), 0)
        self._dblMeasuredAt = 0.0
