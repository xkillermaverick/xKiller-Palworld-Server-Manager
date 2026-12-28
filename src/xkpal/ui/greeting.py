"""The picture of a message to everybody: in the notifications, at the bottom of the window and beside the clock."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap, Qt

from ..core import greetings
from . import theme
from .widgets import Tile

# For a message without a picture of its own, or with one that is gone.
PLAIN = ("megaphone", "blue")


def _parts(strPicture: str, pthRoot: Path) -> tuple[QImage, tuple[str, str]]:
    """The website's picture, or no picture and the icon to show instead."""
    if greetings.rgxPicture.fullmatch(strPicture):
        return QImage(str(greetings.picture(pthRoot, strPicture))), PLAIN
    strIcon, _, strShade = strPicture.partition(":")
    return QImage(), (strIcon, strShade) if strShade else PLAIN


def show_on(wgtTile: Tile, strPicture: str, pthRoot: Path) -> Tile:
    """Puts the picture of a message on a tile."""
    imgPicture, tupIcon = _parts(strPicture, pthRoot)
    wgtTile.show_as(*tupIcon)
    if not imgPicture.isNull():
        wgtTile.show_picture(imgPicture)
    return wgtTile


def icon(strPicture: str, pthRoot: Path) -> QIcon:
    """The same picture for the message beside the clock."""
    imgPicture, tupIcon = _parts(strPicture, pthRoot)
    if not imgPicture.isNull():
        return QIcon(QPixmap.fromImage(imgPicture))
    pixDrawn = QPixmap(128, 128)
    pixDrawn.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(pixDrawn)
    theme.draw_tile(pntCanvas, QRectF(pixDrawn.rect()), *tupIcon)
    pntCanvas.end()
    return QIcon(pixDrawn)
