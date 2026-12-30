"""Pals and items as tiles that fill the width, however many there are.

Qt only paints the ones on the screen, so a Palbox with 960 Pals is as quick as an empty one.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QAbstractListModel, QItemSelectionModel, QModelIndex, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QKeyEvent, QPainter, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from ...core.language import Name, shown
from ...core.worlds import beings, game
from ...core.worlds.edit import Being
from ...core.worlds.goods import Stack, item_of
from .. import theme
from ..widgets import Index, corner
from . import marks

BOLD, MEDIUM = theme.QFont.Weight.DemiBold, theme.QFont.Weight.Medium
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
# The room between two tiles.
_GAP = 10


def written(pntCanvas: QPainter, recSpot: QRectF, strText: str, objAlign: Qt.AlignmentFlag = LEFT) -> None:
    """Writes one line, and cuts it with three dots when it is too long."""
    objLetters = QFontMetricsF(pntCanvas.font())
    pntCanvas.drawText(recSpot, objAlign, objLetters.elidedText(strText, Qt.TextElideMode.ElideRight, recSpot.width()))


class Things(QAbstractListModel):
    """What is shown, one thing for each tile."""

    def __init__(self, wgtParent: QWidget, fncSay: Callable[[Any], str]) -> None:
        """Starts empty. ``fncSay`` puts a tile into words, for screen readers and under the mouse."""
        super().__init__(wgtParent)
        self._fncSay = fncSay
        self.lstItems: list[Any] = []

    def replace(self, lstItems: Sequence[Any]) -> None:
        """Shows other things."""
        self.beginResetModel()
        self.lstItems = list(lstItems)
        self.endResetModel()

    def rowCount(self, objParent: Index = QModelIndex()) -> int:  # noqa: B008
        """Qt asks how many there are."""
        return 0 if objParent.isValid() else len(self.lstItems)

    def data(self, objIndex: Index, intRole: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt asks for the words of a tile."""
        if not objIndex.isValid():
            return None
        if intRole in (Qt.ItemDataRole.AccessibleTextRole, Qt.ItemDataRole.ToolTipRole):
            return self._fncSay(self.lstItems[objIndex.row()])
        return None


class _Paint(QStyledItemDelegate):
    """Paints the ground of a tile. What is on it differs."""

    HEIGHT, WIDTH = 60, 200

    def sizeHint(self, _objHow: QStyleOptionViewItem, _objIndex: Index) -> QSize:
        """Every tile is as large as its place."""
        return self.parent().gridSize()

    def _ground(self, recPlace: QRectF) -> QRectF:
        """The tile in its place. The first starts at the left edge and the last ends at the right one."""
        objView = self.parent()
        dblPlace, dblAll = objView.gridSize().width(), objView.viewport().width()
        intColumns = max(1, round(dblAll / dblPlace))
        dblWide = (dblAll - _GAP * (intColumns - 1)) / intColumns
        intColumn = min(intColumns - 1, round(recPlace.left() / dblPlace))
        return QRectF(intColumn * (dblWide + _GAP) + 1, recPlace.top() + 1, dblWide - 2, self.HEIGHT - 2)

    def paint(self, pntCanvas: QPainter, objHow: QStyleOptionViewItem, objIndex: Index) -> None:
        """Paints one tile."""
        objView = self.parent()
        recTile = self._ground(QRectF(objHow.rect))
        blnChosen = bool(objHow.state & QStyle.StateFlag.State_Selected)
        blnOver = bool(objHow.state & QStyle.StateFlag.State_MouseOver)
        blnKeys = bool(objHow.state & QStyle.StateFlag.State_HasFocus) and objView.hasFocus()
        pntCanvas.save()
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        dblCorner = min(corner(round(recTile.height())), 16)
        strGround = "hover" if blnOver else "raised" if theme.objCurrent.dark else "field"
        pntCanvas.setBrush(theme.see(strGround, theme.objSkin.intSeeCards))
        pntCanvas.setPen(QPen(theme.color("hair"), 1))
        if blnChosen or blnKeys:
            pntCanvas.setPen(QPen(theme.color("accent" if blnChosen else "ink"), 2))
        if blnChosen:
            pntCanvas.drawRoundedRect(recTile, dblCorner, dblCorner)
            pntCanvas.setPen(Qt.PenStyle.NoPen)
            pntCanvas.setBrush(theme.color("accent", 34))
        pntCanvas.drawRoundedRect(recTile, dblCorner, dblCorner)
        self.fill(pntCanvas, recTile, objIndex.model().lstItems[objIndex.row()])
        pntCanvas.restore()

    def fill(self, pntCanvas: QPainter, recTile: QRectF, varItem: Any) -> None:
        """Paints what is on the tile."""
        raise NotImplementedError


