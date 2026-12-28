"""The curves on the dashboard."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from PySide6.QtCore import (
    QPointF,
    QRectF,
    Qt,
)
from PySide6.QtGui import (
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QWidget,
)

from ...core.language import shown
from ...core.text import clock
from .. import theme
from .basics import corner, paint_card

# How many points a curve has at most. More of them only make it nervous.
POINTS = 40


def calm(lstPoints: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Few points for a curve: the average of each stretch of time, and the newest reading as it is."""
    if len(lstPoints) <= POINTS:
        return list(lstPoints)
    dblFirst, dblSpan = lstPoints[0][0], max(lstPoints[-1][0] - lstPoints[0][0], 1.0)
    dicParts: dict[int, list[tuple[float, float]]] = {}
    for dblAt, dblValue in lstPoints[:-1]:
        dicParts.setdefault(int((dblAt - dblFirst) / dblSpan * (POINTS - 1)), []).append((dblAt, dblValue))
    lstCalm = [
        (sum(dblAt for dblAt, _ in lstPart) / len(lstPart), sum(dblValue for _, dblValue in lstPart) / len(lstPart))
        for lstPart in dicParts.values()
    ]
    return [*lstCalm, lstPoints[-1]]


def curve(lstSpots: Sequence[QPointF]) -> QPainterPath:
    """A soft line through all points. It never swings past a point, so it shows nothing that was not there."""
    shpLine = QPainterPath(lstSpots[0])
    lstRises = [
        (posAfter.y() - posBefore.y()) / max(posAfter.x() - posBefore.x(), 1e-6)
        for posBefore, posAfter in itertools.pairwise(lstSpots)
    ]
    # Level where the line turns around, and in between never steeper than the flatter side allows.
    lstLeans = [
        lstRises[0],
        *(
            0.0 if dblLeft * dblRight <= 0 else 2 * dblLeft * dblRight / (dblLeft + dblRight)
            for dblLeft, dblRight in itertools.pairwise(lstRises)
        ),
        lstRises[-1],
    ]
    for intIndex, (posBefore, posAfter) in enumerate(itertools.pairwise(lstSpots)):
        dblThird = (posAfter.x() - posBefore.x()) / 3
        shpLine.cubicTo(
            QPointF(posBefore.x() + dblThird, posBefore.y() + lstLeans[intIndex] * dblThird),
            QPointF(posAfter.x() - dblThird, posAfter.y() - lstLeans[intIndex + 1] * dblThird),
            posAfter,
        )
    return shpLine


