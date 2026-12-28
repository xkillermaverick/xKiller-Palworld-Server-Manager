"""The server's numbers as curves: what each one shows, and the large view with the last seven days."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core import text
from ..core.language import shown
from ..core.metrics import HOURS, WEEK, Sample
from ..core.settings import WEEKDAYS
from . import theme
from .widgets import Ask, Chart, Tabs, label, row

if TYPE_CHECKING:
    from ..core.engine import Snapshot
    from .window import Window

RANGES = (("6 hours", HOURS), ("7 days", WEEK))


@dataclass(frozen=True, slots=True)
class Reading:
    """One of the server's numbers: its name and color, where it comes from, and how it is said."""

    strTitle: str
    strShade: str
    strIcon: str
    fncValue: Callable[[Sample], float]
    fncDescribe: Callable[[float], str]
    # What it is right now, or None while the server is off.
    fncNow: Callable[[Snapshot], str]
    # The top of the curve, from the values and what the server says about itself.
    fncTop: Callable[[Sequence[float], Snapshot], float]

    def show(self, wgtChart: Chart, lstSamples: Sequence[Sample], objNow: Snapshot) -> list[tuple[float, float]]:
        """Gives a curve its values, and says which ones they are."""
        lstPoints = [(objOne.dblAt, self.fncValue(objOne)) for objOne in lstSamples]
        dblTop = self.fncTop([dblValue for _dblAt, dblValue in lstPoints], objNow)
        wgtChart.show_values(lstPoints, self.fncNow(objNow), dblTop, self.fncDescribe)
        return lstPoints


PLAYERS = Reading(
    "Players",
    "blue",
    "users",
    lambda objOne: objOne.intPlayers,
    lambda dblValue: text.count(round(dblValue), "player"),
    lambda objNow: f"{objNow.objMetrics.intPlayers} of {objNow.objMetrics.intMaxPlayers}" if objNow.objMetrics else "None",
    lambda _lstValues, objNow: objNow.objMetrics.intMaxPlayers if objNow.objMetrics else 32,
)
SPEED = Reading(
    "Server speed",
    "green",
    "zap",
    lambda objOne: objOne.intFps,
    lambda dblValue: f"{dblValue:.0f} fps",
    lambda objNow: f"{objNow.objMetrics.intFps} fps" if objNow.objMetrics else "None",
    lambda _lstValues, _objNow: 60,
)
MEMORY = Reading(
    "Memory",
    "purple",
    "memory-stick",
    lambda objOne: objOne.intMemory,
    text.size,
    lambda objNow: text.size(objNow.intMemory) if objNow.intMemory else "None",
    lambda lstValues, _objNow: max(lstValues, default=1024**3) * 1.2,
)
PROCESSOR = Reading(
    "Processor",
    "orange",
    "cpu",
    lambda objOne: objOne.dblCpu,
    lambda dblValue: f"{dblValue:.0f}%",
    lambda objNow: f"{objNow.dblCpu:.0f}%" if objNow.running else "None",
    lambda lstValues, _objNow: max([100.0, *lstValues]),
)


