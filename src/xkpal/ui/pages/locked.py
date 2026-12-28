"""Shown in place of a page that the website's owner keeps for activated apps.

What the page looked after stays as it is, and its files can still be reached.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...core import account, free
from ..license import License
from ..links import show_place
from ..widgets import Card, Page, button

if TYPE_CHECKING:
    from ..window import Window


class Locked(Page):
    """What is missing, and the two ways to get it."""

    def __init__(self, frmWindow: Window, strPage: str) -> None:
        """Builds the page that stands in for another one."""
        super().__init__(free.PAGES[strPage], account.NOT_FREE)
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.wgtLicense = License(frmWindow, "License", "It opens everything.")
        self.add(self.wgtLicense)
        pnlAccount = Card("Account", "Ask the owner of xkillerclan.com to activate it.")
        pnlAccount.add_row(button("Sign in", lambda: frmWindow.open("remote")), 1)
        self.add(pnlAccount)
        pnlFiles = Card("Your files", "Nothing was changed or deleted.")
        self.btnFolder = button("Open server folder", self._folder)
        pnlFiles.add_row(button("Open backups", lambda: show_place(self.objEngine.backup_folder)), self.btnFolder, 1)
        self.add(pnlFiles)
        self.finish()

    def refresh(self) -> None:
        """Shows the license, and the folder when there is one."""
        self.wgtLicense.refresh()
        self.btnFolder.setVisible(self.objEngine.objLayout is not None)

    def _folder(self) -> None:
        """Opens the folder of the server, with its settings and worlds in it."""
        if self.objEngine.objLayout is not None:
            show_place(self.objEngine.objLayout.pthRoot)
