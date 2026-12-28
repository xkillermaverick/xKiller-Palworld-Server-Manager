"""Shown in place of everything else until the user agreement was accepted, once for each version of it.

Whoever does not accept it can uninstall the app or close it, and is asked again at the next start. A server that runs
goes on meanwhile. Only the window waits.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt

from ...core import agreement, language, uninstall
from ...core.language import shown
from ..links import show_place
from ..reading import NAMES, Paper, Reading
from ..widgets import Ask, Card, Page, button, label, row

if TYPE_CHECKING:
    from ..window import Window

POINTS = (
    "Free for everyone who plays for fun. A business needs a license.",
    "The app comes as it is, without a warranty. Keep your own backups.",
    "What is free can change, and a feature can be disabled. The app tells you when and why.",
    "xkillerclan.com can block a copy that breaks the rules. Your server and your files stay yours.",
)


class Agreement(Page):
    """The first page of all."""

    WIDTH = 860

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page: the most important points, the full text, and the two answers."""
        super().__init__(NAMES[agreement.TERMS])
        self.frmWindow = frmWindow
        self._layOuter.insertStretch(0, 1)
        pnlPoints = Card()
        for strPoint in POINTS:
            pnlPoints.add(label(strPoint))
        self.add(pnlPoints)

        wgtText = Reading(agreement.TERMS)
        wgtText.setMinimumHeight(220)
        self.layBody.addWidget(wgtText, 1)
        strCounts = "By choosing Agree, you accept this agreement."
        if language.current() != language.ENGLISH:
            strCounts += " The English text counts."
        self.btnAgree = button("Agree", self._agree, "primary")
        self.btnRefuse = button("Don't agree", self._refuse)
        btnPrivacy = button("Privacy", lambda: Paper(frmWindow, agreement.PRIVACY).exec(), "link")
        self.layBody.addWidget(label(strCounts, "soft"))
        self.layBody.addLayout(row(btnPrivacy, 1, self.btnRefuse, self.btnAgree))

    def _agree(self) -> None:
        """Somebody accepted it, so the app opens."""
        agreement.accept(self.frmWindow.objEngine.objPaths)
        self.frmWindow.agreed()

    def _refuse(self) -> None:
        """Without a yes the app cannot be used, so it offers to go."""
        objWay = uninstall.way()
        objAsk = Refused(self.frmWindow, objWay)
        if objAsk.exec() == Ask.DialogCode.Accepted:
            if objWay.by_itself:
                self.frmWindow.leave_for_good(objWay)
                return
            if objWay.pthFolder is not None:
                show_place(objWay.pthFolder)
            self.frmWindow.quit()
        elif objAsk.blnClose:
            self.frmWindow.quit()


class Refused(Ask):
    """What somebody can do who does not accept the agreement."""

    def __init__(self, frmWindow: Window, objWay: uninstall.Way) -> None:
        """Offers to uninstall the app, to close it, or to go back."""
        strText = "Without it, the app cannot be used."
        if objWay.by_itself:
            strText += " Uninstalling keeps your server, worlds, settings and backups."
        elif objWay.strType:
            strText += " To uninstall it, close it and type this in a terminal:"
        else:
            strText += " To remove it, delete its folder. Your settings and backups can be in there too."
        strGo = "Uninstall" if objWay.by_itself else "Close the app" if objWay.strType else "Show the folder"
        super().__init__(frmWindow, "The app needs your agreement", strText, strGo, blnDanger=objWay.by_itself)
        self.blnClose = False
        self.btnBack.setText(shown("Back"))
        if objWay.strType:
            lblType = label(objWay.strType)
            lblType.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.layFields.addWidget(lblType)
        else:
            self.layButtons.insertWidget(2, button("Close the app", self._close))

    def _close(self) -> None:
        """Only closes the app. It asks again at the next start."""
        self.blnClose = True
        self.reject()


def create(frmWindow: Window) -> Page:
    """Makes the page."""
    return Agreement(frmWindow)
