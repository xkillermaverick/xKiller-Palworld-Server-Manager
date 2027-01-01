"""The report of a month on the Console page: the time online day by day, what broke it, and what was done."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QDate, QEvent, QLocale, QRectF, Qt
from PySide6.QtGui import QHelpEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QToolTip, QWidget

from ..core import online, text
from ..core.language import shown
from ..core.sheet import moment, write_sheet
from . import theme
from .flow import Flow
from .forms import Choice, Form
from .homecards import Fact
from .widgets import Card, Group, Pane, Table, button

if TYPE_CHECKING:
    from .window import Window

TALL, FOOT, GAP = 44, 20, 3  # The height of a bar, the room for the dates under them, and the gap between two.
PROMISES = (("", "None"), *((strOne, f"{strOne}%") for strOne in ("99", "99.5", "99.9", "99.95")))


def shade(dicDay: dict[str, Any]) -> str:
    """The color of a day: everything was fine, it broke for a moment, or for longer than a hundredth of the time."""
    varShare = online.share(dicDay)
    if varShare is None:
        return "blue" if dicDay["planned"] else ""
    return "green" if not dicDay["broken"] else "orange" if varShare >= 99 else "red"


def of_day(dicDay: dict[str, Any]) -> str:
    """A day in words."""
    lstWords = []
    if (varShare := online.share(dicDay)) is not None:
        lstWords.append(shown(f"Online {varShare:g}% of the time."))
    for strName, strTitle in (("broken", "Broken"), ("planned", "Maintenance"), ("unknown", "Not known")):
        if dicDay[strName] >= 1:
            lstWords.append(f"{shown(strTitle)}: {shown(text.duration(dicDay[strName]))}")
    return "\n".join(lstWords) or shown("The server was off.")


class DayBars(QWidget):
    """A bar for each day of a month."""

    def __init__(self) -> None:
        """Starts without any day."""
        super().__init__()
        self._lstDays: list[dict[str, Any]] = []
        self.setFixedHeight(TALL + FOOT)
        self.setAccessibleName(shown("Time online"))

    def fill(self, lstDays: list[dict[str, Any]]) -> None:
        """Shows other days."""
        self._lstDays = lstDays
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the days, and the first and last date under them."""
        if not self._lstDays:
            return
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setFont(theme.body_font(12))
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        dblWide = self.width() / len(self._lstDays)
        for intPlace, dicDay in enumerate(self._lstDays):
            strShade = shade(dicDay)
            pntCanvas.setBrush(theme.color(strShade or "raised"))
            pntCanvas.drawRoundedRect(QRectF(intPlace * dblWide, 0, dblWide - GAP, TALL), 3, 3)
        pntCanvas.setPen(theme.color("soft"))
        recFoot = QRectF(0, TALL, self.width() - GAP, FOOT)
        for intPlace, enmSide in ((0, Qt.AlignmentFlag.AlignLeft), (-1, Qt.AlignmentFlag.AlignRight)):
            strDay = text.date(datetime.fromisoformat(self._lstDays[intPlace]["day"]).timestamp())
            pntCanvas.drawText(recFoot, Qt.AlignmentFlag.AlignVCenter | enmSide, shown(strDay))

    def event(self, evtQt: QEvent) -> bool:
        """Says everything about the day under the mouse."""
        if isinstance(evtQt, QHelpEvent) and evtQt.type() == QEvent.Type.ToolTip and self._lstDays:
            intPlace = min(int(evtQt.pos().x() * len(self._lstDays) / max(self.width(), 1)), len(self._lstDays) - 1)
            dicDay = self._lstDays[intPlace]
            strWhen = shown(text.date(datetime.fromisoformat(dicDay["day"]).timestamp()))
            QToolTip.showText(evtQt.globalPos(), f"{strWhen}\n{of_day(dicDay)}", self)
            return True
        return super().event(evtQt)


