"""The list of pages at the side, and tabs."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import (
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QFontMetrics,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QScroller,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from ...core.language import shown
from .. import theme
from .basics import Index

ICON = Qt.ItemDataRole.UserRole + 1
SHADE = Qt.ItemDataRole.UserRole + 2
NOTE = Qt.ItemDataRole.UserRole + 3


class NavDelegate(QStyledItemDelegate):
    """A colored icon and a name. The chosen one is filled with the accent color."""

    def paint(self, pntCanvas: QPainter, objOption: QStyleOptionViewItem, objIndex: Index) -> None:
        """Paints one page name in the list at the side."""
        strText = objIndex.data(Qt.ItemDataRole.DisplayRole)
        if not strText:
            return
        pntCanvas.save()
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(objOption.rect).adjusted(0, 1, 0, -1)
        blnChosen = bool(objOption.state & QStyle.StateFlag.State_Selected)
        blnHovered = bool(objOption.state & QStyle.StateFlag.State_MouseOver)
        if blnChosen or blnHovered:
            pntCanvas.setPen(Qt.PenStyle.NoPen)
            pntCanvas.setBrush(theme.color("accent" if blnChosen else "raised", 255 if blnChosen else 120))
            pntCanvas.drawRoundedRect(recBox, 9, 9)
        if blnChosen and self.parent().hasFocus():
            pntCanvas.setPen(QPen(theme.color("on_accent"), 1.5))
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.drawRoundedRect(recBox.adjusted(2.5, 2.5, -2.5, -2.5), 7, 7)
        clrShade = theme.color("on_accent" if blnChosen else "text")
        dblStart = 12.0
        if strName := objIndex.data(ICON):
            theme.draw_tile(
                pntCanvas,
                QRectF(recBox.left() + 8, recBox.center().y() - 11, 22, 22),
                strName,
                objIndex.data(SHADE) or "gray",
            )
            dblStart = 40.0
        recArea = recBox.adjusted(dblStart, 0, -8, 0)
        fntText = theme.body_font(14, theme.QFont.Weight.DemiBold if blnChosen else theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(clrShade)
        strWords = QFontMetrics(fntText).elidedText(str(strText), Qt.TextElideMode.ElideRight, int(recArea.width()))
        if strNote := objIndex.data(NOTE):
            pntCanvas.drawText(
                QRectF(recArea.left(), recBox.top() + 4, recArea.width(), 19), Qt.AlignmentFlag.AlignVCenter, strWords
            )
            pntCanvas.setFont(theme.body_font(12))
            pntCanvas.setPen(clrShade if blnChosen else theme.color("soft"))
            pntCanvas.drawText(
                QRectF(recArea.left(), recBox.top() + 22, recArea.width(), 17), Qt.AlignmentFlag.AlignVCenter, strNote
            )
        else:
            pntCanvas.drawText(recArea, Qt.AlignmentFlag.AlignVCenter, strWords)
        pntCanvas.restore()

    def sizeHint(self, _objOption: QStyleOptionViewItem, objIndex: Index) -> QSize:
        """Room for one name, more when fingers are used."""
        if not objIndex.data(Qt.ItemDataRole.DisplayRole):
            return QSize(120, 12)
        return QSize(120, 46 if objIndex.data(NOTE) else 44 if theme.blnTouch else 34)


class Nav(QListWidget):
    """The list of pages at the side."""

    sigChosen = Signal(str)

    def __init__(self) -> None:
        """Starts an empty list."""
        super().__init__()
        self.setItemDelegate(NavDelegate(self))
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListWidget { background: transparent; border: none; }")
        self.setAccessibleName(shown("Pages"))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.currentItemChanged.connect(self._changed)

    def fill(self, lstEntries: Sequence[tuple[str, ...] | None], strCurrent: str) -> None:
        """Each entry is its id and name, then if it has them its icon, the icon's color and a line under the name."""
        self.blockSignals(True)
        self.clear()
        for tupEntry in lstEntries:
            objItem = QListWidgetItem(shown(tupEntry[1] if tupEntry else ""))
            if tupEntry:
                objItem.setData(Qt.ItemDataRole.UserRole, tupEntry[0])
                for intRole, strValue in zip((ICON, SHADE, NOTE), tupEntry[2:], strict=False):
                    objItem.setData(intRole, shown(strValue) if intRole == NOTE else strValue)
            else:
                objItem.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addItem(objItem)
        self.blockSignals(False)
        self.select(strCurrent)

    @staticmethod
    def room(lstEntries: Sequence[tuple[str, ...] | None]) -> int:
        """How wide the list has to be for the longest name, with its icon and the space around it."""
        objLetters = QFontMetrics(theme.body_font(14, theme.QFont.Weight.DemiBold))
        return 50 + max((objLetters.horizontalAdvance(shown(tupEntry[1])) for tupEntry in lstEntries if tupEntry), default=0)

    def select(self, strPageId: str) -> None:
        """Marks a page without a click."""
        for intIndex in range(self.count()):
            if self.item(intIndex).data(Qt.ItemDataRole.UserRole) == strPageId:
                self.setCurrentRow(intIndex)
                return
        # A result of the search that is not in the list any more still belongs to a page.
        if ":" in strPageId:
            self.select(strPageId.partition(":")[0])

    def _changed(self, objItem: QListWidgetItem | None, _varOld: object) -> None:
        """Passes on which page was chosen."""
        if objItem is not None and (strPageId := objItem.data(Qt.ItemDataRole.UserRole)):
            self.sigChosen.emit(strPageId)


