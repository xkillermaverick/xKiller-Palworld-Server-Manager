"""The crashes of the server: what happened, why, and what helps. Each step has a button to where it is done."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QPlainTextEdit, QWidget

from ..core import text
from ..core.detective import Case
from ..core.language import shown
from .forms import FeatureForm
from .widgets import Ask, Group, Line, Pane, Picked, Table, button

if TYPE_CHECKING:
    from .window import Window


class Crashes(Pane):
    """The list of crashes, with everything about the chosen one under it."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the list. What belongs to a crash is only built when that one is shown."""
        super().__init__()
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.pnlForm = FeatureForm(frmWindow.objBridge, "crash_detective", lambda _blnOn: self._switched())
        self.tblCases = Table(
            [
                ("What happened", lambda objCase: objCase.strTitle, lambda objCase: objCase.strTitle.casefold()),
                (
                    "Ran for",
                    lambda objCase: text.duration(objCase.dblRan, blnShort=True) if objCase.dblRan else "Not known",
                    lambda objCase: objCase.dblRan,
                ),
                ("When", lambda objCase: text.when(objCase.dblAt), lambda objCase: objCase.dblAt),
            ],
            "No crash was seen. When one happens, its reason appears here.",
            strIcon="search",
            intHeight=290,
            strName="Crashes",
        )
        self.pnlForm.pnlInside.add(self.tblCases)
        self.pnlForm.pnlInside.add(
            Picked(self.tblCases, "Choose a crash to see why it happened.", button("Forget all crashes", self._forget)),
            blnJoined=True,
        )
        self.layColumn.addWidget(self.pnlForm)
        self._wgtCase: QWidget | None = None
        self._strShown = ""
        self.tblCases.sigPicked.connect(self._show_case)
        frmWindow.objBridge.sigCrash.connect(self._news)

    @property
    def _objDetective(self) -> Any:
        """The feature that keeps the crashes, or None while it is off."""
        return self.objEngine.objFeatures.get("crash_detective")

    def _switched(self) -> None:
        """The feature was turned on or off. It starts a moment after the switch, and then there is news."""
        self._show_case()

    def _news(self, strId: str) -> None:
        """A crash was explained. It is opened, unless another one is being read."""
        if self.isVisible():
            blnFollow = (
                self.tblCases.current is None
                or self.tblCases.objSorted.mapToSource(self.tblCases.tblView.currentIndex()).row() == 0
            )
            self.show_cases()
            if strId and blnFollow:
                self.tblCases.tblView.selectRow(
                    self.tblCases.objSorted.mapFromSource(self.tblCases.objModel.index(0, 0)).row()
                )

    def show_cases(self) -> None:
        """Fills the list. The newest is chosen the first time, because that is what people come for."""
        lstCases = self._objDetective.cases() if self._objDetective is not None else []
        blnFirst = not self.tblCases.objModel.lstItems
        if [objCase.strId for objCase in lstCases] != [objCase.strId for objCase in self.tblCases.objModel.lstItems]:
            self.tblCases.fill(lstCases)
        if blnFirst and lstCases:
            self.tblCases.tblView.selectRow(0)

    def _show_case(self) -> None:
        """Puts everything about the chosen crash under the list."""
        objCase: Case | None = self.tblCases.current if self.pnlForm.chkPower.isChecked() else None
        strId = objCase.strId if objCase is not None else ""
        if strId == self._strShown:
            return
        self._strShown = strId
        if self._wgtCase is not None:
            self._wgtCase.setParent(None)
            self._wgtCase.deleteLater()
            self._wgtCase = None
        if objCase is not None:
            self._wgtCase = self._build(objCase)
            # In front of the empty space that keeps everything at the top.
            self.layColumn.insertWidget(1, self._wgtCase)

    def _build(self, objCase: Case) -> QWidget:
        """The explanation of one crash."""
        wgtCase = Pane()
        btnCopy = button("Copy for help", lambda: self._copy(objCase))
        btnCopy.setToolTip(shown("Copies all of this, without addresses, player IDs and passwords."))
        strWhy = objCase.strWhy
        intTimes = self._objDetective.times(objCase) if self._objDetective is not None else 1
        if intTimes > 1:
            strWhy += f" The same crash happened {intTimes} times within a week."
        pnlSteps = Group(objCase.strTitle, strWhy, btnCopy)
        for strStep, strPage in objCase.lstSteps:
            pnlSteps.add(self._step(strStep, strPage))
        wgtCase.layColumn.addWidget(pnlSteps)

        if objCase.lstClues or objCase.lstChanges:
            btnFolder = button("Open crash folder", lambda: self._open(objCase.strFolder))
            btnFolder.setVisible(bool(objCase.strFolder) and Path(objCase.strFolder).is_dir())
            pnlClues = Group("What was found", "", btnFolder)
            for strWhere, strWords in objCase.lstClues:
                pnlClues.add(Line(strWhere, strWords))
            if objCase.lstChanges:
                strMore = f" and {len(objCase.lstChanges) - 12} more" if len(objCase.lstChanges) > 12 else ""
                pnlClues.add(Line("Changed since it last ran well", "; ".join(objCase.lstChanges[:12]) + strMore + "."))
            wgtCase.layColumn.addWidget(pnlClues)

        if objCase.lstLog:
            txtLog = QPlainTextEdit("\n".join(objCase.lstLog))
            txtLog.setObjectName("log")
            txtLog.setReadOnly(True)
            txtLog.setAccessibleName(shown("The server's last lines"))
            txtLog.setFixedHeight(220)
            # The end tells the most. It only has a height, and so an end, once it is on the page.
            QTimer.singleShot(0, txtLog, lambda: txtLog.verticalScrollBar().setValue(txtLog.verticalScrollBar().maximum()))
            pnlLog = Group("The server's last lines")
            pnlLog.pnlMain.hide()
            pnlLog.layOuter.addWidget(txtLog)
            wgtCase.layColumn.addWidget(pnlLog)
        return wgtCase

    def _step(self, strStep: str, strPage: str) -> QWidget:
        """One thing to do, with the button that leads there."""
        from .pages import PAGES

        strPageId = strPage.partition(":")[0]
        strTitle = next((objEntry.strTitle for objEntry in PAGES if objEntry and objEntry.strId == strPageId), "")
        if not strTitle:
            return Line(strStep, "")
        return Line(strStep, "", button(strTitle, lambda: self.frmWindow.open(strPage)))

    def _open(self, strFolder: str) -> None:
        """Opens the folder Palworld wrote about this crash."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.normpath(strFolder)))

    def _copy(self, objCase: Case) -> None:
        """Copies the crash in words that can be pasted anywhere."""
        from ..core.report import crash_words

        QGuiApplication.clipboard().setText(crash_words(self.objEngine, objCase))
        self.frmWindow.say("Copied, without addresses, player IDs and passwords.", "good")

    def _forget(self) -> None:
        """Empties the list after asking."""
        strWords = "The list becomes empty. Palworld's own crash folders stay where they are."
        if self._objDetective is not None and Ask.sure(self, "Forget all crashes?", strWords, "Forget them"):
            self._objDetective.objBook.clear()
            self.show_cases()