class Chart(QWidget):
    """A reading with its history under it. It redraws only when it is given new readings."""

    def __init__(self, strTitle: str, strShade: str = "blue", strIcon: str = "") -> None:
        """Starts an empty graph."""
        super().__init__()
        self._strTitle, self._strShade, self._strIcon = strTitle, strShade, strIcon
        self._strReading = ""
        self._lstPoints: list[tuple[float, float]] = []
        self._dblTop = 1.0
        self._fncDescribe: Callable[[float], str] = lambda dblValue: f"{dblValue:g}"
        self.setFixedHeight(132)
        self.setMinimumWidth(150)
        self.setMouseTracking(True)
        self._dblMouse: float | None = None
        self.setAccessibleName(shown(strTitle))

    def show_values(
        self, lstPoints: Sequence[tuple[float, float]], strReading: str, dblTop: float, fncDescribe: Callable[[float], str]
    ) -> None:
        """Shows other values."""
        self._lstPoints = calm(lstPoints)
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

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the title, the curve and the value."""
        pntCanvas = paint_card(self)
        strReading, dblMoment = self._strReading, None
        if len(self._lstPoints) >= 2:
            strFound, dblMoment = self._curve(pntCanvas)
            strReading = strFound or strReading
        self._heading(pntCanvas, dblMoment)
        self._value(pntCanvas, strReading)

    def _curve(self, pntCanvas: QPainter) -> tuple[str, float | None]:
        """Paints the curve, and the point under the mouse. Gives the words and the time of that point."""
        recPlot = QRectF(1, 78, self.width() - 2, self.height() - 79)
        dblFirst, dblLast = self._lstPoints[0][0], self._lstPoints[-1][0]
        dblSpan = max(dblLast - dblFirst, 1.0)
        lstSpots = [
            QPointF(
                recPlot.left() + (dblAt - dblFirst) / dblSpan * recPlot.width(),
                recPlot.bottom() - 6 - min(dblValue / self._dblTop, 1.0) * (recPlot.height() - 8),
            )
            for dblAt, dblValue in self._lstPoints
        ]
        shpLine = curve(lstSpots)
        shpArea = QPainterPath(shpLine)
        shpArea.lineTo(recPlot.bottomRight())
        shpArea.lineTo(recPlot.bottomLeft())
        shpArea.closeSubpath()
        shpCard, dblCorner = QPainterPath(), max(0.0, corner(self.height()) - 1)
        shpCard.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), dblCorner, dblCorner)
        brsFill = QLinearGradient(recPlot.topLeft(), recPlot.bottomLeft())
        brsFill.setColorAt(0, theme.color(self._strShade, 95))
        brsFill.setColorAt(1, theme.color(self._strShade, 0))
        pntCanvas.save()
        pntCanvas.setClipPath(shpCard)
        pntCanvas.fillPath(shpArea, brsFill)
        clrLine = theme.color(self._strShade)
        pntCanvas.setPen(QPen(clrLine, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        pntCanvas.drawPath(shpLine)
        strWords, dblMoment = "", None
        if self._dblMouse is not None:
            dblMouse = self._dblMouse
            intNearest = min(range(len(lstSpots)), key=lambda intIndex: abs(lstSpots[intIndex].x() - dblMouse))
            dblMoment, dblValue = self._lstPoints[intNearest]
            strWords, posSpot = self._fncDescribe(dblValue), lstSpots[intNearest]
            pntCanvas.setPen(QPen(theme.color("text", 90), 1))
            pntCanvas.drawLine(QPointF(posSpot.x(), recPlot.top()), QPointF(posSpot.x(), recPlot.bottom()))
            pntCanvas.setPen(QPen(theme.color("panel"), 2))
            pntCanvas.setBrush(clrLine)
            pntCanvas.drawEllipse(posSpot, 5, 5)
        pntCanvas.restore()
        return strWords, dblMoment

    def _heading(self, pntCanvas: QPainter, dblMoment: float | None) -> None:
        """Paints the icon and the title, or the time of the point under the mouse."""
        dblLeft = 16.0
        if self._strIcon and theme.objSkin.strIcons == "colored":
            theme.draw_tile(pntCanvas, QRectF(14, 13, 22, 22), self._strIcon, self._strShade)
            dblLeft = 44.0
        elif self._strIcon:
            pixIcon = theme.icon(self._strIcon, self._strShade, 18, self.devicePixelRatioF())
            pntCanvas.drawPixmap(QPointF(16, 15), pixIcon)
            dblLeft = 41.0
        strHeading = clock(datetime.fromtimestamp(dblMoment)) if dblMoment is not None else self._strTitle
        fntText = theme.body_font(13, theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(theme.color("soft"))
        dblRoom = self.width() - dblLeft - 10
        strWords = QFontMetrics(fntText).elidedText(shown(strHeading), Qt.TextElideMode.ElideRight, int(dblRoom))
        pntCanvas.drawText(QRectF(dblLeft, 13, dblRoom, 22), Qt.AlignmentFlag.AlignVCenter, strWords)

    def _value(self, pntCanvas: QPainter, strReading: str) -> None:
        """Paints the number large and what belongs to it small."""
        strBig, _, strSmall = shown(strReading).partition(" ")
        fntText = theme.display_font(26)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(theme.color("title"))
        pntCanvas.drawText(QRectF(16, 40, self.width() - 30, 32), Qt.AlignmentFlag.AlignVCenter, strBig)
        intAfter = 16 + QFontMetrics(fntText).horizontalAdvance(strBig) + 5
        pntCanvas.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("soft"))
        recSmall = QRectF(intAfter, 44, max(0.0, self.width() - intAfter - 8), 26)
        pntCanvas.drawText(recSmall, Qt.AlignmentFlag.AlignVCenter, strSmall)
