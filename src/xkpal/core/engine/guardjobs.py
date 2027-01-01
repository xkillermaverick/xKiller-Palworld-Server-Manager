"""Works together with PalDefender: its settings, the guest list, and what only it can do."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from .. import addons, duties
from ..addons import PALDEFENDER
from ..download import DownloadError
from ..events import Kind, Level
from ..guard import Guard, GuardClient, GuardError
from ..rcon import RconError
from ..tasks import Task
from .states import Busy
from .steps import Steps

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class GuardJobs(Steps):
    """Works together with PalDefender: its settings, the guest list, and what only it can do."""

    def _keep_guard_settings(self, objGuard: Guard) -> None:
        """Puts settings back that PalDefender reset while it started, and lets it read them again."""
        try:
            lstLost = objGuard.put_back()
        except (GuardError, OSError) as excError:
            logApp.warning("PalDefender's settings could not be compared: %s", excError)
            return
        if not lstLost:
            return

        def reload() -> None:
            """Waits until PalDefender listens. If it never does, the settings count from the next start."""
            for _ in range(15):
                if (fncReload := self._way_to_reload()) is not None:
                    fncReload()
                    break
                if self._objClosing.wait(2):
                    return
            strWhat = ", ".join(lstLost[:6]) + (" and more" if len(lstLost) > 6 else "")
            self.announce_event(Kind.NOTE, "PalDefender reset some settings, and they were restored", strWhat, Level.INFO)

        self.background(reload, "paldefender-settings")

    def _renew_guard(self, objTask: Task) -> None:
        """A new Palworld usually needs a new PalDefender. Without one the server may refuse to start."""
        if self.objGuard is None or not self.settings.objServerUpdate.blnGuardToo:
            return
        strHave = self.objAddons.version(PALDEFENDER, self.objLayout)
        if not strHave or self.objLayout is None:
            return
        try:
            if addons.latest(PALDEFENDER, self.objLayout.blnWindows).strVersion == strHave:
                return
            strVersion = self.objAddons.install(PALDEFENDER, self.objLayout, objTask)
            self._blnTrial = True
            self.announce_event(Kind.UPDATED, f"PalDefender {strVersion} is in place", "It was checked with the server.")
        except (DownloadError, OSError, ValueError) as excError:
            self.announce_event(Kind.TASK_FAILED, "PalDefender could not be updated", str(excError), Level.WARNING)

    def change_guard_settings(self, dicChanges: Mapping[str, str]) -> bool:
        """PalDefender's settings. Returns False when they wait for the next start.

        PalDefender can read its settings again while the server runs. Only when it does not
        answer are the changes kept aside, because it may write its own file as the server stops.
        """
        objProcess = self._need()[1]
        assert self.objGuard is not None
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        fncReload: Callable[[], object] | None = None
        self._note_values("PalDefender", dicChanges, self.objGuard.raw())
        if objProcess.running():
            fncReload = self._way_to_reload()
            if fncReload is None:
                self.objGuard.hold(dicChanges)
                self._objWake.set()
                return False
        self.objGuard.write(dicChanges)
        self.share_guests()
        if fncReload is not None:
            fncReload()
        self._objWake.set()
        return True

    def guard_on_duty(self) -> Guard | None:
        """PalDefender, when the running server really loaded it.

        Being installed is not enough. After a Palworld update it may fail to load, and then the app
        has to do its own jobs again.
        """
        if self.objGuard is not None and self.objGuard.awake(self.objSnapshot.dblStartedAt):
            return self.objGuard
        return None

    def invite(self, strUserId: str, strName: str = "") -> None:
        """Puts a player on the list of invited players, and on PalDefender's list when it uses one."""
        self.settings.objGuests.dicAllowed[strUserId] = strName
        self.objStore.save()
        self.share_guests()

    def uninvite(self, strUserId: str) -> None:
        """Takes a player off both lists."""
        self.settings.objGuests.dicAllowed.pop(strUserId, None)
        self.objStore.save()
        self.share_guests(strUserId)

    def share_guests(self, *strRemoved: str) -> None:
        """Makes both lists of invited players the same. Does nothing while PalDefender lets everyone in."""
        if not duties.guard_checks_guests(self.objGuard):
            return
        assert self.objGuard is not None
        dicAllowed = self.settings.objGuests.dicAllowed
        lstNew = [strUserId for strUserId in self.objGuard.guests() if strUserId not in {*dicAllowed, *strRemoved}]
        if lstNew:
            dicAllowed.update(dict.fromkeys(lstNew, ""))
            self.objStore.save()
        if self.objGuard.set_guests(dicAllowed, strRemoved) and self.objSnapshot.running:
            fncReload = self._way_to_reload()
            if fncReload is not None:
                fncReload()

    def _way_to_reload(self) -> Callable[[], object] | None:
        """How PalDefender can be told to read its settings now: its own line, else the console."""
        assert self.objGuard is not None
        with contextlib.suppress(GuardError):
            objClient = self.objGuard.client()
            objClient.version()
            return objClient.reload
        with contextlib.suppress(RconError):
            if "paldefender" in self.run_command("version").lower():
                return lambda: self.run_command("reloadcfg")
        return None

    @property
    def can_bring(self) -> bool:
        """Says if a player can be put beside another one: PalDefender does it, and only hears of it over RCON."""
        if self.guard_on_duty() is None or self.objWorld is None:
            return False
        return self.objWorld.raw(blnIncludeWaiting=False).get("RCONEnabled", "").strip().lower() == "true"

    def bring(self, strUserId: str, strToId: str) -> None:
        """Puts a player beside another one."""
        if not self.can_bring:
            raise GuardError("This needs PalDefender in the server, and RCON in the world settings.")
        self.run_command(" ".join(("tp", strUserId, strToId)))

    def private_line(self) -> GuardClient | None:
        """The way to write to one player alone. Only PalDefender has one."""
        objGuard = self.guard_on_duty()
        return objGuard.client() if objGuard is not None and objGuard.line_open() else None
