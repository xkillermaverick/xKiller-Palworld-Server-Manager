"""Asks before a program is installed, and lets people choose which web server they want."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, NamedTuple
from urllib.parse import urlsplit

from PySide6.QtWidgets import QDialog, QWidget
from shiboken6 import isValid

from ..core.download import DownloadError
from ..core.hosting import front, letsencrypt
from ..core.hosting.kit import Kit
from ..core.hosting.makers import Program, Release, offered
from ..core.language import shown
from ..core.layout import WINDOWS
from .forms import Choice
from .widgets import Ask, Line, Option, set_role

if TYPE_CHECKING:
    from .bridge import Bridge
    from .window import Window


def _source(objProgram: Program) -> str:
    """Where a program comes from, in a few words."""
    if objProgram.objPackage is not None and not WINDOWS:
        return "your system's own store"
    return urlsplit(objProgram.strPage).netloc.removeprefix("www.")


def needs(tupPrograms: Sequence[Program]) -> str:
    """Says what has to be installed and where it comes from. Empty when there is nothing to install."""
    if not tupPrograms:
        return ""
    strNames = " and ".join(objProgram.strName for objProgram in tupPrograms)
    strFrom = " and ".join(sorted({shown(_source(objProgram)) for objProgram in tupPrograms}))
    return f"This needs {strNames}. It comes from {strFrom}, and the app keeps it up to date."


def ask_install(wgtParent: QWidget, tupPrograms: Sequence[Program]) -> bool:
    """Asks if these may be installed. Says yes at once when there is nothing to install."""
    if not tupPrograms:
        return True
    strNames = " and ".join(objProgram.strName for objProgram in tupPrograms)
    return Ask.sure(wgtParent, f"Install {strNames}?", needs(tupPrograms), "Install")


class Pick(NamedTuple):
    """The web server somebody chose, and the versions to stay on. Without one, it always takes the newest."""

    strId: str
    strLine: str


class _Versions(Line):
    """The versions the maker still offers. They are looked up when the list is shown."""

    def __init__(self, objBridge: Bridge, objKit: Kit) -> None:
        """Starts without a program."""
        self.cboVersion = Choice()
        self.cboVersion.setMinimumWidth(170)
        super().__init__("Version", " ", self.cboVersion)
        self._objBridge, self._objKit = objBridge, objKit
        self._strId = ""
        self._dicFound: dict[str, list[Release]] = {}
        self.cboVersion.currentIndexChanged.connect(lambda _intIndex: self._explain())

    @property
    def strLine(self) -> str:
        """The versions to stay on."""
        return str(self.cboVersion.currentData() or "")

    @property
    def objRelease(self) -> Release | None:
        """The version that is picked, once the list is here."""
        lstFound = self._dicFound.get(self._strId, [])
        return next((objOne for objOne in lstFound if objOne.strLine == self.strLine), None)

    def show_for(self, objProgram: Program) -> None:
        """Shows the versions of another program."""
        self._strId, strId = objProgram.strId, objProgram.strId
        self._fill(objProgram)
        if strId in self._dicFound:
            return

        def done(lstFound: list[Release]) -> None:
            """Shows them, unless another program was picked or the question was answered in the meantime."""
            if isValid(self):
                self._dicFound[strId] = lstFound
                if self._strId == strId:
                    self._fill(objProgram)

        def load() -> list[Release]:
            """Asks the maker. Without an answer there is only the newest, and installing says what is wrong."""
            try:
                return offered(objProgram)
            except DownloadError:
                return []

        self._objBridge.run(load, done)

    def _fill(self, objProgram: Program) -> None:
        """Puts the versions in the list, with the one that counts now picked."""
        lstFound, strNow = self._dicFound.get(objProgram.strId, []), self._objKit.line(objProgram)
        self.cboVersion.blockSignals(True)
        self.cboVersion.clear()
        strNewest = lstFound[0].strVersion if lstFound else ""
        self.cboVersion.addItem(f"{shown('Newest')} ({strNewest})" if strNewest else shown("Newest"), "")
        for objOne in lstFound[1:]:
            self.cboVersion.addItem(objOne.strVersion, objOne.strLine)
        if strNow and self.cboVersion.findData(strNow) < 0:
            self.cboVersion.addItem(strNow, strNow)
        self.cboVersion.setCurrentIndex(max(0, self.cboVersion.findData(strNow)))
        self.cboVersion.setEnabled(self.cboVersion.count() > 1)
        self.cboVersion.blockSignals(False)
        self._explain()

    def _explain(self) -> None:
        """Says what the choice means."""
        objRelease = self.objRelease
        if objRelease is not None and objRelease.blnEnded:
            strText = "Too old. Nobody closes its security holes any more."
        elif self.strLine:
            strText = f"Stays on {self.strLine} and takes its fixes."
        else:
            strText = "The app keeps it up to date."
        self.lblHelp.setText(shown(strText))
        set_role(self.lblHelp, "warn" if objRelease is not None and objRelease.blnEnded else "soft")


def ask_server(frmWindow: Window, objKit: Kit, strNow: str) -> Pick | None:
    """Asks which web server to use, and which version of it. Gives nothing when the user backed out."""
    frmAsk = Ask(frmWindow, "Which web server?", "All three do the same here.", "Install")
    dicOptions: dict[str, Option] = {}
    dicPrograms = {objProgram.strId: objProgram for objProgram in front.SERVERS}
    dicHave = {strId: objKit.version(objProgram) for strId, objProgram in dicPrograms.items()}
    lstPicked = [strNow if strNow in dicHave else front.SERVERS[0].strId]
    pnlVersion = _Versions(frmWindow.objBridge, objKit)

    def name_button() -> None:
        """Says on the button what happens next."""
        blnThere = dicHave[lstPicked[0]] and pnlVersion.strLine == objKit.line(dicPrograms[lstPicked[0]])
        frmAsk.btnGo.setText(shown("Use it" if blnThere else "Install"))

    def pick(strId: str) -> None:
        """Marks one, and shows its versions."""
        lstPicked[0] = strId
        for strOne, wgtOne in dicOptions.items():
            wgtOne.chkMark.setChecked(strOne == strId)
        pnlVersion.show_for(dicPrograms[strId])
        name_button()

    for objProgram in front.SERVERS:
        blnFits = objProgram not in front.HELPED or letsencrypt.possible()
        strText = objProgram.strHelp if blnFits else "Not for Macs with an Intel processor."
        if dicHave[objProgram.strId]:
            strText = f"{strText} Installed."
        wgtOption = Option(objProgram.strName, strText, lambda strId=objProgram.strId: pick(strId))
        wgtOption.setEnabled(blnFits)
        dicOptions[objProgram.strId] = wgtOption
        frmAsk.layFields.addWidget(wgtOption)
    frmAsk.layFields.addWidget(pnlVersion)
    pnlVersion.cboVersion.currentIndexChanged.connect(lambda _intIndex: name_button())
    pick(lstPicked[0])
    blnYes = frmAsk.exec() == QDialog.DialogCode.Accepted
    objRelease = pnlVersion.objRelease
    if blnYes and objRelease is not None and objRelease.blnEnded:
        blnYes = Ask.sure(
            frmWindow,
            "Use an old version?",
            f"Nobody closes the security holes in {dicPrograms[lstPicked[0]].strName} {objRelease.strVersion} any more, "
            "and everybody on the internet can reach it.",
            "Use it anyway",
            blnDanger=True,
        )
    return Pick(lstPicked[0], pnlVersion.strLine) if blnYes else None
