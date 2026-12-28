"""Lists with columns, the field to search them, and what can be done with the row that is picked."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLineEdit,
    QScroller,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ...core.language import shown
from .. import faces, theme
from .basics import Broad, Index, label, paint_card, row
from .cards import Empty, Panel

# How wide the badge of a player is in a table.
FACE = 24
# The room the first column keeps in a narrow window.
NAME = 160
Column = tuple[str, Callable[[Any], Any], Callable[[Any], Any] | None]


class Rows(QAbstractTableModel):
    """Shows any list of objects. Each column says how to read its text and how to sort it."""

    def __init__(
        self,
        lstColumns: Sequence[Column],
        wgtParent: QWidget | None = None,
        fncPicture: Callable[[Any], QPixmap] | None = None,
    ) -> None:
        """Starts an empty list with these columns, and a picture before the first one when it has any."""
        super().__init__(wgtParent)
        self._lstColumns, self._fncPicture = lstColumns, fncPicture
        self.lstItems: list[Any] = []

    def replace(self, lstItems: Sequence[Any]) -> None:
        """Shows other rows and changes as little as possible, so that the choice stays."""
        lstItems = list(lstItems)
        if lstItems == self.lstItems:
            return
        if len(lstItems) == len(self.lstItems):
            self.lstItems = lstItems
            self.dataChanged.emit(self.index(0, 0), self.index(len(lstItems) - 1, len(self._lstColumns) - 1))
        else:
            self.beginResetModel()
            self.lstItems = lstItems
            self.endResetModel()

    def rowCount(self, objParent: Index = QModelIndex()) -> int:  # noqa: B008
        """Qt asks how many rows there are."""
        return 0 if objParent.isValid() else len(self.lstItems)

    def columnCount(self, objParent: Index = QModelIndex()) -> int:  # noqa: B008
        """Qt asks how many columns there are."""
        return 0 if objParent.isValid() else len(self._lstColumns)

    def data(self, objIndex: Index, intRole: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt asks for the text of a cell, or for the value to sort it by."""
        if not objIndex.isValid():
            return None
        _, fncText, fncOrder = self._lstColumns[objIndex.column()]
        if intRole == Qt.ItemDataRole.DisplayRole:
            varText = fncText(self.lstItems[objIndex.row()])
            return shown(varText if isinstance(varText, str) else str(varText))
        if intRole == Qt.ItemDataRole.DecorationRole and self._fncPicture and not objIndex.column():
            return self._fncPicture(self.lstItems[objIndex.row()])
        if intRole == Qt.ItemDataRole.UserRole:
            return (fncOrder or fncText)(self.lstItems[objIndex.row()])
        return None

    def headerData(self, intSection: int, objWay: Qt.Orientation, intRole: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt asks for the name of a column."""
        if objWay == Qt.Orientation.Horizontal and intRole == Qt.ItemDataRole.DisplayRole:
            return shown(self._lstColumns[intSection][0])
        if objWay == Qt.Orientation.Horizontal and intRole == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None


def _key(varItem: object) -> object:
    """What makes a row the same one after its list was read again."""
    for strName in ("strUserId", "pthLocation", "pthFrom", "strId"):
        if varValue := getattr(varItem, strName, None):
            return varValue
    return None


class _Lines(QStyledItemDelegate):
    """Draws a thin line between the rows. The last row has none, because the card ends there."""

    def paint(self, pntCanvas: QPainter, objHow: QStyleOptionViewItem, objIndex: Index) -> None:
        """Draws the cell, and a line above it unless it is in the first row, which has the header there."""
        super().paint(pntCanvas, objHow, objIndex)
        if objIndex.row():
            pntCanvas.setPen(QPen(theme.color("hair"), 1))
            pntCanvas.drawLine(objHow.rect.topLeft(), objHow.rect.topRight())


class Table(Broad):
    """A sortable list, as tall as its rows until it reaches ``height``. Empty, it says what to do instead."""

    sigPicked = Signal()
    # Its cells have room of their own, so its words stand right below those of the other rows.
    tupEdge = (3, 2, 1, 2)

    def __init__(
        self,
        lstColumns: Sequence[Column],
        strEmpty: str,
        *,
        strIcon: str,
        intHeight: int = 320,
        strName: str = "",
        fncFace: Callable[[Any], tuple[str, str]] | None = None,
    ) -> None:
        """Starts an empty table that can be sorted by clicking a column."""
        super().__init__()
        self._intMost = intHeight
        self._fncFace = fncFace
        self.objModel = Rows(lstColumns, self, self._face if fncFace else None)
        self.objSorted = QSortFilterProxyModel(self)
        self.objSorted.setSourceModel(self.objModel)
        self.objSorted.setSortRole(Qt.ItemDataRole.UserRole)
        self.objSorted.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.objSorted.setFilterKeyColumn(-1)
        self.tblView = QTableView()
        self.tblView.setModel(self.objSorted)
        self.tblView.setIconSize(QSize(FACE, FACE))
        self.tblView.setAccessibleName(shown(strName))
        self.tblView.setSortingEnabled(True)
        self.tblView.horizontalHeader().setSortIndicatorClearable(True)
        self.tblView.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.tblView.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tblView.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tblView.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tblView.setShowGrid(False)
        self.tblView.setItemDelegate(_Lines(self.tblView))
        self.tblView.setTabKeyNavigation(False)
        self.tblView.setWordWrap(False)
        self.tblView.verticalHeader().hide()
        QScroller.grabGesture(self.tblView.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        objHeader = self.tblView.horizontalHeader()
        objHeader.setHighlightSections(False)
        objHeader.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        objHeader.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tblView.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wgtEmpty = Empty(strIcon, strEmpty)
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(1, 1, 1, 1)
        layMain.addWidget(self.tblView)
        layMain.addWidget(self.wgtEmpty)
        self.tblView.hide()
        self._measure()
        self.tblView.selectionModel().selectionChanged.connect(lambda *_: self.sigPicked.emit())

    def _face(self, varItem: Any) -> QPixmap:
        """The badge of the player in a row. The table has been told how to find the name and the ID."""
        return faces.picture(*self._fncFace(varItem), FACE, self.devicePixelRatioF())

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card, unless the table is already inside one."""
        if not isinstance(self.parent(), Panel):
            paint_card(self)

    def _measure(self) -> None:
        """Makes the table as high as its rows, up to the limit."""
        intHigh = 50 if theme.blnTouch else 40
        objRows = self.tblView.verticalHeader()
        if objRows.defaultSectionSize() != intHigh:
            objRows.setDefaultSectionSize(intHigh)
        intTop = self.tblView.horizontalHeader().sizeHint().height()
        self.tblView.setFixedHeight(min(self._intMost, intTop + intHigh * len(self.objModel.lstItems) + 2))
        self._make_room()

    def _make_room(self) -> None:
        """Leaves out the last columns while the window is too narrow for them, so the first one can be read."""
        objHeader, intColumns = self.tblView.horizontalHeader(), self.objModel.columnCount()
        intLeft = self.width() - NAME
        for intColumn in range(1, intColumns):
            intLeft -= max(objHeader.sectionSizeHint(intColumn), self.tblView.sizeHintForColumn(intColumn))
            # Two columns always stay. One alone would often say nothing.
            blnAway = intLeft < 0 and intColumn > 1
            if self.tblView.isColumnHidden(intColumn) != blnAway:
                self.tblView.setColumnHidden(intColumn, blnAway)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Looks again how many columns fit."""
        super().resizeEvent(evtQt)
        self._make_room()

    def changeEvent(self, evtQt: QEvent) -> None:
        """Measures again after a change of look."""
        super().changeEvent(evtQt)
        if evtQt.type() == QEvent.Type.StyleChange:
            self._measure()

    def fill(self, lstItems: Sequence[Any]) -> None:
        """Shows other rows and keeps the chosen one chosen."""
        varKept = self.current
        self.objModel.replace(lstItems)
        self._measure()
        self.tblView.setVisible(bool(lstItems))
        self.wgtEmpty.setVisible(not lstItems)
        if varKept is not None and self.current is None:
            strKey = _key(varKept)
            for intIndex, varItem in enumerate(self.objModel.lstItems):
                if strKey is not None and _key(varItem) == strKey:
                    self.tblView.selectRow(self.objSorted.mapFromSource(self.objModel.index(intIndex, 0)).row())
                    return
        self.sigPicked.emit()

    @property
    def current(self) -> Any | None:
        """The row that is chosen, or None."""
        objRows = self.tblView.selectionModel().selectedRows()
        return self.objModel.lstItems[self.objSorted.mapToSource(objRows[0]).row()] if objRows else None


class Picked(Broad):
    """The buttons for the chosen row of a list. Until one is chosen, a sentence says what choosing one does."""

    def __init__(self, tblList: Table, strHint: str, *wgtItems: QWidget, lstAlways: Sequence[QWidget] = ()) -> None:
        """Shows its buttons only while a row is chosen, and a hint otherwise."""
        super().__init__()
        self._tblList, self._tupItems = tblList, wgtItems
        layMain = row(*wgtItems, intSpacing=8)
        layMain.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layMain)
        self._lblHint = label(strHint, "soft", blnWrap=False)
        layMain.addWidget(self._lblHint)
        layMain.addStretch(1)
        for wgtItem in lstAlways:
            layMain.addWidget(wgtItem)
        # The height stays the same, so nothing under it jumps.
        self.setMinimumHeight(36)
        self._blnAlways = bool(lstAlways)
        tblList.sigPicked.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Shows or hides the buttons."""
        blnChosen, blnSome = self._tblList.current is not None, bool(self._tblList.objModel.lstItems)
        for wgtItem in self._tupItems:
            wgtItem.setVisible(blnChosen)
        self._lblHint.setVisible(blnSome and not blnChosen)
        self.setVisible(blnSome or self._blnAlways)


class Search(QLineEdit):
    """A search field."""

    def __init__(self, strHint: str) -> None:
        """Starts an empty search field."""
        super().__init__()
        self.setPlaceholderText(shown(strHint))
        self.setAccessibleName(shown(strHint))
        self.setClearButtonEnabled(True)

    def keyPressEvent(self, evtQt: QKeyEvent) -> None:
        """Escape empties the field."""
        if evtQt.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            return
        super().keyPressEvent(evtQt)
