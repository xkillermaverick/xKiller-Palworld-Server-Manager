"""The last twelve hours and the next twelve on one line."""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from ..core import text
from ..core.events import Event, Level
from ..core.language import shown
from . import theme

HALF = 12 * 3600
_DOTS = {Level.GOOD: "green", Level.WARNING: "orange", Level.ERROR: "red"}
# Where the line is, and how thick it is.
_MIDDLE, _THICK = 40.0, 10.0


class Timeline(QWidget):
    """What happened and what is planned, with now in the middle."""

    def __init__(self) -> None:
        """Prepares an empty line."""
        super().__init__()
        self.setFixedHeight(76)
        self.setMouseTracking(True)
        self.setAccessibleName(shown("Timeline of the last and next twelve hours"))
        self._lstPast: Sequence[Event] = []
        self._lstPlans: Sequence[tuple[float, str]] = []
        self._dblMouse: float | None = None

    def show_plan(self, lstPast: Sequence[Event], lstPlans: Sequence[tuple[float, str]]) -> None:
        """Shows what happened and what is planned."""
        self._lstPast, self._lstPlans = lstPast, lstPlans
        self.setAccessibleDescription(
            shown(" ".join(self.words(dblAt, strWords) for dblAt, strWords in lstPlans) or "Nothing planned")
        )
        self.update()

    @staticmethod
    def words(dblAt: float, strWords: str) -> str:
        """A plan as a sentence. The whole sentence stands here, because other languages put it together in another way."""
        strWhen = text.when(dblAt, blnInside=True)
        if strWords in ("Restart", "Backup"):
            return f"Restart {strWhen}." if strWords == "Restart" else f"Backup {strWhen}."
        return f"{shown(strWords)}, {text.when(dblAt)}."

    def mouseMoveEvent(self, evtQt: Any) -> None:
        """Shows the words for the mark under the mouse."""
        self._dblMouse = evtQt.position().x()
        self.update()

    def leaveEvent(self, _evtQt: Any) -> None:
        """The mouse left the line."""
        self._dblMouse = None
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the line, a mark for everything on it, and the words over it."""
        dblNow = time.time()
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._track(pntCanvas)
        self._hours(pntCanvas, dblNow)
        self._title(pntCanvas, self._marks(pntCanvas, dblNow))

    def _place(self, dblAt: float, dblNow: float) -> float:
        """Where a moment is on the line."""
        return (dblAt - dblNow + HALF) / (2 * HALF) * self.width()

    def _track(self, pntCanvas: QPainter) -> None:
        """Paints the line itself. The half that is over is colored."""
        recTrack = QRectF(0, _MIDDLE - _THICK / 2, self.width(), _THICK)
        shpOutline = QPainterPath()
        shpOutline.addRoundedRect(recTrack, _THICK / 2, _THICK / 2)
        pntCanvas.fillPath(shpOutline, theme.color("field"))
        pntCanvas.save()
        pntCanvas.setClipPath(shpOutline)
        brsPast = QLinearGradient(0, 0, self.width() / 2, 0)
        brsPast.setColorAt(0, theme.color("accent", 40))
        brsPast.setColorAt(1, theme.color("accent", 170))
        pntCanvas.fillRect(QRectF(0, recTrack.top(), self.width() / 2, _THICK), brsPast)
        pntCanvas.restore()

    def _hours(self, pntCanvas: QPainter, dblNow: float) -> None:
        """Writes every third hour under the line."""
        pntCanvas.setFont(theme.body_font(12, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("soft"))
        dtmHour = datetime.fromtimestamp(dblNow - HALF).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while (dblAt := dtmHour.timestamp()) < dblNow + HALF:
            dblSpot = self._place(dblAt, dblNow)
            if dtmHour.hour % 3 == 0 and 24 < dblSpot < self.width() - 24:
                strWords = shown(dtmHour.strftime("%I %p").lstrip("0"))
                pntCanvas.drawText(QRectF(dblSpot - 34, _MIDDLE + 14, 68, 18), Qt.AlignmentFlag.AlignHCenter, strWords)
            dtmHour += timedelta(hours=1)

    def _marks(self, pntCanvas: QPainter, dblNow: float) -> list[tuple[float, str]]:
        """Paints a dot for what happened and a ring for what is planned. Gives the place and the words of each."""
        lstMarks: list[tuple[float, str]] = []
        clrCard = theme.color("panel")
        for objEvent in self._lstPast:
            dblSpot = self._place(objEvent.dblAt, dblNow)
            lstMarks.append((dblSpot, f"{objEvent.strTitle}, {text.clock(datetime.fromtimestamp(objEvent.dblAt))}"))
            pntCanvas.setPen(QPen(clrCard, 2))
            pntCanvas.setBrush(theme.color(_DOTS.get(objEvent.strLevel, "blue")))
            pntCanvas.drawEllipse(QPointF(dblSpot, _MIDDLE), 6, 6)
        for dblAt, strWords in self._lstPlans:
            dblSpot = self._place(dblAt, dblNow)
            if dblSpot <= self.width():
                lstMarks.append((dblSpot, self.words(dblAt, strWords)))
                pntCanvas.setPen(QPen(theme.color("ink"), 2.5))
                pntCanvas.setBrush(clrCard)
                pntCanvas.drawEllipse(QPointF(dblSpot, _MIDDLE), 6, 6)
        dblHere = self.width() / 2
        pntCanvas.setPen(QPen(theme.color("text"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        pntCanvas.drawLine(QPointF(dblHere, _MIDDLE - 11), QPointF(dblHere, _MIDDLE + 11))
        return lstMarks

    def _title(self, pntCanvas: QPainter, lstMarks: Sequence[tuple[float, str]]) -> None:
        """Writes what is under the mouse, or that the middle is now."""
        dblSpot, strWords = self.width() / 2, "Now"
        if self._dblMouse is not None and lstMarks:
            dblMouse = self._dblMouse
            dblSpot, strWords = min(lstMarks, key=lambda tupMark: abs(tupMark[0] - dblMouse))
        strWords = shown(strWords)
        pntCanvas.setFont(theme.body_font(13, theme.QFont.Weight.DemiBold))
        pntCanvas.setPen(theme.color("text"))
        intRoom = pntCanvas.fontMetrics().horizontalAdvance(strWords) + 6
        dblLeft = min(max(0.0, dblSpot - intRoom / 2), self.width() - intRoom)
        pntCanvas.drawText(QRectF(dblLeft, 2, intRoom, 22), Qt.AlignmentFlag.AlignCenter, strWords)
