"""Choosing one thing from a long list: a Pal, a passive skill, an attack, an item, or where a Pal goes."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QKeyEvent, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QListView,
    QScroller,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from ...core.language import Name, shown
from ...core.worlds import game
from ...core.worlds.editing import Place
from ...core.worlds.game import objGame
from .. import faces, theme
from ..focus import framed
from ..forms import Number
from ..widgets import Ask, Index, Line, Search
from . import marks
from .tiles import BOLD, RIGHT, written


class Offer(NamedTuple):
    """One line in the list."""

    strId: str
    strName: str
    strText: str = ""
    # Stands at the right end, for example how strong an attack is.
    strSide: str = ""
    lstMarks: Sequence[marks.Mark] = ()
    # A square for an item, a round badge for everything else.
    blnSquare: bool = False


class _Offers(QAbstractListModel):
    """The lines that fit what was typed."""

    def __init__(self, wgtParent: QWidget, lstAll: Sequence[Offer]) -> None:
        """Starts with all of them."""
        super().__init__(wgtParent)
        self.fill(lstAll)

    def fill(self, lstAll: Sequence[Offer]) -> None:
        """Shows other lines."""
        self._lstAll = [(f"{objOne.strName} {objOne.strText} {objOne.strSide}".casefold(), objOne) for objOne in lstAll]
        self.find("")

    def find(self, strTyped: str) -> None:
        """Shows only what has every word that was typed. A name that begins with it comes first."""
        lstWords = strTyped.casefold().split()
        lstFound = [objOne for strText, objOne in self._lstAll if all(strWord in strText for strWord in lstWords)]
        if lstWords:
            lstFound.sort(key=lambda objOne: not objOne.strName.casefold().startswith(lstWords[0]))
        self.beginResetModel()
        self.lstShown = lstFound
        self.endResetModel()

    def rowCount(self, objParent: Index = QModelIndex()) -> int:  # noqa: B008
        """Qt asks how many lines there are."""
        return 0 if objParent.isValid() else len(self.lstShown)

    def data(self, objIndex: Index, intRole: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt asks for the words of a line."""
        if not objIndex.isValid():
            return None
        objOne = self.lstShown[objIndex.row()]
        if intRole in (Qt.ItemDataRole.AccessibleTextRole, Qt.ItemDataRole.DisplayRole):
            return ", ".join(filter(None, (objOne.strName, objOne.strText, objOne.strSide)))
        if intRole == Qt.ItemDataRole.ToolTipRole:
            return objOne.strText
        return None


class _Line(QStyledItemDelegate):
    """Paints one line of the list."""

    def sizeHint(self, _objHow: QStyleOptionViewItem, _objIndex: Index) -> QSize:
        """Every line is as high as the others."""
        return QSize(200, 54 if theme.blnTouch else 46)

    def paint(self, pntCanvas: QPainter, objHow: QStyleOptionViewItem, objIndex: Index) -> None:
        """Paints the badge, the name, what it does, and the word at the end."""
        objOne: Offer = objIndex.model().lstShown[objIndex.row()]
        recLine = QRectF(objHow.rect).adjusted(2, 1, -2, -1)
        blnChosen = bool(objHow.state & QStyle.StateFlag.State_Selected)
        pntCanvas.save()
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        if blnChosen or objHow.state & QStyle.StateFlag.State_MouseOver:
            pntCanvas.setPen(Qt.PenStyle.NoPen)
            pntCanvas.setBrush(theme.color("accent", 46) if blnChosen else theme.color("hover", 110))
            pntCanvas.drawRoundedRect(recLine, 9, 9)
        dblLeft = recLine.left() + 10
        if objOne.lstMarks:
            recBadge = QRectF(dblLeft, recLine.center().y() - 14, 28, 28)
            if objOne.blnSquare:
                theme.draw_tile(pntCanvas, recBadge, objOne.lstMarks[0].strIcon, objOne.lstMarks[0].strShade)
            else:
                marks.orb(pntCanvas, recBadge, list(objOne.lstMarks))
            dblLeft += 40
        dblEnd = recLine.right() - 12
        pntCanvas.setFont(theme.body_font(13))
        pntCanvas.setPen(theme.color("soft"))
        if objOne.strSide:
            dblSide = pntCanvas.fontMetrics().horizontalAdvance(objOne.strSide) + 2
            written(pntCanvas, QRectF(dblEnd - dblSide, recLine.top(), dblSide, recLine.height()), objOne.strSide, RIGHT)
            dblEnd -= dblSide + 12
        if objOne.strText:
            pntCanvas.setFont(theme.body_font(12))
            written(pntCanvas, QRectF(dblLeft, recLine.center().y() + 1, dblEnd - dblLeft, 17), objOne.strText)
        pntCanvas.setFont(theme.body_font(14, BOLD))
        pntCanvas.setPen(theme.color("text"))
        dblTop = recLine.center().y() - (19 if objOne.strText else 10)
        written(pntCanvas, QRectF(dblLeft, dblTop, dblEnd - dblLeft, 20), objOne.strName)
        pntCanvas.restore()


