"""Shown in place of everything else when the website's owner blocked this install, or this computer blocks the website.

A running server goes on, and nothing is deleted. Whoever looks after it can stop it, back it up, enter a product key, or
ask to be unblocked. A copy with changed code can be put right by getting the original. When only the way to the website
is blocked, the page says where, and it ends as soon as the website answers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...core.language import shown
from ..license import License, report
from ..links import show_place
from ..renewing import changed, repair
from ..widgets import Card, Page, button, label

if TYPE_CHECKING:
    from ..window import Window


class Blocked(Page):
    """The only page of a blocked install."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        self.objEngine = frmWindow.objEngine
        super().__init__(self.objEngine.objUsage.block)
        self.frmWindow = frmWindow
        self.pnlChanged = Card(
            "Get the original", "The app downloads it, starts again, and the block ends. Your settings and saves stay."
        )
        self.lblChanged = label("", "soft")
        self.pnlChanged.add(self.lblChanged)
        self.btnRepair = button("Repair the app", lambda: repair(frmWindow), "primary")
        self.pnlChanged.add_row(self.btnRepair, 1)
        self.add(self.pnlChanged)

        self.pnlAway = Card("Let the app reach it")
        self.lblHelps = label("")
        self.pnlAway.add(self.lblHelps)
        self.pnlAway.add(label("It works again with the first answer.", "soft"))
        self.pnlAway.add_row(button("Check again", self._again, "primary"), 1)
        self.add(self.pnlAway)
        self.pnlOffline = Card("Or go on without it", "In offline mode, everything works except the commercial features.")
        self.pnlOffline.add_row(button("Turn on offline mode", self._offline), 1)
        self.add(self.pnlOffline)

        self.wgtLicense = License(frmWindow)
        self.add(self.wgtLicense)

        self.pnlWrong = Card("Is this a mistake?", "Say so, and it is looked at by a person.")
        self.lblSent = label("", "soft")
        self.pnlWrong.add(self.lblSent)
        self.btnReport = button("Ask to be unblocked", self._report)
        self.btnAgain = button("Check again", self._again)
        self.pnlWrong.add_row(self.btnReport, self.btnAgain, 1)
        self.add(self.pnlWrong)

        pnlServer = Card("Your server", "Nothing was deleted, and a running server goes on.")
        self.btnStop = button("Stop server", lambda: frmWindow.objBridge.attempt(self.objEngine.stop_server))
        self.btnBackUp = button("Back up now", lambda: frmWindow.objBridge.attempt(self.objEngine.back_up))
        self.btnFolder = button("Open server folder", self._folder)
        pnlServer.add_row(
            button("Open backups", lambda: show_place(self.objEngine.backup_folder)),
            self.btnFolder,
            self.btnBackUp,
            self.btnStop,
            1,
        )
        self.add(pnlServer)
        self.finish()

    def refresh(self) -> None:
        """Shows what can be done now."""
        self.wgtLicense.refresh()
        blnAway = self.objEngine.objUsage.locked
        for pnlOne in (self.pnlAway, self.pnlOffline):
            pnlOne.setVisible(blnAway)
        self.pnlWrong.setVisible(not blnAway)
        self.lblHelps.setText(shown(self.objEngine.objUsage.helps))
        self.pnlChanged.setVisible(self.objEngine.objUsage.options.blnForChanges and not blnAway)
        self.lblChanged.setText(shown(changed(self.objEngine.objWebsite.objOwn)))
        self.lblChanged.setVisible(bool(self.lblChanged.text()))
        self.btnRepair.setEnabled(not self.frmWindow.blnUpdating)
        blnCan = self.objEngine.objUsage.can_report
        self.btnReport.setVisible(blnCan)
        blnRefused = self.objEngine.objUsage.options.blnRefused
        strSent = (
            "A person looked at your request. It stays blocked." if blnRefused else "Your request is waiting for an answer."
        )
        self.lblSent.setText(shown(strSent))
        self.lblSent.setVisible(not blnCan)
        blnOffline = self.objEngine.settings.objRemote.blnOffline
        self.btnAgain.setText(shown("Turn off offline mode and check" if blnOffline else "Check again"))
        self.btnStop.setVisible(self.objEngine.objSnapshot.running)
        self.btnBackUp.setVisible(self.objEngine.objWorld is not None)
        self.btnFolder.setVisible(self.objEngine.objLayout is not None)

    def _report(self) -> None:
        """Asks the website's owner to look at it."""
        if report(self.frmWindow):
            self.refresh()

    def _again(self) -> None:
        """Asks the website now. Offline mode keeps it from answering, so the button says that it turns that off."""
        objOptions = self.objEngine.settings.objRemote
        if objOptions.blnOffline:
            objOptions.blnOffline = False
            self.objEngine.save_settings()

        def done(blnReached: bool) -> None:
            """Says what came out, unless the page is gone because all is well."""
            self.refresh()
            if not blnReached:
                self.frmWindow.say(self.objEngine.objWebsite.strProblem, "warn")
            elif self.objEngine.objUsage.blocked:
                self.frmWindow.say("Nothing has changed yet.")

        self.frmWindow.objBridge.run(self.objEngine.objWebsite.ask_now, done)

    def _offline(self) -> None:
        """Goes on without the website. What needs a license stays closed, and the rest is back at once."""
        self.objEngine.settings.objRemote.blnOffline = True
        self.objEngine.objWebsite.apply()
        self.objEngine.save_settings()

    def _folder(self) -> None:
        """Opens the folder of the server, with its worlds in it."""
        if self.objEngine.objLayout is not None and not show_place(self.objEngine.objLayout.pthRoot):
            self.frmWindow.say("The folder could not be opened.", "warn")


def create(frmWindow: Window) -> Page:
    """Makes the page."""
    return Blocked(frmWindow)