class PalPaint(_Paint):
    """A Pal: its elements, name, level, stars, and what is special about it."""

    HEIGHT, WIDTH = 78, 212

    def fill(self, pntCanvas: QPainter, recTile: QRectF, varItem: Being) -> None:
        """Paints the badge at the left and three short lines beside it."""
        dicPal = varItem.dicShown
        lstMarks = marks.elements(dicPal["elements"])
        dblTop, dblLeft = recTile.top(), recTile.left() + 66
        marks.orb(pntCanvas, QRectF(recTile.left() + 12, dblTop + (recTile.height() - 42) / 2, 42, 42), lstMarks)
        # What is special stands at the right end of the first line, and the name leaves room for it.
        dblRight = recTile.right() - 12
        for blnHas, objMark in (
            (beings.odd(dicPal), marks.ODD),
            (dicPal["lucky"], marks.LUCKY),
            (dicPal["alpha"] and not dicPal["lucky"], marks.ALPHA),
            (dicPal["awake"], marks.AWAKE),
            (dicPal["ill"], marks.ILL),
        ):
            if blnHas:
                marks.glyph(pntCanvas, QPointF(dblRight - 7, dblTop + 21), objMark.strIcon, objMark.strShade, 14)
                dblRight -= 18
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.setFont(theme.body_font(14, BOLD))
        strName = dicPal["name"] or dicPal["species"]
        written(pntCanvas, QRectF(dblLeft, dblTop + 11, dblRight - dblLeft, 20), strName)
        pntCanvas.setPen(theme.color("soft"))
        pntCanvas.setFont(theme.body_font(12, MEDIUM))
        strLevel = shown(f"Level {dicPal['level']}")
        dblLine = dblTop + 32
        written(pntCanvas, QRectF(dblLeft, dblLine, recTile.right() - 12 - dblLeft, 16), strLevel)
        dblAfter = dblLeft + QFontMetricsF(pntCanvas.font()).horizontalAdvance(strLevel) + 11
        if dicPal["gender"] in {"Male", "Female"}:
            objGender = marks.MALE if dicPal["gender"] == "Male" else marks.FEMALE
            marks.glyph(pntCanvas, QPointF(dblAfter, dblLine + 8), objGender.strIcon, objGender.strShade, 13)
            dblAfter += 14
        # More stars than the game has are one star and a number.
        blnMany = dicPal["stars"] > game.MOST_STARS
        for intStar in range(1 if blnMany else dicPal["stars"]):
            marks.star(pntCanvas, QPointF(dblAfter + intStar * 12, dblLine + 8), 11, "yellow")
        if blnMany:
            pntCanvas.setPen(theme.color("soft"))
            written(pntCanvas, QRectF(dblAfter + 10, dblLine, 40, 16), str(dicPal["stars"]))
        if dicPal["name"]:
            pntCanvas.setPen(theme.color("soft"))
            written(pntCanvas, QRectF(dblLeft, dblTop + 49, recTile.right() - 12 - dblLeft, 16), dicPal["species"])
        else:
            self._talents(pntCanvas, QRectF(dblLeft, dblTop + 55, min(118.0, recTile.right() - 14 - dblLeft), 4), dicPal)

    @staticmethod
    def _talents(pntCanvas: QPainter, recSpot: QRectF, dicPal: dict[str, Any]) -> None:
        """Three short bars: how good its talents are for health, attack and defense."""
        dblWide = (recSpot.width() - 8) / 3
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        for intAt, strOne in enumerate(("health", "attack", "defense")):
            recBar = QRectF(recSpot.left() + intAt * (dblWide + 4), recSpot.top(), dblWide, recSpot.height())
            pntCanvas.setBrush(theme.color("line"))
            pntCanvas.drawRoundedRect(recBar, 2, 2)
            dblPart = min(1.0, dicPal["talents"][strOne] / 100)
            if dblPart > 0.05:
                pntCanvas.setBrush(theme.color(("green", "red", "blue")[intAt]))
                pntCanvas.drawRoundedRect(QRectF(recBar.left(), recBar.top(), dblWide * dblPart, 4), 2, 2)


class ItemPaint(_Paint):
    """A stack of items: what it is, how many, and how worn."""

    HEIGHT, WIDTH = 62, 186

    def __init__(self, wgtParent: QWidget) -> None:
        """Nothing is known about how worn things are until somebody says."""
        super().__init__(wgtParent)
        self.fncWear: Callable[[Stack], float | None] = lambda _objStack: None

    def fill(self, pntCanvas: QPainter, recTile: QRectF, varItem: tuple[int, Stack]) -> None:
        """Paints the icon in the color of how rare it is, the name and the number."""
        objStack = varItem[1]
        dicItem = item_of(objStack.strItem)
        objMark = marks.ITEMS.get(dicItem["kind"], marks.OTHER_ITEM)
        dblTop, dblLeft = recTile.top(), recTile.left() + 54
        recIcon = QRectF(recTile.left() + 11, dblTop + (recTile.height() - 32) / 2, 32, 32)
        theme.draw_tile(pntCanvas, recIcon, objMark.strIcon, marks.rarity(dicItem["rarity"]))
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.setFont(theme.body_font(13, BOLD))
        dblWide = recTile.right() - 12 - dblLeft
        written(pntCanvas, QRectF(dblLeft, dblTop + 9, dblWide, 18), dicItem["name"])
        dblWear = self.fncWear(objStack)
        if dblWear is None:
            pntCanvas.setPen(theme.color("soft"))
            pntCanvas.setFont(theme.body_font(12, MEDIUM))
            written(pntCanvas, QRectF(dblLeft, dblTop + 28, dblWide, 16), f"{objStack.intCount:,}")
            return
        recBar = QRectF(dblLeft, dblTop + 34, min(96.0, dblWide), 4)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(theme.color("line"))
        pntCanvas.drawRoundedRect(recBar, 2, 2)
        pntCanvas.setBrush(theme.color("green" if dblWear > 0.5 else "orange" if dblWear > 0.2 else "red"))
        pntCanvas.drawRoundedRect(QRectF(recBar.left(), recBar.top(), max(4.0, recBar.width() * dblWear), 4), 2, 2)


