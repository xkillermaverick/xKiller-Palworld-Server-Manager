"""A server of a game that the app does not know: its host says what it is called, how it starts and how it ends."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QLineEdit, QWidget

from ..core.games import catalog
from ..core.language import Name, shown
from ..core.layout import WINDOWS
from .widgets import Ask, Group, Line, button

# What is asked, with an example, and how long it can be.
_ASKED = (
    ("name", "Name", "", "", 60),
    ("steam", "Number at Steam", "Of its server. Steam brings it then. Leave it empty if you have the files.", "896660", 10),
    ("program", "Program", "As it is called in the folder of the server.", "server.exe" if WINDOWS else "server.sh", 200),
    ("line", "Words for its start", "{port} is filled in.", "-port {port}", 1000),
    ("port", "Port", "The one players use.", "27015", 5),
    ("stop", "Command that stops it", "Without one it is asked to close.", "quit", 100),
    ("say", "Command that says something", "{0} is what is said.", "say {0}", 100),
)


class OwnGame(Ask):
    """Asks for all of that."""

    def __init__(self, wgtParent: QWidget, dicNow: dict[str, str]) -> None:
        """Begins with what is known."""
        super().__init__(wgtParent, "Another game", "", "Save" if dicNow else "Add")
        self.setMinimumWidth(620)
        self.strFolder, self._blnNew = "", not dicNow
        pnlAll = Group("")
        self.dicFields: dict[str, QLineEdit] = {}
        for strKey, strTitle, strHelp, strExample, intLong in _ASKED:
            txtOne = self.dicFields[strKey] = QLineEdit(dicNow.get(strKey, ""))
            txtOne.setPlaceholderText(strExample)
            txtOne.setMaxLength(intLong)
            txtOne.setMinimumWidth(270)
            txtOne.setAccessibleName(shown(strTitle))
            pnlAll.add(Line(strTitle, Name(shown(strHelp)) if "{" in strHelp else strHelp, txtOne))
        self.wgtFolder = Line("Folder", "Only if you have the files already.", button("Choose", self._choose))
        self.wgtFolder.setVisible(self._blnNew)
        pnlAll.add(self.wgtFolder)
        self.layFields.addWidget(pnlAll)
        self.dicFields["name"].setFocus()

    @property
    def facts(self) -> dict[str, str]:
        """What was typed."""
        dicAll = {strKey: " ".join(txtOne.text().split()) for strKey, txtOne in self.dicFields.items()}
        return {strKey: strIs for strKey, strIs in dicAll.items() if strIs}

    def _choose(self) -> None:
        """Takes the folder with its files."""
        if strFolder := QFileDialog.getExistingDirectory(self, shown("Folder"), self.strFolder):
            self.strFolder = str(Path(strFolder))
            self.wgtFolder.lblHelp.setText(self.strFolder)

    def accept(self) -> None:
        """Only with everything that is needed."""
        strWhy = catalog.wrong(self.facts)
        if not strWhy and self._blnNew and not self.strFolder and "steam" not in self.facts:
            strWhy = "Type its number at Steam, or choose its folder."
        if strWhy:
            self.lblProblem.setText(shown(strWhy))
            self.lblProblem.show()
            return
        super().accept()


def ask(wgtParent: QWidget, dicNow: dict[str, str]) -> dict[str, str]:
    """Asks, and gives what was typed, with the folder when there is one. Nothing when somebody changed their mind."""
    frmAsk = OwnGame(wgtParent, dicNow)
    if not frmAsk.exec():
        return {}
    return frmAsk.facts | ({"folder": frmAsk.strFolder} if frmAsk.strFolder else {})
