"""PalDefender: put it in, set it up, and see how it shares the work with this app."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from ...core import duties, guardlist
from ...core.addons import PALDEFENDER
from ...core.catalog import Setting
from ...core.guard import GuardError
from ...core.language import shown
from ..settings_page import SettingsPage
from ..widgets import Ask, Banner, Group, Line, Switch, button, label

if TYPE_CHECKING:
    from ..window import Window

FACTS = (
    ("What it does", "It runs inside the game server and stops cheats that no other program can see."),
    ("Where it runs", "On Windows and on 64-bit Linux. It is made by Zvendson and is free."),
    (
        "What it sends to its makers",
        "Every ten seconds: a number for your server, its country, its system and versions, how long it runs and how many people play. "
        "No names, no accounts and no addresses. PalDefender itself has no switch for this.",
    ),
)


class PalDefender(SettingsPage):
    """The page with everything about PalDefender."""

    MYSTERY = "New in this version of PalDefender."
    SAVED = ("Saved. PalDefender uses it now.", "Saved. It takes effect at the next restart.")

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__(frmWindow, "PalDefender", "Anti-cheat inside the game server.", guardlist.GROUPS)
        self.layTop.addWidget(button("Website", lambda: QDesktopServices.openUrl(QUrl(PALDEFENDER.strPage)), "link"))
        self.btnRemove = button("Remove", self._remove)
        self.layTop.addWidget(self.btnRemove)
        self.btnInstall = button("Install", self._install, "primary")
        self.layTop.addWidget(self.btnInstall)
        self.wgtBanner = Banner()
        self.add(self.wgtBanner)
        self.pnlAbout = Group("Before you install it")
        for strTitle, strText in FACTS:
            self.pnlAbout.add(Line(strTitle, strText))
        self.add(self.pnlAbout)
        self.pnlShared = Group("Working together", "What PalDefender does and what this app does, so nothing happens twice.")
        self.add(self.pnlShared)
        self.build_list()
        self._varDuties: object = None
        self._blnShown: bool | None = None
        self.refresh()

    def load(self) -> tuple[Sequence[Setting], dict[str, str]]:
        """PalDefender's settings, with the ones a newer version added."""
        objGuard = self.objEngine.objGuard
        return objGuard.settings(), objGuard.raw()

    def store(self, dicChanges: dict[str, str]) -> bool:
        """Saves the changes. PalDefender uses them at once when it can be reached."""
        return self.objEngine.change_guard_settings(dicChanges)

    # Keeping up to date

    def refresh(self) -> None:
        """Shows what fits: how to install it, or its settings."""
        objGuard, objLatest = self.objEngine.objGuard, self.frmWindow.objLatest
        blnHere = objGuard is not None and objGuard.installed
        blnIdle = objLatest.objTask is None
        strVersion = self._version()
        self.btnInstall.setText(shown("Update" if blnHere else "Install"))
        self.btnInstall.setEnabled(blnIdle and objGuard is not None)
        self.btnRemove.setVisible(bool(strVersion))
        self.btnRemove.setEnabled(blnIdle)
        if blnHere != self._blnShown:
            self._blnShown = blnHere
            self.pnlAbout.setVisible(not blnHere)
            for wgtPart in (self.pnlShared, self.txtSearch, self.tblGroups, self.layList.parentWidget()):
                wgtPart.setVisible(blnHere)
            if blnHere:
                self.read()
        if not blnHere:
            self.wgtBanner.hide()
            return
        try:
            if objGuard.raw() != self.dicSaved:
                self.read()
        except GuardError:
            self.read()
        self._show_state(strVersion, objLatest.running)
        self._show_duties()

    def _version(self) -> str:
        """The version this app put in, or nothing when it was put in by hand."""
        return self.objEngine.objAddons.version(PALDEFENDER, self.objEngine.objLayout) or ""

    def _show_state(self, strVersion: str, blnRunning: bool) -> None:
        """Shows the one thing that matters most right now, if there is one."""
        objGuard = self.objEngine.objGuard
        self.set_text(
            f"Version {strVersion}, put in by this app." if strVersion else "Put in by hand. This app can update it."
        )
        if objGuard.damaged():
            self.wgtBanner.show_for(
                "PalDefender cannot read its settings file, so it ignores it. This app can still read it and write it again.",
                ("Repair it", lambda: self._store({})),
            )
        elif self.objEngine.guard_refused():
            self.wgtBanner.show_for(
                "PalDefender could not start, so it closed the server. This often happens just after a Palworld update, "
                "until PalDefender is updated too.",
                (
                    "Get the newest version",
                    lambda: self.objBridge.attempt(lambda: self.objEngine.install_addon(PALDEFENDER)),
                ),
                ("Start without it", lambda: self.objBridge.attempt(self.objEngine.start_without_guard)),
            )
        elif objGuard.dicWaiting and blnRunning:
            self.wgtBanner.show_for(
                f"Waiting for the next restart: {self.names(list(objGuard.dicWaiting))}.",
                ("Restart now", lambda: self.objBridge.attempt(self.objEngine.restart_server)),
                ("Drop these changes", self._drop),
            )
        elif not objGuard.line_open():
            self.wgtBanner.show_for(
                "Let this app talk to PalDefender. Changes then work at once, and it can give items and answer one player only. "
                "Only programs on this computer can use this, and it starts at the next restart.",
                ("Turn it on", self._connect),
            )
        else:
            self.wgtBanner.hide()

    def _show_duties(self) -> None:
        """Shows who does what, and draws it again only when something changed."""
        try:
            lstDuties = duties.find(self.objEngine.objGuard, self.objEngine.settings)
        except GuardError:
            lstDuties = []
        blnLine, blnOwn = self.objEngine.objGuard.line_open(), bool(self._version())
        if (lstDuties, blnLine, blnOwn) == self._varDuties:
            return
        self._varDuties = (lstDuties, blnLine, blnOwn)
        self.pnlShared.empty()
        for objDuty in lstDuties:
            btnChange = None
            if objDuty.strAction:
                dicChanges = dict(objDuty.dicChanges)
                btnChange = button(objDuty.strAction, lambda _=False, dicChanges=dicChanges: self._store(dicChanges))
            wgtLine = Line(f"{objDuty.strTitle}: {objDuty.strWho.lower()}", objDuty.strText, btnChange)
            if objDuty.blnWarning:
                wgtLine.layout().insertWidget(1, label("Needs attention", "warn", blnWrap=False))
            self.pnlShared.add(wgtLine)
        if blnOwn:
            objUpdates = self.objEngine.settings.objServerUpdate
            chkUpdate = Switch("Update it with Palworld", objUpdates.blnGuardToo)
            chkUpdate.toggled.connect(self._set_update)
            strText = "A new Palworld usually needs a new PalDefender before it can start."
            self.pnlShared.add(Line("Update it with Palworld", strText, chkUpdate))
        if blnLine:
            strText = "Changes work at once, and it can give items and answer one player only."
            self.pnlShared.add(Line("This app can talk to PalDefender", strText, button("Turn it off", self._disconnect)))

    # Doing things

    def _store(self, dicChanges: dict[str, str]) -> None:
        """Saves a change that was offered with a button."""

        def saved(blnNow: bool) -> None:
            """Says that it is done."""
            self.frmWindow.say(self.SAVED[0] if blnNow else self.SAVED[1], "good")
            self.refresh()

        self.objBridge.run(lambda: self.objEngine.change_guard_settings(dicChanges), saved)

    def _connect(self) -> None:
        """Opens the private line."""
        if self.objBridge.attempt(self.objEngine.objGuard.open_line):
            self.frmWindow.say("On. It starts at the next restart of the server.", "good")
            self.refresh()

    def _disconnect(self) -> None:
        """Takes the app's key to the private line away."""
        if self.objBridge.attempt(self.objEngine.objGuard.close_line):
            self.refresh()

    def _set_update(self, blnOn: bool) -> None:
        """Chooses if PalDefender is updated together with the server."""
        self.objEngine.settings.objServerUpdate.blnGuardToo = blnOn
        self.objBridge.save_soon()

    def _drop(self) -> None:
        """Forgets the changes that were waiting."""
        self.objEngine.objGuard.discard_waiting()
        self.refresh()

    def _install(self) -> None:
        """Installs or updates PalDefender, after asking."""
        strNote = "The server restarts to load it. " if self.frmWindow.objLatest.running else ""
        if Ask.sure(
            self.frmWindow,
            "Get PalDefender?",
            f"{strNote}It is downloaded from its maker's own GitHub page and checked before it is unpacked. "
            "Your settings for it stay.",
            "Get it",
        ):
            self.objBridge.attempt(lambda: self.objEngine.install_addon(PALDEFENDER))

    def _remove(self) -> None:
        """Takes PalDefender out again, after asking."""
        if Ask.sure(
            self.frmWindow, "Remove PalDefender?", "Its settings and logs stay for next time.", "Remove", blnDanger=True
        ):
            self.objBridge.attempt(lambda: self.objEngine.remove_addon(PALDEFENDER))


create = PalDefender