class Large(Chart):
    """A curve with room for the times under it and the values beside it."""

    intPoints = 170

    def __init__(self, objReading: Reading, dblSpan: float) -> None:
        """Always shows the whole time, also the part from before there were readings."""
        super().__init__(objReading.strTitle, objReading.strShade, objReading.strIcon)
        self._dblSpan = dblSpan
        self.setFixedHeight(330)
        self.setMinimumWidth(720)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _plot(self) -> QRectF:
        """Leaves room for the words around the curve."""
        return QRectF(16, 88, self.width() - 100, self.height() - 124)

    def _extent(self) -> tuple[float, float]:
        """Up to now, so that a server that is off right now shows it."""
        dblNow = time.time()
        return dblNow - self._dblSpan, dblNow

    def _moment(self, dblMoment: float) -> str:
        """The day belongs to it when the curve is longer than one."""
        return text.when(dblMoment) if self._dblSpan > HOURS else text.clock(datetime.fromtimestamp(dblMoment))

    def _ticks(self) -> list[tuple[float, str]]:
        """The full hours, or the start of each day."""
        dblFirst, dblLast = self._extent()
        dtmTick, dtmFirst = datetime.fromtimestamp(dblFirst), datetime.fromtimestamp(dblFirst)
        blnDays = self._dblSpan > HOURS
        dtmTick = dtmTick.replace(minute=0, second=0, microsecond=0, **({"hour": 0} if blnDays else {}))
        lstTicks = []
        while dtmTick.timestamp() < dblLast:
            if dtmTick > dtmFirst:
                lstTicks.append((dtmTick.timestamp(), WEEKDAYS[dtmTick.weekday()] if blnDays else text.clock(dtmTick)))
            dtmTick += timedelta(days=1) if blnDays else timedelta(hours=1)
        return lstTicks

    def _curve(self, pntCanvas: QPainter) -> tuple[str, float | None]:
        """Paints the lines behind the curve first."""
        recPlot, (dblFirst, dblLast) = self._plot(), self._extent()
        pntCanvas.setFont(theme.body_font(12))
        for dblPart in (0.0, 0.5, 1.0):
            dblHigh = recPlot.bottom() - 6 - dblPart * (recPlot.height() - 8)
            pntCanvas.setPen(QPen(theme.color("hair"), 1))
            pntCanvas.drawLine(QPointF(recPlot.left(), dblHigh), QPointF(recPlot.right(), dblHigh))
            pntCanvas.setPen(theme.color("soft"))
            recWords = QRectF(recPlot.right() + 8, dblHigh - 10, self.width() - recPlot.right() - 12, 20)
            strWords = shown(self._fncDescribe(self._dblTop * dblPart)) if dblPart else "0"
            pntCanvas.drawText(recWords, Qt.AlignmentFlag.AlignVCenter, strWords)
        for dblAt, strWords in self._ticks():
            dblWide = recPlot.left() + (dblAt - dblFirst) / (dblLast - dblFirst) * recPlot.width()
            pntCanvas.setPen(QPen(theme.color("hair"), 1))
            pntCanvas.drawLine(QPointF(dblWide, recPlot.top()), QPointF(dblWide, recPlot.bottom() + 16))
            pntCanvas.setPen(theme.color("soft"))
            if dblWide < recPlot.right() - 24:
                recWords = QRectF(dblWide + 6, recPlot.bottom() + 1, 90, 20)
                pntCanvas.drawText(recWords, Qt.AlignmentFlag.AlignVCenter, shown(strWords))
        return super()._curve(pntCanvas)


class Graphs(Ask):
    """The large view. It opens with the curve that was clicked."""

    def __init__(self, frmWindow: Window, tupReadings: Sequence[Reading], intOpen: int = 0) -> None:
        """Puts the choices above the curve, and the highest and the usual value below it."""
        super().__init__(frmWindow, "Graphs", "", "Done")
        self.btnBack.hide()
        self._frmWindow, self._tupReadings = frmWindow, tupReadings
        self.wgtWhat = Tabs([objReading.strTitle for objReading in tupReadings])
        self.wgtLong = Tabs([strName for strName, _dblSpan in RANGES])
        self.layFields.setSpacing(12)
        self.layFields.addLayout(row(self.wgtWhat, 1, self.wgtLong))
        self.wgtChart: Large | None = None
        self.lblFacts = label("", "soft")
        self.layFields.addWidget(self.lblFacts)
        self.wgtWhat.pick(intOpen)
        for wgtTabs in (self.wgtWhat, self.wgtLong):
            wgtTabs.sigChosen.connect(lambda _intIndex: self._draw())
        self._draw()
        tmrFresh = QTimer(self)
        tmrFresh.timeout.connect(self._fill)
        tmrFresh.start(5000)

    def _draw(self) -> None:
        """Another curve or another length was chosen."""
        wgtOld: QWidget | None = self.wgtChart
        self.wgtChart = Large(self._tupReadings[self.wgtWhat.current], RANGES[self.wgtLong.current][1])
        self.layFields.insertWidget(1, self.wgtChart)
        if wgtOld is not None:
            wgtOld.hide()
            self.layFields.removeWidget(wgtOld)
            wgtOld.deleteLater()
        self._fill()

    def _fill(self) -> None:
        """Gives the curve the newest readings."""
        objReading, objMetrics = self._tupReadings[self.wgtWhat.current], self._frmWindow.objEngine.objMetrics
        lstSamples = objMetrics.week() if self.wgtLong.current else objMetrics.samples()
        assert self.wgtChart is not None
        lstPoints = objReading.show(self.wgtChart, lstSamples, self._frmWindow.objLatest)
        if len(lstPoints) < 2:
            self.lblFacts.setText(shown("The curve starts when the server has run for a few minutes."))
            return
        dblAt, dblMost = max(lstPoints, key=lambda tupPoint: tupPoint[1])
        dblUsual = sum(dblValue for _dblAt, dblValue in lstPoints) / len(lstPoints)
        strMost, strUsual = objReading.fncDescribe(dblMost), objReading.fncDescribe(dblUsual)
        self.lblFacts.setText(shown(f"Highest: {strMost}, {text.when(dblAt, blnInside=True)}. Average: {strUsual}."))
