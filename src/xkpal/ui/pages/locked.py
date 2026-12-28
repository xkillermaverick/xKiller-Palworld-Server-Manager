"""Shown in place of a page that the website's owner disabled, or that needs a commercial license.

What the page looked after stays as it is, and its files can still be reached.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...core import free
from ..closed import Closed
from ..license import License
from ..links import show_place
from ..widgets import Card, Page, button

if TYPE_CHECKING:
    from ..window import Window


class Locked(Page):
    """Why it does not open, and the two ways to a license."""

    def __init__(self, frmWindow: Window, strPage: str) -> None:
        """Builds the page that stands in for another one."""
        super().__init__(free.PAGES[strPage])
        self._strSwitch = f"page.{strPage}"
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.wgtClosed = Closed(frmWindow.objBridge, self._strSwitch)
        self.add(self.wgtClosed)
        self.wgtLicense = License(frmWindow, "License", "It opens everything.")
        self.add(self.wgtLicense)
        self.pnlAccount = Card("Account", "Ask the owner of xkillerclan.com to activate it.")
        self.pnlAccount.add_row(button("Sign in", lambda: frmWindow.open("remote")), 1)
        self.add(self.pnlAccount)
        pnlFiles = Card("Your files", "Nothing was changed or deleted.")
        self.btnFolder = button("Open server folder", self._folder)
        pnlFiles.add_row(button("Open backups", lambda: show_place(self.objEngine.backup_folder)), self.btnFolder, 1)
        self.add(pnlFiles)
        self.finish()

    def refresh(self) -> None:
        """Says why, and shows the license only when it would help."""
        self.wgtClosed.refresh()
        blnDisabled = self._strSwitch in free.disabled(self.objEngine)
        self.wgtLicense.setHidden(blnDisabled)
        self.pnlAccount.setHidden(blnDisabled)
        self.wgtLicense.refresh()
        self.btnFolder.setVisible(self.objEngine.objLayout is not None)

    def _folder(self) -> None:
        """Opens the folder of the server, with its settings and worlds in it."""
        if self.objEngine.objLayout is not None:
            show_place(self.objEngine.objLayout.pthRoot)
