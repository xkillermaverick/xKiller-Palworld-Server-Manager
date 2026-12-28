"""A landscape as sheets that lie behind each other. Each one moves a little by itself, and a little with the pointer.

Every sheet is drawn once and then only moved, so a landscape in motion costs hardly more than one that stands still.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap

# How far a sheet goes on beyond the edges, so that no edge shows when it moves.
SPARE = 18
TURN = 2 * math.pi


@dataclass(slots=True)
class Sheet:
    """One sheet and the way it moves."""

    pixImage: QPixmap
    # Where its upper left corner is while nothing moves.
    posAt: QPointF
    # How far it follows the pointer: 0 is as far away as the stars, 1 is right in front.
    dblNear: float = 0.0
    # Dots per second to the right. What leaves on one side comes back on the other after `dblRound` dots.
    dblDrift: float = 0.0
    dblRound: float = 0.0
    # Dots it sways to each side, and up and down, and the seconds that takes.
    dblSway: float = 0.0
    dblRise: float = 0.0
    dblPeriod: float = 10.0
    # How much of it fades away and comes back, from 0 to 1.
    dblPulse: float = 0.0
    dblStart: float = 0.0

    @property
    def moves(self) -> bool:
        """Says if it moves by itself."""
        return bool(self.dblDrift or self.dblSway or self.dblRise or self.dblPulse)

    def paint(self, pntCanvas: QPainter, dblTime: float, posLook: QPointF) -> None:
        """Paints it where it is at this moment. `posLook` is where the pointer is, from -1 to 1."""
        dblPhase = TURN * dblTime / self.dblPeriod + self.dblStart
        posNow = self.posAt + QPointF(
            self.dblSway * math.sin(dblPhase) - posLook.x() * self.dblNear * SPARE * 0.8,
            self.dblRise * math.cos(dblPhase) - posLook.y() * self.dblNear * 5,
        )
        if self.dblDrift:
            dblWide = self.pixImage.width() / self.pixImage.devicePixelRatio()
            dblPath = (posNow.x() + dblWide + self.dblDrift * dblTime) % self.dblRound
            posNow.setX(dblPath - dblWide)
        dblBefore = pntCanvas.opacity()
        if self.dblPulse:
            pntCanvas.setOpacity(dblBefore * (1 - self.dblPulse * (0.5 + 0.5 * math.sin(dblPhase * 1.37))))
        pntCanvas.drawPixmap(posNow, self.pixImage)
        pntCanvas.setOpacity(dblBefore)


def sheet(recPlace: QRectF, dblRatio: float, fncDraw: Callable[[QPainter], None], **dicHow: float) -> Sheet:
    """Draws a sheet that covers this place. The painter uses the same places as the whole picture does."""
    intWide, intHigh = max(1, math.ceil(recPlace.width() * dblRatio)), max(1, math.ceil(recPlace.height() * dblRatio))
    pixImage = QPixmap(intWide, intHigh)
    pixImage.setDevicePixelRatio(dblRatio)
    pixImage.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(pixImage)
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.translate(-recPlace.topLeft())
    fncDraw(pntCanvas)
    pntCanvas.end()
    return Sheet(pixImage, recPlace.topLeft(), **dicHow)


def soft_sheet(recPlace: QRectF, fncDraw: Callable[[QPainter], None], intLess: int = 6, **dicHow: float) -> Sheet:
    """The same for something without edges, such as a glow. It is drawn small and shown large, which saves memory."""
    objSmall = sheet(recPlace, 1 / intLess, fncDraw, **dicHow)
    imgLarge = objSmall.pixImage.toImage()
    imgLarge.setDevicePixelRatio(1)
    objSmall.pixImage = QPixmap.fromImage(
        imgLarge.scaled(
            round(recPlace.width()),
            round(recPlace.height()),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )
    return objSmall
