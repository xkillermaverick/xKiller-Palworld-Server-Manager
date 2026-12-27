"""Every download and upload in one list: what is moving, what waits, and what came before."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from ...core import text
from ...core.language import Name, shown
from ...core.layout import WINDOWS
from ...core.transfers import Order, Record, Stage, Transfer, free_name
from ..forms import Choice, Form
from ..widgets import EDGE, Ask, Empty, Group, Line, Page, Tile, button, label

if TYPE_CHECKING:
    from ..window import Window


def words_for(objItem: Transfer) -> str:
    """The state of a transfer in one sentence."""
    objRecord = objItem.objRecord
    strMuch = text.size(objRecord.intDone)
    if objRecord.intTotal:
        strMuch = f"{strMuch} of {text.size(objRecord.intTotal)}"
    enmStage = objRecord.strStage
    if enmStage == Stage.WAITING:
        return "Waits for its turn."
    if enmStage == Stage.PAUSED:
        return f"Paused at {strMuch}."
    if enmStage == Stage.CHECKING:
        return "All of it is here. Checking the file."
    if enmStage == Stage.FAILED:
        return objRecord.strProblem
    lstParts = [strMuch]
    if objItem.dblSpeed:
        lstParts.append(f"{text.size(objItem.dblSpeed)} a second")
    if objItem.seconds_left is not None and objItem.seconds_left > 1:
        lstParts.append(f"{text.duration(objItem.seconds_left)} left")
    return ", ".join(lstParts)


class Moving(QWidget):
    """One transfer that is not finished yet."""

    def __init__(self, frmWindow: Window, objItem: Transfer) -> None:
        """Builds the row. refresh keeps it up to date."""
        super().__init__()
        self.objItem, self._objList = objItem, frmWindow.objEngine.objTransfers
        objRecord = objItem.objRecord
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(*EDGE)
        layAcross.setSpacing(14)
        self._wgtTile = Tile("send" if objRecord.blnUp else "download", "blue")
        layAcross.addWidget(self._wgtTile)
        layWords = QVBoxLayout()
        layWords.setSpacing(5)
        layWords.addWidget(label(Name(objRecord.strName), "name"))
        self._barDone = QProgressBar()
        self._barDone.setTextVisible(False)
        self._barDone.setRange(0, 1000)
        self._barDone.setAccessibleName(objRecord.strName)
        layWords.addWidget(self._barDone)
        self._lblState = label("", "soft")
        layWords.addWidget(self._lblState)
        layAcross.addLayout(layWords, 1)
        self._btnMain = button("Pause", self._main)
        self._btnCancel = button("Cancel", self._cancel)
        for btnItem in (self._btnMain, self._btnCancel):
            btnItem.setAccessibleDescription(objRecord.strName)
            btnItem.setMinimumWidth(96)  # The same for every word, so that the bars above each other line up.
            layAcross.addWidget(btnItem)
        self.refresh()

    def refresh(self) -> None:
        """Shows how far it is."""
        objRecord = self.objItem.objRecord
        enmStage = objRecord.strStage
        self._barDone.setValue(round(objRecord.intDone * 1000 / objRecord.intTotal) if objRecord.intTotal else 0)
        self._barDone.setVisible(enmStage != Stage.FAILED)
        strWords = words_for(self.objItem)
        strFrom = f"{'To' if objRecord.blnUp else 'From'} {objRecord.strPlace}" if objRecord.strPlace else ""
        self._lblState.setText(
            shown(f"{strWords} {strFrom}".strip() if strWords.endswith(".") else f"{strWords}. {strFrom}".strip())
        )
        blnFailed = enmStage == Stage.FAILED
        self._btnMain.setText(shown({Stage.PAUSED: "Carry on", Stage.FAILED: "Try again"}.get(Stage(enmStage), "Pause")))
        self._btnMain.setVisible(enmStage != Stage.CHECKING)
        self._btnCancel.setText(shown("Remove" if blnFailed else "Cancel"))
        self._btnCancel.setVisible(self.objItem.objTask.blnCanCancel)
        self._wgtTile.show_as("circle-alert" if blnFailed else "send" if objRecord.blnUp else "download", self._shade())

    def _shade(self) -> str:
        """The color that goes with the state."""
        return {Stage.FAILED: "red", Stage.PAUSED: "gray", Stage.WAITING: "gray"}.get(
            Stage(self.objItem.objRecord.strStage), "blue"
        )

    def _main(self) -> None:
        """Pauses, carries on or tries again."""
        enmStage = self.objItem.objRecord.strStage
        if enmStage == Stage.FAILED:
            self._objList.again(self.objItem)
        elif enmStage == Stage.PAUSED:
            self.objItem.carry_on()
        else:
            self.objItem.pause()

    def _cancel(self) -> None:
        """Ends it, or takes a failed one off the list."""
        if self.objItem.over:
            self._objList.drop(self.objItem)
        else:
            self.objItem.cancel()


class Transfers(Page):
    """The page with all downloads and uploads."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Downloads")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._dicRows: dict[str, Moving] = {}
        self._lstShown: list[str] = []
        self.pnlNow = Group("Now", wgtSide=button("Add a download", self._add))
        self.wgtNone = Empty("download", "Nothing is moving. Downloads and uploads of the app show here by themselves.")
        self.pnlNow.add(self.wgtNone)
        self.add(self.pnlNow)
        self.pnlPast = Group("Finished", wgtSide=button("Clear the list", self.objEngine.objTransfers.forget))
        self.add(self.pnlPast)
        self._choices()
        self.objBridge.sigTransfers.connect(self._news)
        self._news()
        self.finish()

    def _choices(self) -> None:
        """How fast, how many, and where to."""
        objChoice, objList = self.objEngine.settings.objTransfers, self.objEngine.objTransfers
        pnlForm = Form(self.objBridge, "How they are moved")
        numAtOnce = pnlForm.number(
            "At the same time", "The others wait for their turn.", objChoice, "intAtOnce", "downloads"
        )
        numAtOnce.valueChanged.connect(lambda _intValue: objList.pump())
        pnlForm.number(
            "Speed limit",
            "For everything together, so that players do not notice. Steam and Python packages have their own way.",
            objChoice,
            "intKbPerSecond",
            "KB a second",
            strZero="No limit",
        )

        def pick(strFolder: str) -> None:
            """Uses another folder from the next download on."""
            objChoice.strFolder = strFolder
            self.objBridge.save_soon()

        pnlForm.folder("Folder", "For files you add yourself.", str(objList.folder), pick)
        self.add(pnlForm)

    def _news(self) -> None:
        """Something moved: brings the rows up to date, and makes new ones only when the list changed."""
        objList = self.objEngine.objTransfers
        lstItems = list(objList.lstItems)
        setIds = {objItem.objRecord.strId for objItem in lstItems}
        for strId in [strId for strId in self._dicRows if strId not in setIds]:
            wgtOld = self._dicRows.pop(strId)
            wgtOld.hide()
            wgtOld.deleteLater()
        for objItem in lstItems:
            wgtRow = self._dicRows.get(objItem.objRecord.strId)
            if wgtRow is None:
                wgtRow = self._dicRows[objItem.objRecord.strId] = Moving(self.frmWindow, objItem)
                self.pnlNow.add(wgtRow)
            else:
                wgtRow.refresh()
        self.wgtNone.setVisible(not lstItems)
        lstPast = [objRecord.strId for objRecord in objList.lstPast]
        if lstPast != self._lstShown:
            self._lstShown = lstPast
            self._show_past(objList.lstPast)

    def _show_past(self, lstPast: list[Record]) -> None:
        """Shows what is finished, newest first."""
        self.pnlPast.setVisible(bool(lstPast))
        self.pnlPast.empty()
        for objRecord in reversed(lstPast):
            strWay = "to" if objRecord.blnUp else "from"
            if objRecord.strStage == Stage.DONE:
                strWords = f"{text.size(objRecord.intDone)} {strWay} {objRecord.strPlace}."
            elif objRecord.strStage == Stage.CANCELLED:
                strWords = "Cancelled."
            else:
                strWords = objRecord.strProblem
            strBy = f" Asked for by {objRecord.strBy}." if objRecord.strBy else ""
            btnShow = None
            if objRecord.strFile and Path(objRecord.strFile).exists():
                pthFolder = Path(objRecord.strFile).parent
                btnShow = button("Show in folder", lambda pthFolder=pthFolder: self._open_folder(pthFolder))
                btnShow.setAccessibleDescription(objRecord.strName)
            self.pnlPast.add(Line(Name(objRecord.strName), f"{strWords} {text.when(objRecord.dblEnded)}.{strBy}", btnShow))

    @staticmethod
    def _open_folder(pthFolder: Path) -> None:
        """Opens a folder in the system's own file window."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pthFolder)))

    def _add(self) -> None:
        """Asks for an address and what to do with the file."""
        objDialog = Ask(self.frmWindow, "Add a download", "", "Download")
        txtAddress, txtDigest, cboThen = QLineEdit(), QLineEdit(), Choice()
        txtAddress.setPlaceholderText(shown("https://"))
        txtDigest.setPlaceholderText(shown("Not needed"))
        cboThen.addItem(shown("Keep it in the downloads folder"), "")
        if WINDOWS and self.objEngine.objLayout is not None:
            cboThen.addItem(shown("Put it in the server as a mod"), "mod")
        for strTitle, strText, wgtField in (
            ("Address", "", txtAddress),
            ("SHA-256 checksum", "Many download pages show one. The file is only kept when it matches.", txtDigest),
            ("When it is here", "", cboThen),
        ):
            objDialog.layFields.addWidget(Line(strTitle, strText, wgtField, blnStacked=True))
        txtAddress.setFocus()
        if not objDialog.exec():
            return
        strAddress = txtAddress.text().strip()
        strName = unquote(urlsplit(strAddress).path.rsplit("/", 1)[-1]) or "download"
        objList = self.objEngine.objTransfers
        self.objBridge.attempt(
            lambda: objList.add(
                Order(
                    strName,
                    strAddress,
                    str(free_name(objList.folder, strName)),
                    txtDigest.text().strip(),
                    strThen=cboThen.currentData(),
                )
            )
        )


create = Transfers