class OfferList(QListView):
    """The list itself. It shows where the keyboard is only to people who use it."""

    def __init__(self, strName: str, lstOffers: Sequence[Offer] = ()) -> None:
        """Shows everything. ``strName`` is what a screen reader calls it."""
        super().__init__()
        self.objModel = _Offers(self, lstOffers)
        self.setModel(self.objModel)
        self.setItemDelegate(_Line(self))
        self.setAccessibleName(shown(strName))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListView { background: transparent; border: none; }")

    def paintEvent(self, evtQt: Any) -> None:
        """Paints the lines, and a frame around them for the keyboard."""
        super().paintEvent(evtQt)
        if framed(self):
            pntCanvas = QPainter(self.viewport())
            pntCanvas.setPen(theme.color("ink"))
            pntCanvas.drawRoundedRect(self.viewport().rect().adjusted(0, 0, -1, -1), 9, 9)


class Pick(Ask):
    """A question with a list to search in. Typing, the arrows and Return are enough."""

    def __init__(self, wgtParent: QWidget, strTitle: str, strAction: str, lstOffers: Sequence[Offer], strHint: str) -> None:
        """Shows everything, and lets the user type at once."""
        super().__init__(wgtParent, strTitle, "", strAction)
        self.setMinimumWidth(540)
        self.txtFind = Search(strHint)
        self.lstView = OfferList(strTitle, lstOffers)
        self.objModel = self.lstView.objModel
        QScroller.grabGesture(self.lstView.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.lstView.setFixedHeight(min(380, max(120, 46 * len(lstOffers) + 6)))
        if len(lstOffers) > 6:
            self.layFields.addWidget(self.txtFind)
        self.layFields.addWidget(self.lstView)
        self.txtFind.textChanged.connect(self._find)
        self.txtFind.installEventFilter(self)
        self.lstView.doubleClicked.connect(lambda _objIndex: self.accept())
        self.lstView.selectionModel().currentChanged.connect(lambda *_: self._picked())
        self._picked()
        (self.txtFind if len(lstOffers) > 6 else self.lstView).setFocus()

    @property
    def current(self) -> Offer | None:
        """The line that is chosen."""
        objIndex = self.lstView.currentIndex()
        return self.objModel.lstShown[objIndex.row()] if objIndex.isValid() else None

    def _find(self, strTyped: str) -> None:
        """Shows what fits, with the first one chosen so that Return is enough."""
        self.objModel.find(strTyped)
        if strTyped and self.objModel.lstShown:
            self.lstView.setCurrentIndex(self.objModel.index(0))
        self._picked()

    def _picked(self) -> None:
        """The button only works when something is chosen."""
        self.btnGo.setEnabled(self.current is not None)

    def eventFilter(self, objWatched: Any, evtQt: Any) -> bool:
        """The up and down arrows move in the list while the letters go into the search field."""
        tupArrows = (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp)
        blnPressed = isinstance(evtQt, QKeyEvent) and evtQt.type() == QKeyEvent.Type.KeyPress
        if objWatched is self.txtFind and blnPressed and evtQt.key() in tupArrows:
            self.lstView.keyPressEvent(evtQt)
            return True
        return super().eventFilter(objWatched, evtQt)

    def accept(self) -> None:
        """Nothing chosen is no answer."""
        if self.current is not None:
            super().accept()

    def ask(self) -> str:
        """Opens it. Returns the ID that was chosen, or nothing."""
        # What was chosen is read first, because the window is freed when it closes.
        lstAnswer: list[str] = []
        self.accepted.connect(lambda: lstAnswer.append(self.current.strId if self.current else ""))
        return lstAnswer[0] if self.exec() == QDialog.DialogCode.Accepted and lstAnswer else ""


class PickItem(Pick):
    """An item, and how many of it."""

    def __init__(self, wgtParent: QWidget) -> None:
        """Adds a number under the list."""
        super().__init__(wgtParent, "Add an item", "Add", items(), "Search items")
        self.numCount = Number()
        self.numCount.setRange(1, 999_999)
        self.numCount.setGroupSeparatorShown(True)
        self.wgtCount = Line("Number", "", self.numCount)
        self.wgtCount.layout().setContentsMargins(2, 8, 2, 0)
        self.layFields.addWidget(self.wgtCount)
        self._follow()
        self.lstView.selectionModel().currentChanged.connect(lambda *_: self._follow())

    def _follow(self) -> None:
        """A weapon or an armor is always a single one."""
        blnStacks = self.current is None or not objGame.item(self.current.strId).get("wears")
        self.numCount.setEnabled(blnStacks)
        if not blnStacks:
            self.numCount.setValue(1)

    def ask_item(self) -> tuple[str, int]:
        """Opens it. Returns the item and the number, or nothing and zero."""
        lstCount: list[int] = []
        self.accepted.connect(lambda: lstCount.append(self.numCount.value()))
        strItem = self.ask()
        return (strItem, lstCount[0]) if strItem else ("", 0)


# The lists


def pals() -> list[Offer]:
    """Every Pal somebody can choose."""
    lstOffers = []
    for objKind in objGame.kinds():
        lstMarks = marks.elements(objKind.lstElements)
        strText = ", ".join(shown(objMark.strName) for objMark in lstMarks)
        lstOffers.append(Offer(objKind.strId, objKind.strName, strText, f"{objKind.intNumber:03}", lstMarks))
    return lstOffers


def passive_mark(strId: str) -> marks.Mark:
    """The color for how good a passive skill is, as the game shows it."""
    intRank = objGame.dicAll["passives"].get(strId, {}).get("rank", 1)
    strShade = "red" if intRank < 0 else "gray" if intRank < 2 else "yellow" if intRank < 4 else "teal"
    return marks.Mark("arrow-down" if intRank < 0 else "arrow-up", strShade, "")


def passives(setHas: set[str]) -> list[Offer]:
    """Every passive skill the Pal does not have yet, the best ones first."""
    lstOffers = []
    for strId, dicOne in objGame.dicAll["passives"].items():
        if strId not in setHas:
            strSide = "" if dicOne["born"] else shown("Not by birth")
            lstOffers.append((-dicOne["rank"], Offer(strId, dicOne["name"], dicOne["what"], strSide, [passive_mark(strId)])))
    return [objOffer for _intRank, objOffer in sorted(lstOffers, key=lambda tupOne: (tupOne[0], tupOne[1].strName))]


def moves(setHas: set[str]) -> list[Offer]:
    """Every attack the Pal does not use yet."""
    return [
        Offer(
            strId,
            dicOne["name"],
            shown(marks.elements([dicOne["element"]])[0].strName),
            f"{dicOne['power']}" if dicOne["power"] else "",
            marks.elements([dicOne["element"]]),
        )
        for strId, dicOne in objGame.dicAll["moves"].items()
        if strId not in setHas
    ]


def items() -> list[Offer]:
    """Every item, except eggs, which need a Pal in them, and what the game no longer has."""
    lstOffers, setSeen = [], set()
    for strId, dicOne in objGame.dicAll["items"].items():
        # A few things are in the game twice, with nothing that tells them apart.
        tupLooks = dicOne["name"], dicOne["kind"], dicOne["rarity"]
        if dicOne.get("wears") == "unknown" or dicOne.get("old") or tupLooks in setSeen:
            continue
        setSeen.add(tupLooks)
        objMark = marks.ITEMS.get(dicOne["kind"], marks.OTHER_ITEM)
        intRare = max(0, min(dicOne["rarity"], len(marks.RARE) - 1))
        lstMarks = [marks.Mark(objMark.strIcon, marks.rarity(intRare), "")]
        lstOffers.append(
            Offer(strId, dicOne["name"], shown(objMark.strName), shown(marks.RARE[intRare]), lstMarks, blnSquare=True)
        )
    return lstOffers


def place_name(objPlace: Place) -> str:
    """Where a box is, in words."""
    if objPlace.strKind == "base":
        return shown(objPlace.strName)
    return shown(f"{Name(objPlace.strName)}, {'team' if objPlace.strKind == 'team' else 'Palbox'}")


def places(lstPlaces: Sequence[Place]) -> list[Offer]:
    """Everywhere a Pal can go that has room."""
    lstOffers = []
    for objPlace in lstPlaces:
        if objPlace.intPals < objPlace.intSize:
            strShade = faces.SHADES[sum(objPlace.strPlayer.encode()) % len(faces.SHADES)] if objPlace.strPlayer else "brown"
            strIcon = {"team": "users", "palbox": "archive", "base": "house"}[objPlace.strKind]
            strSide = shown(f"{objPlace.intPals} of {objPlace.intSize}")
            lstOffers.append(
                Offer(objPlace.strId, place_name(objPlace), "", strSide, [marks.Mark(strIcon, strShade, "")], blnSquare=True)
            )
    return lstOffers


# The most of a list that somebody can choose.
MOST = {"passives": game.MOST_PASSIVES, "moves": game.MOST_MOVES}
