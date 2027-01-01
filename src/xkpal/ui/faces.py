"""Round badges with the first letters of a player's name, always in the same color for the same player."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPaintEvent, QPixmap
from PySide6.QtWidgets import QWidget

from ..core import colors
from . import theme

SHADES = ("blue", "purple", "pink", "orange", "teal", "indigo", "green", "red")


def letters(strName: str) -> str:
    """The first letters of the first two words, or the first two letters of a single one."""
    lstParts = strName.split()
    return (lstParts[0][:1] + lstParts[1][:1] if len(lstParts) > 1 else strName.strip()[:2]).upper()


def paint(pntCanvas: QPainter, recSpot: QRectF, strName: str, strUserId: str) -> None:
    """Paints one badge."""
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    # The darker of the two system colors, so the white letters are easy to read.
    strShade = SHADES[sum(strUserId.encode()) % len(SHADES)]
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(QColor(colors.SYSTEM[strShade][0]).darker(135))
    pntCanvas.drawEllipse(recSpot)
    pntCanvas.setPen(QColor("#FFFFFF"))
    pntCanvas.setFont(theme.body_font(recSpot.height() * 0.38, QFont.Weight.Bold))
    pntCanvas.drawText(recSpot, Qt.AlignmentFlag.AlignCenter, letters(strName))


@lru_cache(maxsize=256)
def picture(strName: str, strUserId: str, intSize: int, dblScale: float) -> QPixmap:
    """The same badge as a picture, for a table. The last ones are kept, because a table asks for them all the time."""
    pixFace = QPixmap(round(intSize * dblScale), round(intSize * dblScale))
    pixFace.setDevicePixelRatio(dblScale)
    pixFace.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(pixFace)
    paint(pntCanvas, QRectF(0, 0, intSize, intSize), strName, strUserId)
    pntCanvas.end()
    return pixFace


class Face(QWidget):
    """The badge beside a name."""

    def __init__(self, strName: str = "", strUserId: str = "", intSize: int = 32) -> None:
        """Remembers whose badge it is."""
        super().__init__()
        self._strName, self._strUserId = strName, strUserId
        self._imgPicture = QImage()
        self.setFixedSize(intSize, intSize)

    def show_player(self, strName: str, strUserId: str) -> None:
        """Shows the badge of another player."""
        self._strName, self._strUserId = strName, strUserId
        self.update()

    def show_picture(self, imgPicture: QImage) -> None:
        """Shows a picture in place of the letters. An empty one brings them back."""
        self._imgPicture = imgPicture
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the badge, or the picture as a circle."""
        pntCanvas, recAll = QPainter(self), QRectF(self.rect())
        if self._imgPicture.isNull():
            paint(pntCanvas, recAll, self._strName, self._strUserId)
            return
        pntCanvas.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        shpRound = QPainterPath()
        shpRound.addEllipse(recAll)
        pntCanvas.setClipPath(shpRound)
        pntCanvas.drawImage(recAll, self._imgPicture)
