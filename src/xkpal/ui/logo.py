"""The one place every logo in the app comes from, so that there is never an empty spot.

It is the logo saved from the website, or else the clan's own, which the app paints itself: a blue
arrow and a red K on dark blue. So it is sharp in every size, and no file of it can go missing.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPixmap, QPolygonF

from ..core import logo, webpicture

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
# The logo is drawn on a square of 512. Each part is its corners, with its color at the top and at the bottom.
SQUARE = 512
NIGHT = ("#232B66", "#0A0E27")
ARROW = ((136, 120), (216, 205), (216, 307), (136, 392), (65, 392), (193, 256), (65, 120))
LETTER = ((283, 120), (230, 120), (230, 392), (283, 392), (283, 295), (374, 392), (447, 392), (319, 256), (447, 120))
LETTER += ((374, 120), (283, 217))
PARTS = ((ARROW, "#62C4FF", "#1583F0"), (LETTER, "#FF6F61", "#E51E33"))

_pthSaved: Path | None = None


def use(pthRoot: Path, pthBrand: Path | None = None) -> None:
    """Uses the logo of a business, or the one saved in this folder, if there is a good one, for everything from now on."""
    global _pthSaved
    pthLogo = pthBrand or pthRoot / logo.NAME
    _pthSaved = pthLogo if webpicture.usable(pthLogo) and not empty(QImage(str(pthLogo))) else None
    _drawn.cache_clear()


def empty(imgPicture: QImage) -> bool:
    """Says if a picture shows nothing: it could not be read, is see-through, or has one single color."""
    if imgPicture.isNull():
        return True
    imgSmall = imgPicture.convertToFormat(QImage.Format.Format_ARGB32).scaled(16, 16)
    setColors = {imgSmall.pixel(intLeft, intTop) for intLeft in range(16) for intTop in range(16)}
    return len(setColors) < 2 or all(intColor >> 24 < 16 for intColor in setColors)


def _shade(strTop: str, strBottom: str, dblFrom: float, dblTo: float) -> QLinearGradient:
    """A color that turns into another one on the way down."""
    brsShade = QLinearGradient(0, dblFrom, 0, dblTo)
    brsShade.setColorAt(0, QColor(strTop))
    brsShade.setColorAt(1, QColor(strBottom))
    return brsShade


def painted(intSize: int) -> QImage:
    """The clan's own logo: a blue arrow and a red K on dark blue."""
    imgPicture = QImage(intSize, intSize, QImage.Format.Format_ARGB32_Premultiplied)
    imgPicture.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(imgPicture)
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.scale(intSize / SQUARE, intSize / SQUARE)
    pntCanvas.setBrush(_shade(*NIGHT, 0, SQUARE))
    pntCanvas.drawRoundedRect(QRectF(0, 0, SQUARE, SQUARE), SQUARE * 0.22, SQUARE * 0.22)
    for lstCorners, strTop, strBottom in PARTS:
        pntCanvas.setBrush(_shade(strTop, strBottom, 120, 392))
        pntCanvas.drawPolygon(QPolygonF([QPointF(*tupAt) for tupAt in lstCorners]))
    pntCanvas.end()
    return imgPicture


@lru_cache(maxsize=32)
def _drawn(intSize: int) -> QImage:
    """The logo in one size in real screen dots, kept so that it is made only once."""
    imgSaved = QImage(str(_pthSaved)) if _pthSaved is not None else QImage()
    if empty(imgSaved):
        return painted(intSize)
    return imgSaved.scaled(intSize, intSize, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def picture(intSize: int, dblRatio: float = 1.0) -> QPixmap:
    """The logo for inside the window, sharp in every size."""
    pixPicture = QPixmap.fromImage(_drawn(round(intSize * dblRatio)))
    pixPicture.setDevicePixelRatio(dblRatio)
    return pixPicture


def icon() -> QIcon:
    """The logo for the window, the taskbar and next to the clock."""
    icoApp = QIcon()
    for intSize in SIZES:
        icoApp.addPixmap(QPixmap.fromImage(_drawn(intSize)))
    return icoApp


def write_icon(pthFile: Path) -> bool:
    """Writes the logo as an icon file, for shortcuts and the taskbar."""
    return _drawn(256).save(str(pthFile))
