"""Shown in place of everything else when the website's owner blocked this install.

A running server goes on, and nothing is deleted. Whoever looks after it can stop it, back it up, enter a product key, or
say that this is a mistake.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...core.language import shown
from ..license import License, report
from ..links import show_place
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
        self.wgtLicense = License(frmWindow)
        self.add(self.wgtLicense)

        pnlWrong = Card("Is this a mistake?", "Several people can share one IP address, and the app can be wrong.")
        self.lblSent = label("Your report is waiting for an answer.", "soft")
        pnlWrong.add(self.lblSent)
        self.btnReport = button("Report a false alarm", self._report)
        self.btnAgain = button("Check again", self._again)
        pnlWrong.add_row(self.btnReport, self.btnAgain, 1)
        self.add(pnlWrong)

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
        blnCan = self.objEngine.objUsage.can_report
        self.btnReport.setVisible(blnCan)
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

    def _folder(self) -> None:
        """Opens the folder of the server, with its worlds in it."""
        if self.objEngine.objLayout is not None and not show_place(self.objEngine.objLayout.pthRoot):
            self.frmWindow.say("The folder could not be opened.", "warn")


def create(frmWindow: Window) -> Page:
    """Makes the page."""
    return Blocked(frmWindow)
