"""The cards of the dashboard: where each one stands, and moving, hiding and adding them.

A wide card has a line of its own. The others stand in two columns, or in one when the window is narrow. The last card of
a column fills it, so there is never a hole at the bottom.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

from ..core.language import shown
from . import theme
from .focus import framed
from .widgets import GAP, corner


@dataclass(slots=True)
class Tile:
    """One card that can stand on the board."""

    strId: str
    strName: str
    wgtCard: QWidget
    blnWide: bool = False


class Cover(QWidget):
    """Lies over a card while the board is being arranged. It can be dragged, and has the buttons for the keyboard."""

    sigMoved = Signal(str, int)
    sigDragged = Signal(str, QPoint)
    sigAway = Signal(str)

    def __init__(self, objTile: Tile) -> None:
        """Covers a card, so that nothing on it can be pressed by mistake."""
        super().__init__(objTile.wgtCard)
        self._strId, self._strName = objTile.strId, shown(objTile.strName)
        self._blnHeld = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(self._strName)
        self.setAccessibleDescription(shown("Move it with the arrow keys."))
        layRow = QHBoxLayout(self)
        layRow.setContentsMargins(10, 10, 10, 10)
        layRow.setSpacing(6)
        layRow.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        for strIcon, strWords, fncDo in (
            ("arrow-up", "Move up", lambda: self.sigMoved.emit(self._strId, -1)),
            ("arrow-down", "Move down", lambda: self.sigMoved.emit(self._strId, 1)),
            ("x", "Hide", lambda: self.sigAway.emit(self._strId)),
        ):
            btnItem = QToolButton()
            btnItem.setIcon(theme.icon(strIcon, "button_text", 16, self.devicePixelRatioF()))
            btnItem.setToolTip(shown(strWords))
            btnItem.setAccessibleName(f"{shown(strWords)}: {self._strName}")
            btnItem.setCursor(Qt.CursorShape.PointingHandCursor)
            btnItem.setProperty("kind", "small")
            btnItem.clicked.connect(fncDo)
            layRow.addWidget(btnItem)

    def fit(self) -> None:
        """Lies over the whole card."""
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()

    def mousePressEvent(self, _evtQt: Any) -> None:
        """Takes hold of the card."""
        self._blnHeld = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()

    def mouseMoveEvent(self, evtQt: Any) -> None:
        """Carries the card along."""
        if self._blnHeld:
            self.sigDragged.emit(self._strId, evtQt.globalPosition().toPoint())

    def mouseReleaseEvent(self, _evtQt: Any) -> None:
        """Lets go of the card."""
        self._blnHeld = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def keyPressEvent(self, evtQt: QKeyEvent) -> None:
        """Moves the card with the arrow keys and hides it with Delete."""
        dicSteps = {Qt.Key.Key_Up: -1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: 1, Qt.Key.Key_Right: 1}
        if evtQt.key() in dicSteps:
            self.sigMoved.emit(self._strId, dicSteps[Qt.Key(evtQt.key())])
        elif evtQt.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.sigAway.emit(self._strId)
        else:
            super().keyPressEvent(evtQt)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Dims the card a little and writes its name on it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setBrush(theme.color("panel", 215))
        blnMarked = self._blnHeld or framed(self)
        pntCanvas.setPen(QPen(theme.color("ink" if blnMarked else "line"), 2 if blnMarked else 1))
        dblCorner = corner(self.height())
        pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), dblCorner, dblCorner)
        pntCanvas.drawPixmap(16, 16, theme.icon("grip-vertical", "soft", 18, self.devicePixelRatioF()))
        pntCanvas.setFont(theme.display_font(16, theme.QFont.Weight.DemiBold))
        pntCanvas.setPen(theme.color("title"))
        recWords = QRectF(42, 10, max(0, self.width() - 190), 30)
        pntCanvas.drawText(recWords, Qt.AlignmentFlag.AlignVCenter, self._strName)


class Board(QWidget):
    """Puts the cards in their places."""

    # The width from which there are two columns.
    TWO = 740

    def __init__(self, dicTiles: Mapping[str, Tile], fncChanged: Callable[[list[str], str], None]) -> None:
        """Takes the cards. `fncChanged` gets the new order, and the card that was hidden if one was."""
        super().__init__()
        self._dicTiles, self._fncChanged = dicTiles, fncChanged
        self._lstOrder: list[str] = []
        self._dicCovers: dict[str, Cover] = {}
        for objTile in dicTiles.values():
            objTile.wgtCard.setParent(self)
            objTile.wgtCard.hide()

    @property
    def arranging(self) -> bool:
        """Says if the cards can be moved now."""
        return bool(self._dicCovers)

    def show_order(self, lstOrder: Sequence[str]) -> None:
        """Shows these cards in this order."""
        self._lstOrder = [strId for strId in lstOrder if strId in self._dicTiles]
        self._lay_out()

    def arrange(self, blnOn: bool) -> None:
        """Starts or ends moving the cards."""
        for wgtCover in self._dicCovers.values():
            wgtCover.hide()
            wgtCover.deleteLater()
        self._dicCovers.clear()
        if blnOn:
            for strId, objTile in self._dicTiles.items():
                wgtCover = self._dicCovers[strId] = Cover(objTile)
                wgtCover.sigMoved.connect(self._step)
                wgtCover.sigDragged.connect(self._drag)
                wgtCover.sigAway.connect(self._hide)
        self._cover()

    def resizeEvent(self, evtQt: Any) -> None:
        """Changes between one column and two."""
        super().resizeEvent(evtQt)
        self._lay_out()

    def event(self, evtQt: QEvent) -> bool:
        """A card says that it needs more or less room."""
        blnDone = super().event(evtQt)
        if evtQt.type() == QEvent.Type.LayoutRequest:
            self._lay_out()
        return blnDone

    def _cover(self) -> None:
        """Keeps the covers as large as their cards."""
        for wgtCover in self._dicCovers.values():
            wgtCover.fit()

    def _lay_out(self) -> None:
        """Puts every card in its place, and is as high as all of them need."""
        for strId, objTile in self._dicTiles.items():
            objTile.wgtCard.setVisible(strId in self._lstOrder)
        intDown = 0
        lstWaiting: list[QWidget] = []
        for strId in self._lstOrder:
            objTile = self._dicTiles[strId]
            if not objTile.blnWide:
                lstWaiting.append(objTile.wgtCard)
                continue
            intDown = self._columns(lstWaiting, intDown)
            lstWaiting = []
            intDown = self._stack([objTile.wgtCard], 0, intDown, self.width())
        self.setFixedHeight(max(0, self._columns(lstWaiting, intDown) - GAP))
        self._cover()

    @staticmethod
    def _high(wgtCard: QWidget, intWide: int) -> int:
        """How high a card has to be in this width."""
        intWanted = wgtCard.heightForWidth(intWide) if wgtCard.hasHeightForWidth() else wgtCard.sizeHint().height()
        return max(intWanted, wgtCard.minimumSizeHint().height())

    def _stack(self, lstCards: Sequence[QWidget], intLeft: int, intDown: int, intWide: int, intEnd: int = 0) -> int:
        """Puts cards under each other. The last one reaches down to `intEnd`. Gives where the next one can begin."""
        for wgtCard in lstCards:
            intHigh = self._high(wgtCard, intWide)
            if wgtCard is lstCards[-1]:
                intHigh = max(intHigh, intEnd - GAP - intDown)
            wgtCard.setGeometry(intLeft, intDown, intWide, intHigh)
            intDown += intHigh + GAP
        return intDown

    def _columns(self, lstCards: Sequence[QWidget], intDown: int) -> int:
        """Puts cards beside each other, the next one always into the shorter column."""
        if self.width() < self.TWO or len(lstCards) < 2:
            return self._stack(lstCards, 0, intDown, self.width())
        intWide = (self.width() - GAP) // 2
        lstColumns: list[list[QWidget]] = [[], []]
        lstEnds = [intDown, intDown]
        for wgtCard in lstCards:
            intShorter = 0 if lstEnds[0] <= lstEnds[1] else 1
            lstColumns[intShorter].append(wgtCard)
            lstEnds[intShorter] += self._high(wgtCard, intWide) + GAP
        for intColumn, lstColumn in enumerate(lstColumns):
            intLeft = intColumn * (self.width() - intWide)
            self._stack(lstColumn, intLeft, intDown, intWide, max(lstEnds))
        return max(lstEnds)

    # Moving

    def _change(self, lstOrder: list[str], strAway: str = "") -> None:
        """Shows a new order and has it kept."""
        self.show_order([strId for strId in lstOrder if strId != strAway])
        self._fncChanged(lstOrder, strAway)

    def _step(self, strId: str, intStep: int) -> None:
        """Moves a card one place."""
        intAt = self._lstOrder.index(strId)
        intTo = min(max(0, intAt + intStep), len(self._lstOrder) - 1)
        if intTo != intAt:
            lstOrder = list(self._lstOrder)
            lstOrder.insert(intTo, lstOrder.pop(intAt))
            self._change(lstOrder)
            self._dicCovers[strId].setFocus()

    def _drag(self, strId: str, posAt: QPoint) -> None:
        """Puts the card that is held in the place of the one under the mouse."""
        for strOther in self._lstOrder:
            wgtCard = self._dicTiles[strOther].wgtCard
            recCard = QRect(wgtCard.mapToGlobal(QPoint(0, 0)), wgtCard.size())
            if strOther == strId or not recCard.contains(posAt):
                continue
            intFrom, intTo = self._lstOrder.index(strId), self._lstOrder.index(strOther)
            # Only past the middle, or a small card would jump back and forth over a large one.
            dblInto = posAt.y() - recCard.center().y()
            blnBeside = wgtCard.y() == self._dicTiles[strId].wgtCard.y()
            if blnBeside or (dblInto > 0) == (intTo > intFrom):
                lstOrder = list(self._lstOrder)
                lstOrder.insert(intTo, lstOrder.pop(intFrom))
                self._change(lstOrder)
            return

    def _hide(self, strId: str) -> None:
        """Puts a card away."""
        self._change(list(self._lstOrder), strId)
