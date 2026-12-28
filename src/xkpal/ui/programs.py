"""Asks before a program is installed, and lets people choose which web server they want."""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import urlsplit

from PySide6.QtWidgets import QDialog, QWidget

from ..core.hosting import front, letsencrypt
from ..core.hosting.kit import Kit
from ..core.hosting.makers import Program
from ..core.language import shown
from ..core.layout import WINDOWS
from .widgets import Ask, Option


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


def ask_server(wgtParent: QWidget, objKit: Kit, strNow: str) -> str | None:
    """Asks which web server to use. Gives its ID, or nothing when the user backed out."""
    frmAsk = Ask(wgtParent, "Which web server?", "All three do the same here.", "Install")
    dicOptions: dict[str, Option] = {}
    dicHave = {objProgram.strId: objKit.version(objProgram) for objProgram in front.SERVERS}
    lstPicked = [strNow if strNow in dicHave else front.SERVERS[0].strId]

    def pick(strId: str) -> None:
        """Marks one, and says on the button what happens next."""
        lstPicked[0] = strId
        for strOne, wgtOne in dicOptions.items():
            wgtOne.chkMark.setChecked(strOne == strId)
        frmAsk.btnGo.setText(shown("Use it" if dicHave[strId] else "Install"))

    for objProgram in front.SERVERS:
        blnFits = objProgram not in front.HELPED or letsencrypt.possible()
        strText = objProgram.strHelp if blnFits else "Not for Macs with an Intel processor."
        if dicHave[objProgram.strId]:
            strText = f"{strText} Installed."
        wgtOption = Option(objProgram.strName, strText, lambda strId=objProgram.strId: pick(strId))
        wgtOption.setEnabled(blnFits)
        dicOptions[objProgram.strId] = wgtOption
        frmAsk.layFields.addWidget(wgtOption)
    pick(lstPicked[0])
    return lstPicked[0] if frmAsk.exec() == QDialog.DialogCode.Accepted else None