class OnlineReport(Pane):
    """Everything about one month."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page. It is filled when it is looked at."""
        super().__init__()
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self._dicMonth: dict[str, Any] = {}
        self.cboMonth = Choice()
        self.cboMonth.setMinimumWidth(190)
        self.cboMonth.setAccessibleName(shown("Month"))
        self.cboMonth.currentIndexChanged.connect(lambda _intIndex: self.show_month())
        wgtSide = QWidget()
        laySide = QHBoxLayout(wgtSide)
        laySide.setContentsMargins(0, 0, 0, 0)
        laySide.setSpacing(8)
        laySide.addWidget(button("Save as table", self._save))
        laySide.addWidget(self.cboMonth)
        pnlTop = Card("Time online", wgtSide=wgtSide)
        self.wgtBars = DayBars()
        pnlTop.add(self.wgtBars)
        self.dicFacts = {
            "share": Fact("activity", "Online"),
            "broken": Fact("circle-alert", "Broken"),
            "planned": Fact("hammer", "Maintenance"),
            "unknown": Fact("circle-question-mark", "Not known"),
            "owed": Fact("scroll-text", "Time owed"),
            "restarts": Fact("refresh-cw", "Restarts"),
            "crashes": Fact("zap", "Crashes"),
            "backups": Fact("archive", "Backups"),
        }
        self.dicFacts["unknown"].setToolTip(shown("The app was closed, so nobody looked."))
        layFacts = Flow(None, 12)
        for wgtFact in self.dicFacts.values():
            for lblWords in wgtFact.findChildren(QLabel):
                lblWords.setWordWrap(False)
            wgtFact.setFixedSize(176, 40)
            layFacts.addWidget(wgtFact)
        pnlTop.layOuter.addSpacing(8)
        pnlTop.layOuter.addLayout(layFacts)
        self.layColumn.addWidget(pnlTop)

        pnlForm = Form(frmWindow.objBridge)
        pnlForm.choice(
            "Promised time online",
            "Maintenance does not count against it.",
            self.objEngine.settings.objServer,
            "strPromise",
            PROMISES,
            lambda _varNew: self.show_month(),
        )
        self.layColumn.addWidget(pnlForm)

        self.tblBreaks = Table(
            [
                (
                    "Broke",
                    lambda dicOne: text.when(dicOne["from"]),
                    lambda dicOne: dicOne["from"],
                ),
                (
                    "For",
                    lambda dicOne: text.duration(dicOne["to"] - dicOne["from"]) if dicOne["to"] else "Still",
                    lambda dicOne: dicOne["to"] - dicOne["from"],
                ),
                ("Why", lambda dicOne: dicOne["why"], lambda dicOne: dicOne["why"]),
            ],
            "Nothing broke in this month.",
            strIcon="circle-check",
            intHeight=220,
            strName="What broke",
        )
        self.tblDone = Table(
            [
                ("Event", lambda dicOne: dicOne["title"], lambda dicOne: dicOne["title"].casefold()),
                ("Details", lambda dicOne: dicOne["detail"], lambda dicOne: dicOne["detail"]),
                ("When", lambda dicOne: text.when(dicOne["at"]), lambda dicOne: dicOne["at"]),
            ],
            "No updates in this month.",
            strIcon="hammer",
            intHeight=220,
            strName="What was done",
        )
        for strTitle, tblOne in (("What broke", self.tblBreaks), ("What was done", self.tblDone)):
            pnlOne = Group(strTitle)
            pnlOne.add(tblOne)
            self.layColumn.addWidget(pnlOne)

    def show_report(self) -> None:
        """Called while the page is seen. The list of months grows by itself."""
        lstMonths = self.objEngine.objOnline.months()
        if lstMonths != [self.cboMonth.itemData(intAt) for intAt in range(self.cboMonth.count())]:
            strBefore = self.cboMonth.currentData()
            self.cboMonth.blockSignals(True)
            self.cboMonth.clear()
            for strMonth in lstMonths:
                intYear, intMonth = map(int, strMonth.split("-"))
                self.cboMonth.addItem(QLocale().toString(QDate(intYear, intMonth, 1), "MMMM yyyy"), strMonth)
            self.cboMonth.setCurrentIndex(max(0, self.cboMonth.findData(strBefore)))
            self.cboMonth.blockSignals(False)
        self.show_month()

    def show_month(self) -> None:
        """Fills everything with the chosen month."""
        strMonth = self.cboMonth.currentData() or date.today().isoformat()[:7]
        dblPromise = float(self.objEngine.settings.objServer.strPromise or 0)
        self._dicMonth = dicMonth = self.objEngine.objOnline.month(strMonth, dblPromise)
        self.wgtBars.fill(dicMonth["days"])
        self.dicFacts["share"].tell("Not known yet" if dicMonth["share"] is None else f"{dicMonth['share']:g}%")
        for strName in ("broken", "planned", "unknown", "owed"):
            self.dicFacts[strName].tell(text.duration(dicMonth[strName], blnShort=True) if dicMonth[strName] else "None")
        for strName in ("restarts", "crashes", "backups"):
            self.dicFacts[strName].tell(f"{dicMonth[strName]:,.0f}")
        self.dicFacts["unknown"].setVisible(dicMonth["unknown"] >= 60)
        self.dicFacts["owed"].setVisible(bool(dblPromise))
        for tblOne, strName in ((self.tblBreaks, "breaks"), (self.tblDone, "done")):
            if tblOne.objModel.lstItems != dicMonth[strName]:
                tblOne.fill(dicMonth[strName])

    def _save(self) -> None:
        """Keeps the month as a table: one line for each day, and under them everything that broke."""
        dicMonth = self._dicMonth
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Save as table"), f"Palworld {dicMonth['month']}.csv", "Table (*.csv)"
        )
        if not strPath:
            return
        tupNames = (*online.TIMES, *online.COUNTED.values())
        lstRows = [[dicDay["day"], *(round(dicDay[strName]) for strName in tupNames)] for dicDay in dicMonth["days"]]
        lstRows += [[moment(dicOne["from"]), moment(dicOne["to"]), dicOne["why"]] for dicOne in dicMonth["breaks"]]
        tupHeads = ("Day", "Online (s)", "Maintenance (s)", "Broken (s)", "Not known (s)", "Restarts", "Crashes", "Backups")
        self.frmWindow.objBridge.run(lambda: write_sheet(Path(strPath), tupHeads, lstRows), strSaid="Report saved.")
