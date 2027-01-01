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
from ..focus import framed
from .basics import Index

ICON = Qt.ItemDataRole.UserRole + 1
SHADE = Qt.ItemDataRole.UserRole + 2
NOTE = Qt.ItemDataRole.UserRole + 3
# Where a name begins: beside an icon, or in a list without icons.
BESIDE_ICON, ALONE = 42, 14


class NavDelegate(QStyledItemDelegate):
    """An icon and a name. How the chosen one is marked is a part of the look."""

    def _ground(self, pntCanvas: QPainter, recBox: QRectF, blnChosen: bool) -> None:
        """Paints what lies behind the chosen entry, or behind the one under the mouse."""
        objSkin = theme.objSkin
        dblCorner = min(float(objSkin.intRows), recBox.height() / 2)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        if not blnChosen:
            pntCanvas.setBrush(theme.color("raised", 120))
        elif objSkin.strChosen == "fill":
            pntCanvas.setBrush(theme.color("accent"))
        elif objSkin.strChosen == "soft":
            pntCanvas.setBrush(theme.color("chosen"))
        else:
            pntCanvas.setBrush(theme.color("raised"))
        pntCanvas.drawRoundedRect(recBox, dblCorner, dblCorner)
        if blnChosen and objSkin.strChosen == "bar":
            pntCanvas.setBrush(theme.color("ink"))
            pntCanvas.drawRoundedRect(QRectF(recBox.left(), recBox.center().y() - 8, 3, 16), 1.5, 1.5)
        if blnChosen and framed(self.parent()):
            pntCanvas.setPen(QPen(theme.color("ink"), 1.5))
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.drawRoundedRect(recBox.adjusted(1, 1, -1, -1), max(0.0, dblCorner - 1), max(0.0, dblCorner - 1))

    def paint(self, pntCanvas: QPainter, objOption: QStyleOptionViewItem, objIndex: Index) -> None:
        """Paints one entry of the list at the side."""
        strText = objIndex.data(Qt.ItemDataRole.DisplayRole)
        if not strText:
            return
        pntCanvas.save()
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(objOption.rect).adjusted(0, 1, 0, -1)
        blnChosen = bool(objOption.state & QStyle.StateFlag.State_Selected)
        if blnChosen or objOption.state & QStyle.StateFlag.State_MouseOver:
            self._ground(pntCanvas, recBox, blnChosen)
        blnFilled = blnChosen and theme.objSkin.strChosen == "fill"
        blnTinted = blnChosen and theme.objSkin.strChosen == "soft"
        strShade = "on_accent" if blnFilled else "chosen_text" if blnTinted else "side_text"
        blnNarrow = self.parent().blnNarrow
        if strName := objIndex.data(ICON):
            self._icon(pntCanvas, recBox, strName, objIndex.data(SHADE) or "gray", strShade if blnChosen else "soft")
        if not blnNarrow:
            recWords = recBox.adjusted(BESIDE_ICON if strName else ALONE, 0, -8, 0)
            self._words(pntCanvas, recWords, str(strText), objIndex.data(NOTE), strShade, blnChosen)
        pntCanvas.restore()

    def _icon(self, pntCanvas: QPainter, recBox: QRectF, strName: str, strTile: str, strShade: str) -> None:
        """Paints the small picture: plain, or white on a colored tile."""
        intSize = 22 if theme.objSkin.strIcons == "colored" else 18
        dblAt = recBox.center().x() - intSize / 2 if self.parent().blnNarrow else recBox.left() + 21 - intSize / 2
        recIcon = QRectF(dblAt, recBox.center().y() - intSize / 2, intSize, intSize)
        if theme.objSkin.strIcons == "colored":
            theme.draw_tile(pntCanvas, recIcon, strName, strTile)
        else:
            pixIcon = theme.icon(strName, strShade, intSize, pntCanvas.device().devicePixelRatioF())
            pntCanvas.drawPixmap(recIcon.topLeft(), pixIcon)

    @staticmethod
    def _words(
        pntCanvas: QPainter, recArea: QRectF, strText: str, strNote: str | None, strShade: str, blnChosen: bool
    ) -> None:
        """Paints the name, and the line under it when the search found something on a page."""
        fntText = theme.body_font(14, theme.QFont.Weight.DemiBold if blnChosen else theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(theme.color(strShade))
        strWords = QFontMetrics(fntText).elidedText(strText, Qt.TextElideMode.ElideRight, int(recArea.width()))
        if not strNote:
            pntCanvas.drawText(recArea, Qt.AlignmentFlag.AlignVCenter, strWords)
            return
        recUpper = QRectF(recArea.left(), recArea.top() + 4, recArea.width(), 19)
        pntCanvas.drawText(recUpper, Qt.AlignmentFlag.AlignVCenter, strWords)
        pntCanvas.setFont(theme.body_font(12))
        pntCanvas.setPen(theme.color(strShade if blnChosen else "soft"))
        pntCanvas.drawText(recUpper.translated(0, 18), Qt.AlignmentFlag.AlignVCenter, strNote)

    def sizeHint(self, _objOption: QStyleOptionViewItem, objIndex: Index) -> QSize:
        """Room for one name, more when fingers are used."""
        intPlain = {"compact": 30, "roomy": 38}.get(theme.objSkin.strSpace, 34)
        return QSize(40, 46 if objIndex.data(NOTE) else 44 if theme.blnTouch else intPlain)


class Nav(QListWidget):
    """The list of pages at the side."""

    sigChosen = Signal(str)

    def __init__(self) -> None:
        """Starts an empty list."""
        super().__init__()
        # Only the icons, without their names.
        self.blnNarrow = False
        self.setItemDelegate(NavDelegate(self))
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListWidget { background: transparent; border: none; }")
        self.setAccessibleName(shown("Pages"))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.currentItemChanged.connect(self._changed)

    def fill(self, lstEntries: Sequence[tuple[str, ...]], strCurrent: str) -> None:
        """Each entry is its id and name, then if it has them its icon, the icon's color and a line under the name."""
        self.blockSignals(True)
        self.clear()
        for tupEntry in lstEntries:
            objItem = QListWidgetItem(shown(tupEntry[1]))
            objItem.setData(Qt.ItemDataRole.UserRole, tupEntry[0])
            for intRole, strValue in zip((ICON, SHADE, NOTE), tupEntry[2:], strict=False):
                objItem.setData(intRole, shown(strValue) if intRole == NOTE else strValue)
            if self.blnNarrow:
                objItem.setToolTip(shown(tupEntry[1]))
            self.addItem(objItem)
        self.blockSignals(False)
        self.select(strCurrent)

    @staticmethod
    def room(lstEntries: Sequence[tuple[str, ...]]) -> int:
        """How wide the list has to be for the longest name, with its icon and the space around it."""
        objLetters = QFontMetrics(theme.body_font(14, theme.QFont.Weight.DemiBold))
        intBegin = BESIDE_ICON if any(len(tupEntry) > 2 for tupEntry in lstEntries) else ALONE
        return intBegin + 12 + max((objLetters.horizontalAdvance(shown(tupEntry[1])) for tupEntry in lstEntries), default=0)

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
        self.intChosen = 0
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
        self.intChosen = intIndex
        self.sigChosen.emit(intIndex)

    def rename(self, intIndex: int, strName: str) -> None:
        """Gives a tab another name."""
        if self._lstButtons[intIndex].text() != shown(strName):
            self._lstButtons[intIndex].setText(shown(strName))
            self._lstButtons[intIndex].updateGeometry()

    def reveal(self, intIndex: int, blnOn: bool) -> None:
        """Shows or hides a tab that only sometimes has a meaning. The first one opens when the open one goes."""
        self._lstButtons[intIndex].setVisible(blnOn)
        if not blnOn and self.current == intIndex:
            self.pick(0)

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
        dblCorner = min(theme.objSkin.intButtons, self.height() / 2)
        pntCanvas.drawRoundedRect(QRectF(self.rect()), dblCorner, dblCorner)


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
        blnChosen, blnUnder = self.isChecked(), self.underMouse()
        dblCorner = max(0.0, min(theme.objSkin.intButtons - 2, recBox.height() / 2))
        pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else Qt.PenStyle.NoPen)
        if blnChosen:
            # The chosen one stands out from the ground like a key, so that color stays free for what matters.
            pntCanvas.setBrush(theme.color("hover" if theme.objCurrent.dark else "panel"))
        else:
            pntCanvas.setBrush(theme.color("hover", 90) if blnUnder else Qt.BrushStyle.NoBrush)
        if blnChosen or blnUnder or framed(self):
            pntCanvas.drawRoundedRect(recBox, dblCorner, dblCorner)
        objWeight = theme.QFont.Weight.DemiBold if blnChosen else theme.QFont.Weight.Medium
        pntCanvas.setFont(theme.body_font(14, objWeight))
        pntCanvas.setPen(theme.color("text" if blnChosen else "soft"))
        pntCanvas.drawText(recBox, Qt.AlignmentFlag.AlignCenter, self.text())
