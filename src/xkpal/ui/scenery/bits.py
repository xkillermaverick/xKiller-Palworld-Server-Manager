"""What flies through a landscape: snow, rain, sparks, dust, fireflies, and stars that twinkle or fall.

Where each one is follows from the time alone. So nothing has to be remembered, and it goes on where it was after a rest.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient


def share(intIndex: int, dblStep: float) -> float:
    """A number from 0 to 1 that looks like chance but is always the same for the same one."""
    return (intIndex * dblStep) % 1


def _dot(pntCanvas: QPainter, posAt: QPointF, dblSize: float, clrShade: QColor) -> None:
    """One round dot."""
    pntCanvas.setBrush(clrShade)
    pntCanvas.drawEllipse(posAt, dblSize, dblSize)


def snow(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """Flakes that fall slowly and sway."""
    for intIndex in range(round(min(90, recArea.width() / 14))):
        dblSize = 0.8 + 1.5 * share(intIndex, 0.618)
        dblDown = share(intIndex, 0.7548) + dblTime * (0.03 + 0.03 * share(intIndex, 0.569))
        dblAcross = share(intIndex, 0.3819) * recArea.width() + math.sin(dblTime * 0.7 + intIndex) * 12
        posAt = QPointF(recArea.left() + dblAcross, recArea.top() + dblDown % 1 * recArea.height())
        _dot(pntCanvas, posAt, dblSize, QColor(255, 255, 255, round(90 + 60 * dblSize)))


def rain(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """Thin slanted lines."""
    pntCanvas.setPen(QPen(QColor(200, 214, 230, 70), 1))
    for intIndex in range(round(min(110, recArea.width() / 11))):
        dblDown = (share(intIndex, 0.7548) + dblTime * (1.1 + 0.5 * share(intIndex, 0.569))) % 1
        dblAcross = share(intIndex, 0.618) * (recArea.width() + 60) - dblDown * 30
        posAt = QPointF(recArea.left() + dblAcross, recArea.top() + dblDown * recArea.height())
        pntCanvas.drawLine(posAt, posAt + QPointF(-2.4, 13))
    pntCanvas.setPen(Qt.PenStyle.NoPen)


def sparks(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """Glowing specks that rise and go out."""
    for intIndex in range(round(min(46, recArea.width() / 22))):
        dblUp = (share(intIndex, 0.7548) + dblTime * (0.05 + 0.06 * share(intIndex, 0.569))) % 1
        dblAcross = share(intIndex, 0.618) * recArea.width() + math.sin(dblTime * 0.9 + intIndex * 2) * 16
        posAt = QPointF(recArea.left() + dblAcross, recArea.bottom() - dblUp * recArea.height())
        _dot(pntCanvas, posAt, 0.8 + share(intIndex, 0.445), QColor(255, 150, 70, round(220 * (1 - dblUp) ** 1.4)))


def dust(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """Sand that the wind carries along near the ground."""
    for intIndex in range(round(min(70, recArea.width() / 16))):
        dblAcross = (share(intIndex, 0.618) + dblTime * (0.02 + 0.05 * share(intIndex, 0.569))) % 1
        dblDown = 0.45 + 0.55 * share(intIndex, 0.7548) + 0.02 * math.sin(dblTime * 1.2 + intIndex)
        posAt = QPointF(recArea.left() + dblAcross * recArea.width(), recArea.top() + dblDown * recArea.height())
        intStrong = round(130 * math.sin(math.pi * dblAcross))
        _dot(pntCanvas, posAt, 0.7 + 0.8 * share(intIndex, 0.445), QColor(255, 226, 180, intStrong))


def fireflies(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """Small lights that wander over the grass and blink."""
    for intIndex in range(round(min(26, recArea.width() / 48))):
        dblAcross = share(intIndex, 0.618) * recArea.width() + 26 * math.sin(dblTime * 0.31 + intIndex * 1.7)
        dblDown = 0.58 + 0.36 * share(intIndex, 0.7548) + 0.03 * math.sin(dblTime * 0.53 + intIndex)
        posAt = QPointF(recArea.left() + dblAcross, recArea.top() + dblDown * recArea.height())
        dblGlow = max(0.0, math.sin(dblTime * 0.9 + intIndex * 2.4))
        brsHalo = QRadialGradient(posAt, 7)
        brsHalo.setColorAt(0, QColor(226, 255, 150, round(120 * dblGlow)))
        brsHalo.setColorAt(1, QColor(226, 255, 150, 0))
        pntCanvas.setBrush(brsHalo)
        pntCanvas.drawEllipse(posAt, 7, 7)
        _dot(pntCanvas, posAt, 1.3, QColor(240, 255, 200, round(230 * dblGlow)))


def twinkle(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """A few bright stars that change, on top of the many that do not."""
    for intIndex in range(22):
        posAt = QPointF(
            recArea.left() + share(intIndex, 0.7236) * recArea.width(),
            recArea.top() + share(intIndex, 0.4142) ** 1.4 * recArea.height() * 0.6,
        )
        dblGlow = 0.5 + 0.5 * math.sin(dblTime * (0.7 + share(intIndex, 0.569)) + intIndex * 2.1)
        _dot(pntCanvas, posAt, 1.0 + 0.5 * dblGlow, QColor(255, 255, 255, round(40 + 190 * dblGlow)))


def falling_star(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """One falling star every eleven seconds, each time somewhere else."""
    intTurn, dblWay = int(dblTime // 11), dblTime % 11 / 0.9
    if dblWay >= 1:
        return
    posFrom = QPointF(
        recArea.left() + (0.25 + 0.65 * share(intTurn, 0.618)) * recArea.width(),
        recArea.top() + (0.05 + 0.3 * share(intTurn, 0.7548)) * recArea.height(),
    )
    posHead = posFrom + QPointF(-150, 62) * dblWay
    posTail = posHead + QPointF(46, -19)
    brsTrail = QLinearGradient(posHead, posTail)
    brsTrail.setColorAt(0, QColor(255, 255, 255, round(230 * math.sin(math.pi * dblWay))))
    brsTrail.setColorAt(1, QColor(255, 255, 255, 0))
    pntCanvas.setPen(QPen(brsTrail, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    pntCanvas.drawLine(posHead, posTail)
    pntCanvas.setPen(Qt.PenStyle.NoPen)


def glints(pntCanvas: QPainter, recArea: QRectF, dblTime: float) -> None:
    """The light of the sun or the moon, broken by small waves."""
    for intIndex in range(44):
        dblDown = share(intIndex, 0.7548) ** 1.3
        dblReach = recArea.width() * (0.12 + 0.5 * dblDown)
        dblAcross = (share(intIndex, 0.618) - 0.5) * dblReach + 3 * math.sin(dblTime + intIndex)
        dblGlow = max(0.0, math.sin(dblTime * 1.5 + intIndex * 2.7)) * (1 - 0.6 * dblDown)
        dblWide = 3 + 9 * dblDown
        pntCanvas.setBrush(QColor(255, 246, 220, round(190 * dblGlow)))
        dblY = recArea.top() + dblDown * recArea.height()
        pntCanvas.drawRoundedRect(QRectF(recArea.center().x() + dblAcross - dblWide / 2, dblY, dblWide, 1.6), 0.8, 0.8)


ALL = {
    "snow": snow,
    "rain": rain,
    "sparks": sparks,
    "dust": dust,
    "fireflies": fireflies,
    "twinkle": twinkle,
    "falling_star": falling_star,
    "glints": glints,
}