def say_pal(objPal: Being) -> str:
    """A Pal in one sentence, for a screen reader and under the mouse."""
    dicPal = objPal.dicShown
    lstSaid = [shown(Name(dicPal["species"]))]
    if dicPal["name"]:
        lstSaid.insert(0, dicPal["name"])
    lstSaid.append(shown(f"Level {dicPal['level']}"))
    lstSaid += [shown(objMark.strName) for objMark in marks.elements(dicPal["elements"])]
    if dicPal["stars"]:
        lstSaid.append(shown("1 star" if dicPal["stars"] == 1 else f"{dicPal['stars']} stars"))
    for strMark, objMark in (("lucky", marks.LUCKY), ("alpha", marks.ALPHA), ("awake", marks.AWAKE), ("ill", marks.ILL)):
        if dicPal[strMark]:
            lstSaid.append(shown(objMark.strName))
    strSaid = ", ".join(lstSaid)
    return f"{strSaid}\n{shown(strWhy)}" if (strWhy := beings.odd(dicPal)) else strSaid


def say_item(tupPlace: tuple[int, Stack]) -> str:
    """An item in one sentence."""
    objStack = tupPlace[1]
    return f"{item_of(objStack.strItem)['name']}, {objStack.intCount:,}"


class Tiles(QListView):
    """Tiles beside and under each other. As high as all of them, so the page scrolls and not the list."""

    sigPicked = Signal()
    sigOpened = Signal()
    sigRemove = Signal()

    def __init__(self, typPaint: type[PalPaint] | type[ItemPaint], strName: str, fncSay: Callable[[Any], str]) -> None:
        """Starts empty."""
        super().__init__()
        self._typPaint = typPaint
        self.objModel = Things(self, fncSay)
        self.setModel(self.objModel)
        self.objPaint = typPaint(self)
        self.setItemDelegate(self.objPaint)
        self.setAccessibleName(shown(strName))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListView { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover)
        enmMode = QAbstractItemView.SelectionMode
        self.setSelectionMode(enmMode.MultiSelection if theme.blnTouch else enmMode.ExtendedSelection)
        self.selectionModel().selectionChanged.connect(lambda *_: self.sigPicked.emit())
        self.doubleClicked.connect(lambda _objIndex: self.sigOpened.emit())

    def fill(self, lstItems: Sequence[Any], fncKey: Callable[[Any], object]) -> None:
        """Shows other things. What was chosen stays chosen when it is still there."""
        setKept = {fncKey(varItem) for varItem in self.chosen()}
        self.objModel.replace(lstItems)
        self._measure()
        for intRow, varItem in enumerate(self.objModel.lstItems):
            if fncKey(varItem) in setKept:
                self.selectionModel().select(self.objModel.index(intRow), QItemSelectionModel.SelectionFlag.Select)
        self.sigPicked.emit()

    def chosen(self) -> list[Any]:
        """What is chosen, in the order it is shown."""
        lstRows = sorted(objIndex.row() for objIndex in self.selectionModel().selectedIndexes())
        return [self.objModel.lstItems[intRow] for intRow in lstRows]

    def _measure(self) -> None:
        """Shares the width among as many tiles as fit, and makes the list as high as its lines."""
        # One less than there is. Qt starts a new line when the tiles fill it to the last pixel.
        intWide = max(self.width() - 1, 1)
        intColumns = max(1, intWide // self._typPaint.WIDTH)
        sizOne = QSize(intWide // intColumns, self._typPaint.HEIGHT + _GAP)
        if self.gridSize() != sizOne:
            self.setGridSize(sizOne)
        intLines = -(-len(self.objModel.lstItems) // intColumns)
        if self.height() != intLines * sizOne.height():
            self.setFixedHeight(intLines * sizOne.height())

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Another width can hold another number of tiles."""
        self._measure()
        super().resizeEvent(evtQt)

    def wheelEvent(self, evtQt: Any) -> None:
        """Lets the wheel move the page."""
        evtQt.ignore()

    def keyPressEvent(self, evtQt: QKeyEvent) -> None:
        """Return opens what is chosen, Delete removes it, and Escape lets go of it."""
        if evtQt.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.chosen():
            self.sigOpened.emit()
        elif evtQt.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.chosen():
            self.sigRemove.emit()
        elif evtQt.key() == Qt.Key.Key_Escape and self.chosen():
            self.clearSelection()
        else:
            super().keyPressEvent(evtQt)
