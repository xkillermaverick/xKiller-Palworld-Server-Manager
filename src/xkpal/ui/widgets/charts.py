"""The curves on the dashboard."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import (
    QPointF,
    QRectF,
    Qt,
)
from PySide6.QtGui import (
    QFontMetrics,
    QLinearGradient,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QWidget,
)

from ...core.language import shown
from .. import theme
from .basics import paint_card


class Chart(QWidget):
    """A reading with its history under it. It redraws only when it is given new readings."""

    def __init__(self, strTitle: str, strShade: str = "blue", strIcon: str = "", *, blnWhole: bool = False) -> None:
        """Starts an empty graph."""
        super().__init__()
        self._strTitle, self._strShade, self._strIcon = strTitle, strShade, strIcon
        self._strReading = ""
        self._lstPoints: list[tuple[float, float]] = []
        self._dblTop = 1.0
        self._blnWhole = blnWhole
        self._fncDescribe: Callable[[float], str] = lambda dblValue: f"{dblValue:g}"
        self.setFixedHeight(132)
        self.setMinimumWidth(150)
        self.setMouseTracking(True)
        self._dblMouse: float | None = None
        self.setAccessibleName(shown(strTitle))

    def show_values(
        self, lstPoints: Sequence[tuple[float, float]], strReading: str, dblTop: float, fncDescribe: Callable[[float], str]
    ) -> None:
        """Shows other values, at most two for every point on the screen."""
        # Two points for each pixel is plenty, however long the history is.
        intStep = max(1, len(lstPoints) // max(200, self.width() * 2))
        self._lstPoints = list(lstPoints[::intStep])
        if lstPoints and self._lstPoints[-1] != lstPoints[-1]:
            self._lstPoints.append(lstPoints[-1])
        self._strReading, self._dblTop, self._fncDescribe = strReading, max(dblTop, 1e-6), fncDescribe
        self.setAccessibleDescription(shown(strReading))
        self.update()

    def mouseMoveEvent(self, evtQt: Any) -> None:
        """Shows the value under the mouse."""
        self._dblMouse = evtQt.position().x()
        self.update()

    def leaveEvent(self, _evtQt: Any) -> None:
        """The mouse left, so the last value is shown again."""
        self._dblMouse = None
        self.update()

    def _line(self, lstSpots: Sequence[QPointF]) -> QPainterPath:
        """The line through the values, in steps when only whole numbers make sense."""
        shpLine = QPainterPath(lstSpots[0])
        for posBefore, posSpot in itertools.pairwise(lstSpots):
            if self._blnWhole:
                shpLine.lineTo(QPointF(posSpot.x(), posBefore.y()))
            shpLine.lineTo(posSpot)
        return shpLine

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the title, the line and the value."""
        pntCanvas = paint_card(self, 16)
        intWide, intHigh = self.width(), self.height()
        dblLeft = 14.0
        if self._strIcon:
            theme.draw_tile(pntCanvas, QRectF(14, 13, 22, 22), self._strIcon, self._strShade)
            dblLeft = 44.0
        recPlot = QRectF(1, 78, intWide - 2, intHigh - 79)
        strReading, dblMoment = self._strReading, None
        if len(self._lstPoints) >= 2:
            dblFirst, dblLast = self._lstPoints[0][0], self._lstPoints[-1][0]
            dblSpan = max(dblLast - dblFirst, 1.0)
            lstSpots = [
                QPointF(
                    recPlot.left() + (dblAt - dblFirst) / dblSpan * recPlot.width(),
                    recPlot.bottom() - 3 - min(dblValue / self._dblTop, 1.0) * (recPlot.height() - 5),
                )
                for dblAt, dblValue in self._lstPoints
            ]
            shpLine = self._line(lstSpots)
            shpArea = QPainterPath(shpLine)
            shpArea.lineTo(recPlot.bottomRight())
            shpArea.lineTo(recPlot.bottomLeft())
            shpArea.closeSubpath()
            shpCard = QPainterPath()
            shpCard.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 15, 15)
            brsFill = QLinearGradient(recPlot.topLeft(), recPlot.bottomLeft())
            brsFill.setColorAt(0, theme.color(self._strShade, 105))
            brsFill.setColorAt(1, theme.color(self._strShade, 14))
            pntCanvas.save()
            pntCanvas.setClipPath(shpCard)
            pntCanvas.fillPath(shpArea, brsFill)
            brsPen = QPen(
                theme.color(self._strShade), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
            )
            pntCanvas.setPen(brsPen)
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.drawPath(shpLine)
            if self._dblMouse is not None:
                dblMouse = self._dblMouse
                intNearest = min(range(len(lstSpots)), key=lambda intIndex: abs(lstSpots[intIndex].x() - dblMouse))
                dblMoment = self._lstPoints[intNearest][0]
                strReading = self._fncDescribe(self._lstPoints[intNearest][1])
                pntCanvas.setPen(QPen(theme.color("text", 120), 1))
                pntCanvas.drawLine(
                    QPointF(lstSpots[intNearest].x(), recPlot.top()), QPointF(lstSpots[intNearest].x(), recPlot.bottom())
                )
                pntCanvas.setPen(QPen(theme.color("panel"), 2))
                pntCanvas.setBrush(theme.color(self._strShade))
                pntCanvas.drawEllipse(lstSpots[intNearest], 5, 5)
            pntCanvas.restore()
        pntCanvas.setFont(theme.body_font(13, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("soft"))
        strHeading = self._strTitle
        if dblMoment is not None:
            from datetime import datetime

            from ...core.text import clock

            strHeading = clock(datetime.fromtimestamp(dblMoment))
        pntCanvas.drawText(QRectF(dblLeft, 13, intWide - dblLeft - 10, 22), Qt.AlignmentFlag.AlignVCenter, shown(strHeading))
        strBig, _, strSmall = shown(strReading).partition(" ")
        fntText = theme.display_font(26)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.drawText(QRectF(14, 40, intWide - 28, 32), Qt.AlignmentFlag.AlignVCenter, strBig)
        intAfter = 14 + QFontMetrics(fntText).horizontalAdvance(strBig) + 5
        pntCanvas.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("soft"))
        pntCanvas.drawText(
            QRectF(intAfter, 44, max(0.0, intWide - intAfter - 8), 26), Qt.AlignmentFlag.AlignVCenter, strSmall
        )