class Tabs(QWidget):
    """A segmented control: a short row of choices that swap what is shown under them."""

    sigChosen = Signal(int)

    def __init__(self, lstNames: Sequence[str]) -> None:
        """Puts the tabs in a row."""
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(3, 3, 3, 3)
        layMain.setSpacing(2)
        self._lstButtons: list[Tab] = []
        for intIndex, strName in enumerate(lstNames):
            btnItem = Tab(strName)
            btnItem.clicked.connect(lambda _blnOn=False, intIndex=intIndex: self.pick(intIndex))
            layMain.addWidget(btnItem)
            self._lstButtons.append(btnItem)
        self._lstButtons[0].setChecked(True)

    def pick(self, intIndex: int) -> None:
        """Opens a tab."""
        for intPosition, btnItem in enumerate(self._lstButtons):
            btnItem.setChecked(intPosition == intIndex)
        self.sigChosen.emit(intIndex)

    def rename(self, intIndex: int, strName: str) -> None:
        """Gives a tab another name."""
        if self._lstButtons[intIndex].text() != shown(strName):
            self._lstButtons[intIndex].setText(shown(strName))
            self._lstButtons[intIndex].updateGeometry()

    @property
    def current(self) -> int:
        """The tab that is open now."""
        return next(intIndex for intIndex, btnItem in enumerate(self._lstButtons) if btnItem.isChecked())

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the ground under the tabs."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(theme.color("field" if theme.objCurrent.dark else "raised"))
        pntCanvas.drawRoundedRect(QRectF(self.rect()), self.height() / 2, self.height() / 2)


class Tab(QAbstractButton):
    """One tab."""

    def __init__(self, strName: str) -> None:
        """Makes a tab that can also be used from the keyboard."""
        super().__init__()
        self.setText(shown(strName))
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        """Room for the name, more when fingers are used."""
        intWidth = QFontMetrics(theme.body_font(14, theme.QFont.Weight.DemiBold)).horizontalAdvance(self.text())
        return QSize(intWidth + 32, 38 if theme.blnTouch else 28)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the tab."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        blnChosen = self.isChecked()
        pntCanvas.setPen(QPen(theme.color("ink"), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        if blnChosen:
            pntCanvas.setBrush(theme.color("accent"))
        else:
            pntCanvas.setBrush(theme.color("hover", 110) if self.underMouse() else Qt.BrushStyle.NoBrush)
        if blnChosen or self.underMouse() or self.hasFocus():
            pntCanvas.drawRoundedRect(recBox, recBox.height() / 2, recBox.height() / 2)
        objWeight = theme.QFont.Weight.DemiBold if blnChosen else theme.QFont.Weight.Medium
        pntCanvas.setFont(theme.body_font(14, objWeight))
        pntCanvas.setPen(theme.color("on_accent" if blnChosen else "text"))
        pntCanvas.drawText(recBox, Qt.AlignmentFlag.AlignCenter, self.text())
