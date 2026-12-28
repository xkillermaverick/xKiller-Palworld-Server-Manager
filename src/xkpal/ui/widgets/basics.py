"""Words, buttons and small pictures, and the ground everything else is painted on."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QRectF,
    Qt,
)
from PySide6.QtGui import (
    QImage,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from ...core.language import shown
from .. import theme
from ..flow import Flow

Index = QModelIndex | QPersistentModelIndex
# Room around each row of a panel: left, top, right, bottom.
EDGE = (16, 10, 16, 10)
# The room between two things that stand beside or above each other, and between them and the edge of the window.
GAP = 12


def label(strText: str = "", strRole: str = "", *, blnWrap: bool = True) -> QLabel:
    """Makes a text. The role decides how it looks."""
    lblItem = QLabel(shown(strText))
    # Names and messages from elsewhere are only ever shown as text, never as a page with links and pictures.
    lblItem.setTextFormat(Qt.TextFormat.PlainText)
    if strRole:
        lblItem.setProperty("role", strRole)
    lblItem.setWordWrap(blnWrap)
    if blnWrap:
        lblItem.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lblItem.setMinimumWidth(40)
    return lblItem


def set_role(wgtItem: QWidget, strRole: str) -> None:
    """Change a label's look. Skipped when nothing changed, because restyling is slow."""
    if wgtItem.property("role") != strRole:
        wgtItem.setProperty("role", strRole)
        wgtItem.style().unpolish(wgtItem)
        wgtItem.style().polish(wgtItem)


def button(strText: str, fncAction: Callable[[], object] | None = None, strKind: str = "") -> QPushButton:
    """Makes a button. The kind decides how it looks."""
    btnItem = QPushButton(shown(strText))
    if strKind:
        btnItem.setProperty("kind", strKind)
    btnItem.setCursor(Qt.CursorShape.PointingHandCursor)
    if fncAction is not None:
        btnItem.clicked.connect(lambda: fncAction())
    return btnItem


def row(*varItems: QWidget | int, intSpacing: int = 8) -> QLayout:
    """Widgets side by side. A number adds that much stretch. Buttons from the left go on in a second line without room."""
    if len(varItems) > 2 and varItems[-1] == 1 and all(isinstance(varItem, QPushButton) for varItem in varItems[:-1]):
        layWrapped = Flow(None, intSpacing)
        for btnItem in varItems[:-1]:
            layWrapped.addWidget(btnItem)
        return layWrapped
    layMain = QHBoxLayout()
    layMain.setSpacing(intSpacing)
    for varItem in varItems:
        if isinstance(varItem, int):
            layMain.addStretch(varItem)
        else:
            layMain.addWidget(varItem)
    return layMain


def corner(intHigh: int = 0) -> float:
    """How round a card is in the look of now. A flat one is never rounder than half of its height."""
    return float(min(theme.objSkin.intCards, intHigh / 2 if intHigh else 99))


def paint_card(wgtContent: QWidget, dblCorner: float | None = None, strShade: str = "panel") -> QPainter:
    """The rounded card that everything sits on. The painter is given back for what goes on top."""
    pntCanvas = QPainter(wgtContent)
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(QPen(theme.color("hair"), 1))
    intSee = theme.objSkin.intSeeSide if strShade == "side" else theme.objSkin.intSeeCards
    pntCanvas.setBrush(theme.see(strShade, intSee))
    dblRound = corner(wgtContent.height()) if dblCorner is None else dblCorner
    pntCanvas.drawRoundedRect(QRectF(wgtContent.rect()).adjusted(0.5, 0.5, -0.5, -0.5), dblRound, dblRound)
    return pntCanvas


class Broad(QWidget):
    """Something that has its own room at the sides, so a card gives it none."""

    # The room left, above, right and below it in a card, where that is not the same as for every other row.
    tupEdge: tuple[int, int, int, int] | None = None


def clear(layMain: Any) -> None:
    """Takes everything out of a layout and deletes it."""
    while layMain.count():
        varItem = layMain.takeAt(0)
        if (wgtContent := varItem.widget()) is not None:
            wgtContent.setParent(None)
            wgtContent.deleteLater()
        elif (varInner := varItem.layout()) is not None:
            clear(varInner)


class Icon(QLabel):
    """A small drawing that follows the theme. Screen readers skip it, because the words beside it say the same."""

    def __init__(self, strName: str, strShade: str = "soft", intSize: int = 20) -> None:
        """One icon in one color."""
        super().__init__()
        self._strName, self._strShade, self._intSize = strName, strShade, intSize
        self.setFixedSize(intSize, intSize)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the icon."""
        QPainter(self).drawPixmap(0, 0, theme.icon(self._strName, self._strShade, self._intSize, self.devicePixelRatioF()))


class Mark(QWidget):
    """The picture in front of a row that can be on or off. It takes on the accent while that is on."""

    def __init__(self, strName: str, blnOn: bool = False, intSize: int = 28) -> None:
        """One picture, in the middle of a square, so the words of all rows begin at the same place."""
        super().__init__()
        self._strName, self._blnOn = strName, blnOn
        self.setFixedSize(intSize, intSize)

    def light(self, blnOn: bool) -> None:
        """Shows whether the part behind it is on."""
        if blnOn != self._blnOn:
            self._blnOn = blnOn
            self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the picture."""
        intEdge = (self.width() - 22) // 2
        shpIcon = theme.icon(self._strName, "ink" if self._blnOn else "soft", 22, self.devicePixelRatioF())
        QPainter(self).drawPixmap(intEdge, intEdge, shpIcon)


class Tile(QWidget):
    """A white icon on a colored square, as in the Mac's settings. Only for finding things by eye."""

    def __init__(self, strName: str, strShade: str, intSize: int = 28) -> None:
        """A white icon on a colored square."""
        super().__init__()
        self._strName, self._strShade = strName, strShade
        self._imgPicture = QImage()
        self.setFixedSize(intSize, intSize)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the square and the icon, or the picture in their place."""
        if not self._imgPicture.isNull():
            pntCanvas = QPainter(self)
            pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            pntCanvas.drawImage(QRectF(self.rect()), self._imgPicture)
            return
        theme.draw_tile(QPainter(self), QRectF(self.rect()), self._strName, self._strShade)

    def show_as(self, strName: str, strShade: str) -> None:
        """Shows another icon."""
        self._strName, self._strShade, self._imgPicture = strName, strShade, QImage()
        self.update()

    def show_picture(self, imgPicture: QImage) -> None:
        """Shows a picture in place of the square and its icon."""
        intSide = round(self.width() * self.devicePixelRatioF())
        self._imgPicture = imgPicture.scaled(
            intSide, intSide, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.update()
