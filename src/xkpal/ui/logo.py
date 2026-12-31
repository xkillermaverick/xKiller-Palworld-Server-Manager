"""The one place every logo in the app comes from, so that there is never an empty spot.

It tries the logo saved from the website, then the ones that come with the app. If even those are
gone, it paints the letters itself.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QImageReader, QPainter, QPixmap

from ..core import logo, webpicture
from ..core.language import shown
from ..core.paths import asset

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
RED = "#A30B12"
# Up to this size the plain letters are used. The full crest has too much detail to be small.
PLAIN = 64

_pthSaved: Path | None = None


def use(pthRoot: Path) -> None:
    """Uses the logo saved in this folder, if there is a good one, for everything from now on."""
    global _pthSaved
    pthLogo = pthRoot / logo.NAME
    _pthSaved = pthLogo if webpicture.usable(pthLogo) and not empty(QImage(str(pthLogo))) else None
    _drawn.cache_clear()


def empty(imgPicture: QImage) -> bool:
    """Says if a picture shows nothing: it could not be read, is see-through, or has one single color."""
    if imgPicture.isNull():
        return True
    imgSmall = imgPicture.convertToFormat(QImage.Format.Format_ARGB32).scaled(16, 16)
    setColors = {imgSmall.pixel(intLeft, intTop) for intLeft in range(16) for intTop in range(16)}
    return len(setColors) < 2 or all(intColor >> 24 < 16 for intColor in setColors)


def _built_in(intSize: int) -> QImage:
    """The app's own logo in the size that looks best."""
    objReader = QImageReader(str(asset("images", "app.ico")))
    lstFound = []
    for intIndex in range(objReader.imageCount()):
        objReader.jumpToImage(intIndex)
        lstFound.append(objReader.read())
    lstFitting = [imgItem for imgItem in lstFound if imgItem.width() >= intSize and not empty(imgItem)]
    if lstFitting:
        return min(lstFitting, key=QImage.width)
    imgPlain = QImage(str(asset("images", "mark.png")))
    return imgPlain if not empty(imgPlain) else _painted(intSize)


def _painted(intSize: int) -> QImage:
    """The clan's letters on red. This works even when every picture is missing."""
    imgPicture = QImage(intSize, intSize, QImage.Format.Format_ARGB32_Premultiplied)
    imgPicture.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(imgPicture)
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(QColor(RED))
    recAll = QRectF(0, 0, intSize, intSize)
    pntCanvas.drawRoundedRect(recAll, intSize * 0.18, intSize * 0.18)
    fntLetters = QFont()
    fntLetters.setPixelSize(max(8, round(intSize * 0.56)))
    fntLetters.setBold(True)
    pntCanvas.setFont(fntLetters)
    pntCanvas.setPen(QColor("white"))
    pntCanvas.drawText(recAll, Qt.AlignmentFlag.AlignCenter, shown("xK"))
    pntCanvas.end()
    return imgPicture


@lru_cache(maxsize=32)
def _drawn(intSize: int, blnCrest: bool) -> QImage:
    """The logo in one size in real screen dots, kept so that it is made only once."""
    imgSource = QImage(str(_pthSaved)) if _pthSaved is not None else QImage()
    if imgSource.isNull() and blnCrest:
        imgSource = QImage(str(asset("images", "crest.png")))
    if empty(imgSource):
        imgSource = _built_in(intSize)
    return imgSource.scaled(intSize, intSize, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def picture(intSize: int, dblRatio: float = 1.0, *, blnCrest: bool = False) -> QPixmap:
    """The logo for inside the window. ``crest`` asks for the full picture instead of the plain letters."""
    pixPicture = QPixmap.fromImage(_drawn(round(intSize * dblRatio), blnCrest))
    pixPicture.setDevicePixelRatio(dblRatio)
    return pixPicture


def plain(intSize: int, dblRatio: float = 1.0) -> QPixmap:
    """The saved logo, else the letters on red, sharp in every size."""
    intDots = round(intSize * dblRatio)
    pixPicture = QPixmap.fromImage(_drawn(intDots, False) if _pthSaved is not None else _painted(intDots))
    pixPicture.setDevicePixelRatio(dblRatio)
    return pixPicture


def icon() -> QIcon:
    """The logo for the window, the taskbar and next to the clock."""
    icoApp = QIcon()
    for intSize in SIZES:
        icoApp.addPixmap(QPixmap.fromImage(_drawn(intSize, False)))
    return icoApp


def write_icon(pthFile: Path) -> bool:
    """Writes the logo as an icon file, for shortcuts and the taskbar."""
    return _drawn(256, False).save(str(pthFile))
