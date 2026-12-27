"""What the checks of the app look like: one answer on top, then each thing that was found with its own button."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core import rights, text
from ..core.language import shown
from ..core.layout import LINUX, WINDOWS
from ..core.rightsfix import can_ask, owner_command, typed
from .forms import Choice
from .widgets import EDGE, Ask, Group, Line, Panel, Tile, button, label

if TYPE_CHECKING:
    from .window import Window


class Verdict(QWidget):
    """The answer in one line, with the button that deals with it."""

    def __init__(self, fncFix: Callable[[], object], fncAgain: Callable[[], object], strGood: str, strFixed: str) -> None:
        """Takes what to say when all is well, and what is good to know before fixing."""
        super().__init__()
        self._strGood, self._strFixed = strGood, strFixed
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(*EDGE)
        layAcross.setSpacing(14)
        self.wgtTile = Tile("search", "gray", 36)
        layAcross.addWidget(self.wgtTile)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblTitle, self.lblHelp = label("Looking", "name"), label("", "soft")
        layWords.addWidget(self.lblTitle)
        layWords.addWidget(self.lblHelp)
        layAcross.addLayout(layWords, 1)
        layAcross.addWidget(button("Check again", fncAgain))
        self.btnFix = button("Fix all", fncFix, "primary")
        layAcross.addWidget(self.btnFix)

    def show_for(self, intWrong: int, intAdvice: int, intFixable: int | None = None) -> None:
        """Shows how much there is to fix."""
        # A single problem has its own button already.
        self.btnFix.setVisible((intWrong if intFixable is None else intFixable) > 1)
        if intWrong:
            self.wgtTile.show_as("circle-alert", "orange")
            self.lblTitle.setText(shown(f"{text.count(intWrong, 'thing')} to fix"))
            self.lblHelp.setText(shown(self._strFixed))
        else:
            self.wgtTile.show_as("circle-check", "green")
            self.lblTitle.setText(shown(self._strGood))
            self.lblHelp.setText(shown("There are suggestions below." if intAdvice else "There is nothing to fix."))


class FileCheck(Group):
    """Who may read, change and run the server's files. Nothing changes before the user has seen it."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the group. The first check starts when it is asked for."""
        super().__init__("Files and permissions")
        self.frmWindow, self.objBridge = frmWindow, frmWindow.objBridge
        self.objEngine = frmWindow.objEngine
        self._lstFindings: list[rights.Finding] = []
        self.wgtVerdict = Verdict(
            self._fix_all,
            self.look,
            self._good(),
            "You see each change before it is made, and can undo it.",
        )
        self.add(self.wgtVerdict)
        self.pnlFound = Panel(blnPlain=True)
        self.add(self.pnlFound, blnJoined=True)
        self.pnlFound.hide()
        self.cboGroup = Choice()
        self.cboGroup.setMinimumWidth(200)
        self.cboGroup.activated.connect(self._share)
        self.wgtShare = Line(
            "Shared with",
            "People in this group can then change the server's files too, each from their own account.",
            self.cboGroup,
        )
        self.add(self.wgtShare)
        self.btnUndo = button("Undo", self._undo)
        self.wgtUndo = Line("Last change", "", self.btnUndo)
        self.add(self.wgtUndo)
        self._show_choices()

    def _good(self) -> str:
        """What to say when nothing is wrong. It names only what was looked at."""
        if WINDOWS:
            return "The app can write where it needs to"
        if self.objEngine.objLayout is None:
            return "Other accounts cannot open this app's passwords and keys"
        return "The server can run and save, and other accounts cannot open its passwords"

    def look(self) -> None:
        """Checks the files beside the window."""
        self.objBridge.run(self.objEngine.objFiles.check, self._show)

    def _show(self, lstFindings: list[rights.Finding]) -> None:
        """Shows everything that was found."""
        self._lstFindings = lstFindings
        self.pnlFound.empty()
        for objItem in lstFindings:
            btnGo = None
            if objItem.fixable:
                btnGo = button("Show and fix", lambda objItem=objItem: self._fix([objItem]))
                btnGo.setAccessibleName(shown(f"Show and fix: {objItem.strTitle}"))
            wgtLine = Line(objItem.strTitle, objItem.strText, btnGo)
            # Folder names and commands are there to be copied.
            wgtLine.lblHelp.setTextInteractionFlags(wgtLine.lblHelp.textInteractionFlags().TextSelectableByMouse)
            self.pnlFound.add(wgtLine)
        self.pnlFound.setVisible(bool(lstFindings))
        intAdvice = sum(objItem.blnAdvice for objItem in lstFindings)
        intFixable = sum(objItem.fixable for objItem in lstFindings)
        self.wgtVerdict.show_for(len(lstFindings) - intAdvice, intAdvice, intFixable)
        self._show_choices()

    def _show_choices(self) -> None:
        """Shows the groups to share with, and what can be undone."""
        strGroup = self.objEngine.settings.objServer.strGroup
        # A group that you left stays in the list, so that sharing with it can be ended.
        lstGroups = sorted({*rights.groups(), strGroup} - {""})
        self.cboGroup.clear()
        self.cboGroup.addItem(shown("Nobody else"), "")
        for strName in lstGroups:
            self.cboGroup.addItem(shown(strName), strName)
        self.cboGroup.setCurrentIndex(self.cboGroup.findData(strGroup))
        self.wgtShare.setVisible(LINUX and bool(lstGroups) and self.objEngine.objLayout is not None)
        strLast = self.objEngine.objFiles.last()
        self.wgtUndo.setVisible(bool(strLast))
        self.wgtUndo.lblHelp.setText(shown(f"{strLast}. Undo puts back how it was."))
        self.wgtUndo.lblHelp.setVisible(True)

    def _fix_all(self) -> None:
        """Fixes everything the app can fix, after showing it."""
        self._fix([objItem for objItem in self._lstFindings if objItem.fixable])

    def _agreed(self, strTitle: str, lstFindings: Sequence[rights.Finding], strAction: str) -> bool:
        """Shows every change in words, and says if the user wants them."""
        objDialog = Ask(self.frmWindow, strTitle, "This is what changes:", strAction)
        objDialog.setMinimumWidth(620)
        pnlChanges = Panel()
        for strName, strWords in rights.describe(rights.together(lstFindings)):
            pnlChanges.add(Line(strName, strWords))
        for objItem in lstFindings:
            if objItem.tupForeign:
                strCommand = typed(owner_command(objItem.tupForeign, self.objEngine.objFiles.places()))
                strHow = "Linux asks for the administrator password, then runs" if can_ask() else "Type this in a terminal"
                pnlChanges.add(
                    Line(text.count(len(objItem.tupForeign), "file"), f"They become yours. {strHow}: {strCommand}")
                )
                if not can_ask() and len(lstFindings) == 1:
                    objDialog.btnGo.setText(shown("Copy the command"))
            for pthFile in objItem.tupHeld:
                pnlChanges.add(Line(pthFile.name, "macOS no longer holds it back."))
        objDialog.layFields.addWidget(pnlChanges)
        return objDialog.exec() == Ask.DialogCode.Accepted

    def _fix(self, lstFindings: list[rights.Finding]) -> None:
        """Shows what would change, and makes the changes when that is fine."""
        if not self._agreed(
            lstFindings[0].strTitle if len(lstFindings) == 1 else "Fix all of it?", lstFindings, "Make the changes"
        ):
            return
        lstForeign = [objItem for objItem in lstFindings if objItem.tupForeign]
        if lstForeign and not can_ask():
            # Only an administrator can do this one, and there is no window to ask in.
            strCommand = typed(owner_command(lstForeign[0].tupForeign, self.objEngine.objFiles.places()))
            QGuiApplication.clipboard().setText(strCommand)
            self.frmWindow.say("The command is copied. Run it in a terminal, then check again.")
            lstFindings = [objItem for objItem in lstFindings if not objItem.tupForeign]
            if not lstFindings:
                return
        self.objBridge.run(lambda: self.objEngine.objFiles.fix(lstFindings), strSaid="Fixed.", fncEnded=self.look)

    def _undo(self) -> None:
        """Puts the last change back."""

        def done(intFiles: int) -> None:
            """Says how many files are as they were."""
            strWords = (
                f"{text.count(intFiles, 'file')} put back." if intFiles else "Those files were changed again since then."
            )
            self.frmWindow.say(strWords, "good" if intFiles else "warn")

        self.objBridge.run(self.objEngine.objFiles.undo, done, fncEnded=self.look)

    def _share(self, _intRow: int) -> None:
        """Shares with another group, after showing what that changes."""
        strGroup = self.cboGroup.currentData()
        if strGroup == self.objEngine.settings.objServer.strGroup:
            return
        objFiles = self.objEngine.objFiles

        def ask(objChange: rights.Finding | None) -> None:
            """Asks when files have to change for it."""
            strTitle = f"Share the server with {strGroup}?" if strGroup else "Stop sharing the server?"
            if objChange is None or self._agreed(strTitle, [objChange], "Share it" if strGroup else "Stop sharing"):
                self.objBridge.run(lambda: objFiles.share(strGroup, objChange), strSaid="Saved.", fncEnded=self.look)
            else:
                self._show_choices()

        self.objBridge.run(lambda: objFiles.sharing(strGroup), ask, fncEnded=self._show_choices)
