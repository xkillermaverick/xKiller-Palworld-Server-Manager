"""Paints the marks of the save editor: round badges, icons and stars. What each one looks like is in core/worlds/marks.py."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen

from ...core.worlds.marks import (
    ALPHA,
    AWAKE,
    FEMALE,
    ILL,
    ITEMS,
    LUCKY,
    MALE,
    NEUTRAL,
    ODD,
    OTHER_ITEM,
    RARE,
    WORK,
    Mark,
    elements,
    rarity,
)
from .. import theme

# One plain list. Names in a shorter form are taken for unused, and then the imports above are removed.
__all__ = [
    "ALPHA",
    "AWAKE",
    "FEMALE",
    "ILL",
    "ITEMS",
    "LUCKY",
    "MALE",
    "NEUTRAL",
    "ODD",
    "OTHER_ITEM",
    "RARE",
    "WORK",
    "Mark",
    "elements",
    "glyph",
    "ground",
    "orb",
    "rarity",
    "star",
]


def ground(recSpot: QRectF, lstMarks: list[Mark]) -> QLinearGradient:
    """A gradient from the first element to the second. With only one it gets a little darker."""
    brsFill = QLinearGradient(recSpot.topLeft(), recSpot.bottomRight())
    clrFirst = theme.color(lstMarks[0].strShade)
    clrLast = theme.color(lstMarks[-1].strShade) if len(lstMarks) > 1 else clrFirst.darker(128)
    brsFill.setColorAt(0, clrFirst.darker(104))
    brsFill.setColorAt(1, clrLast.darker(112))
    return brsFill


def orb(pntCanvas: QPainter, recSpot: QRectF, lstMarks: list[Mark]) -> None:
    """A round badge in the colors of the elements, with the icon of the first one."""
    pntCanvas.save()
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(QPen(QColor(255, 255, 255, 46), 1))
    pntCanvas.setBrush(ground(recSpot, lstMarks))
    pntCanvas.drawEllipse(recSpot.adjusted(0.5, 0.5, -0.5, -0.5))
    glyph(pntCanvas, recSpot.center(), lstMarks[0].strIcon, "#FFFFFF", round(recSpot.width() * 0.5))
    pntCanvas.restore()


def glyph(pntCanvas: QPainter, posMiddle: QPointF, strIcon: str, strShade: str, intSize: int) -> None:
    """An icon around a point, always on whole pixels so it stays sharp."""
    pixIcon = theme.icon(strIcon, strShade, intSize, pntCanvas.device().devicePixelRatioF())
    pntCanvas.drawPixmap(round(posMiddle.x() - intSize / 2), round(posMiddle.y() - intSize / 2), pixIcon)


def star(pntCanvas: QPainter, posMiddle: QPointF, dblSize: float, strShade: str) -> None:
    """A small filled star."""
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(theme.color(strShade))
    pntCanvas.drawPolygon(
        [QPointF(posMiddle.x() + dblX * dblSize / 2, posMiddle.y() + dblY * dblSize / 2) for dblX, dblY in _STAR]
    )


# The ten corners of a star, from the top and with the clock.
_STAR = (
    *((0.0, -1.0), (0.29, -0.4), (0.95, -0.31), (0.48, 0.15), (0.59, 0.81)),
    *((0.0, 0.5), (-0.59, 0.81), (-0.48, 0.15), (-0.95, -0.31), (-0.29, -0.4)),
)
