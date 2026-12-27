"""Controls shared by the pages."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import (
    QAbstractTableModel,
    QEasingCurve,
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QBoxLayout,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QScroller,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..core.language import shown
from . import faces, theme
from .flow import Flow

Index = QModelIndex | QPersistentModelIndex
# Room around each row of a panel: left, top, right, bottom.
EDGE = (16, 10, 16, 10)
# How round a card is.
ROUND = 12.0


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


def paint_card(wgtContent: QWidget, dblCorner: float = ROUND, strShade: str = "panel") -> QPainter:
    """The rounded card that everything sits on. The painter is given back for what goes on top."""
    pntCanvas = QPainter(wgtContent)
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(QPen(theme.color("hair"), 1))
    pntCanvas.setBrush(theme.color(strShade))
    pntCanvas.drawRoundedRect(QRectF(wgtContent.rect()).adjusted(0.5, 0.5, -0.5, -0.5), dblCorner, dblCorner)
    return pntCanvas


def clear(layMain: Any) -> None:
    """Takes everything out of a layout and deletes it."""
    while layMain.count():
        varItem = layMain.takeAt(0)
        if (wgtContent := varItem.widget()) is not None:
            wgtContent.setParent(None)
            wgtContent.deleteLater()
        elif (varInner := varItem.layout()) is not None:
            clear(varInner)


class Switch(QAbstractButton):
    """An on and off switch that works with the mouse, keyboard and screen readers."""

    def __init__(self, strName: str, blnOn: bool = False) -> None:
        """Makes a switch that can also be used from the keyboard."""
        super().__init__()
        self.setCheckable(True)
        self.setChecked(blnOn)
        self.setAccessibleName(shown(strName))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._dblPlace = 1.0 if blnOn else 0.0
        self._objMove = QPropertyAnimation(self, b"dblPlace", self)
        self._objMove.setDuration(120)
        self._objMove.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:
        """Room for the switch."""
        return QSize(44, 28)

    def _slide(self, blnOn: bool) -> None:
        """Lets the knob slide to its new place."""
        self._objMove.stop()
        if not self.isVisible():
            self.dblPlace = 1.0 if blnOn else 0.0
            return
        self._objMove.setEndValue(1.0 if blnOn else 0.0)
        self._objMove.start()

    def _get_place(self) -> float:
        """Where the knob is, from 0 to 1."""
        return self._dblPlace

    def _set_place(self, dblValue: float) -> None:
        """Moves the knob. The animation calls this."""
        self._dblPlace = dblValue
        self.update()

    dblPlace = QtProperty(float, _get_place, _set_place)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the switch."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(2, 3, 40, 22)
        blnOn = self.isChecked()
        pntCanvas.setOpacity(1.0 if self.isEnabled() else 0.4)
        # The outline keeps an off switch visible to people who cannot tell the grays apart.
        pntCanvas.setPen(Qt.PenStyle.NoPen if blnOn else QPen(theme.color("faint"), 1))
        pntCanvas.setBrush(theme.color("accent" if blnOn else "raised"))
        pntCanvas.drawRoundedRect(recBox if blnOn else recBox.adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        posSpot = QPointF(13 + 18 * self._dblPlace, 14)
        pntCanvas.setBrush(QColor(0, 0, 0, 50))
        pntCanvas.drawEllipse(posSpot + QPointF(0, 0.8), 9.4, 9.4)
        pntCanvas.setBrush(theme.color("on_accent") if blnOn else QColor("#FFFFFF"))
        pntCanvas.drawEllipse(posSpot, 9, 9)
        if self.hasFocus():
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("ink"), 2))
            pntCanvas.drawRoundedRect(QRectF(1, 1, 42, 26), 13, 13)


class Line(QWidget):
    """A setting: its name and explanation on the left, its control on the right, or below when it gets too narrow."""

    # With less room than this beside the control, a name would be cut into single letters.
    _ROOM = 130

    def __init__(
        self, strTitle: str, strText: str = "", wgtControl: QWidget | None = None, *, blnStacked: bool = False
    ) -> None:
        """Puts a name, an explanation and a control on one line."""
        super().__init__()
        self.wgtControl, self._blnStacked = wgtControl, blnStacked
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblName = label(strTitle, "name")
        layWords.addWidget(self.lblName)
        self.lblHelp = label(strText, "soft")
        self.lblHelp.setVisible(bool(strText))
        layWords.addWidget(self.lblHelp)
        if blnStacked:
            layOuter: QHBoxLayout | QVBoxLayout = QVBoxLayout(self)
            layOuter.setSpacing(7)
            layOuter.addLayout(layWords)
            if wgtControl is not None:
                layOuter.addWidget(wgtControl)
        else:
            layOuter = QHBoxLayout(self)
            layOuter.setSpacing(24)
            layOuter.addLayout(layWords, 1)
            if wgtControl is not None:
                layOuter.addWidget(wgtControl, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layOuter.setContentsMargins(*EDGE)
        if wgtControl is not None:
            self.lblName.setBuddy(wgtControl)
            if not wgtControl.accessibleName():
                wgtControl.setAccessibleName(shown(strTitle))
            if strText:
                wgtControl.setAccessibleDescription(shown(strText))

    def resizeEvent(self, _evtQt: QResizeEvent) -> None:
        """Puts the control under the words, or back beside them."""
        if self._blnStacked or self.wgtControl is None:
            return
        intControl = max(self.wgtControl.minimumWidth(), self.wgtControl.sizeHint().width())
        intControl = min(intControl, self.wgtControl.maximumWidth())
        blnBelow = self.width() - EDGE[0] - EDGE[2] - 24 - intControl < self._ROOM
        enmWay = QBoxLayout.Direction.TopToBottom if blnBelow else QBoxLayout.Direction.LeftToRight
        if self.layout().direction() is not enmWay:
            self.layout().setDirection(enmWay)
            self.layout().setSpacing(7 if blnBelow else 24)


class Radio(QAbstractButton):
    """The round mark in front of one of several choices."""

    def __init__(self, strName: str) -> None:
        """Makes a mark that can also be used from the keyboard."""
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(shown(strName))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        """Room for the mark and the ring that shows the keyboard is here."""
        return QSize(26, 26)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints an empty ring, or a full one with a dot when it is chosen."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setOpacity(1.0 if self.isEnabled() else 0.4)
        posMiddle, blnOn = QPointF(13, 13), self.isChecked()
        pntCanvas.setPen(Qt.PenStyle.NoPen if blnOn else QPen(theme.color("faint"), 1.5))
        pntCanvas.setBrush(theme.color("accent" if blnOn else "raised"))
        pntCanvas.drawEllipse(posMiddle, 9.5, 9.5)
        if blnOn:
            pntCanvas.setBrush(theme.color("on_accent"))
            pntCanvas.drawEllipse(posMiddle, 3.8, 3.8)
        if self.hasFocus():
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("ink"), 2))
            pntCanvas.drawEllipse(posMiddle, 12, 12)


class Option(QWidget):
    """One of several choices: its mark, its name and explanation, and a word about it. The whole line can be pressed."""

    def __init__(self, strTitle: str, strText: str, fncPicked: Callable[[], object]) -> None:
        """Puts the parts on one line."""
        super().__init__()
        self.chkMark = Radio(strTitle)
        self.chkMark.setAccessibleDescription(shown(strText))
        self.chkMark.clicked.connect(lambda: fncPicked())
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblName = label(strTitle, "name")
        self.lblHelp = label(strText, "soft")
        layWords.addWidget(self.lblName)
        layWords.addWidget(self.lblHelp)
        self.lblWord = label("", "soft")
        self.lblWord.setWordWrap(False)
        layOuter = QHBoxLayout(self)
        layOuter.setSpacing(12)
        layOuter.setContentsMargins(EDGE[0] - 4, *EDGE[1:])
        layOuter.addWidget(self.chkMark, 0, Qt.AlignmentFlag.AlignVCenter)
        layOuter.addLayout(layWords, 1)
        layOuter.addSpacing(12)
        layOuter.addWidget(self.lblWord, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def tell(self, strWord: str, strRole: str = "soft") -> None:
        """Shows a word about the choice, for example that it is in use."""
        self.lblWord.setText(shown(strWord))
        set_role(self.lblWord, strRole)

    def mouseReleaseEvent(self, evtQt: QMouseEvent) -> None:
        """Pressing anywhere on the line picks it."""
        if evtQt.button() == Qt.MouseButton.LeftButton and self.rect().contains(evtQt.position().toPoint()):
            self.chkMark.click()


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


class Tile(QWidget):
    """A white icon on a colored square, as in the Mac's settings. Only for finding things by eye."""

    def __init__(self, strName: str, strShade: str, intSize: int = 28) -> None:
        """A white icon on a colored square."""
        super().__init__()
        self._strName, self._strShade = strName, strShade
        self.setFixedSize(intSize, intSize)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the square and the icon."""
        theme.draw_tile(QPainter(self), QRectF(self.rect()), self._strName, self._strShade)

    def show_as(self, strName: str, strShade: str) -> None:
        """Shows another icon."""
        self._strName, self._strShade = strName, strShade
        self.update()


class Door(QAbstractButton):
    """A line that opens something: its picture, its name and explanation, and an arrow."""

    def __init__(self, strIcon: str, strShade: str, strTitle: str, strText: str, fncOpen: Callable[[], object]) -> None:
        """Puts the parts on one line. The whole line can be pressed."""
        super().__init__()
        self.setAccessibleName(shown(strTitle))
        self.setAccessibleDescription(shown(strText))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblName, self.lblHelp = label(strTitle, "name"), label(strText, "soft")
        layWords.addWidget(self.lblName)
        layWords.addWidget(self.lblHelp)
        layOuter = QHBoxLayout(self)
        layOuter.setSpacing(14)
        layOuter.setContentsMargins(EDGE[0] - 2, EDGE[1] + 2, EDGE[2], EDGE[3] + 2)
        layOuter.addWidget(Tile(strIcon, strShade, 34), 0, Qt.AlignmentFlag.AlignVCenter)
        layOuter.addLayout(layWords, 1)
        layOuter.addWidget(Icon("chevron-right", "faint", 18), 0, Qt.AlignmentFlag.AlignVCenter)
        for wgtPart in self.findChildren(QWidget):
            wgtPart.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        objRule = self.sizePolicy()
        objRule.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
        # A button is never made lower than its hint, which is made for a very narrow one. Its page would be too long.
        objRule.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        objRule.setHeightForWidth(True)
        self.setSizePolicy(objRule)
        self.clicked.connect(lambda: fncOpen())

    def tell(self, strText: str) -> None:
        """Changes the explanation, for example to say how something is now."""
        self.lblHelp.setText(shown(strText))
        self.setAccessibleDescription(shown(strText))

    def sizeHint(self) -> QSize:
        """As large as what is in it."""
        return self.layout().sizeHint()

    def hasHeightForWidth(self) -> bool:
        """The explanation wraps, so the height depends on the width."""
        return True

    def heightForWidth(self, intWidth: int) -> int:
        """The height at a width."""
        return self.layout().heightForWidth(intWidth)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Shows where the mouse or the keyboard is."""
        if not (self.underMouse() or self.hasFocus() or self.isDown()):
            return
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setBrush(theme.color("raised"))
        pntCanvas.setPen(QPen(theme.color("accent"), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(5, 2, -5, -2), 9, 9)


class Panel(QWidget):
    """Rows that belong together, with a thin line between them. A plain one sits inside another panel."""

    def __init__(self, *, blnPlain: bool = False) -> None:
        """Starts an empty panel."""
        super().__init__()
        self._blnPlain = blnPlain
        self._layColumn = QVBoxLayout(self)
        self._layColumn.setContentsMargins(0, 0, 0, 0) if blnPlain else self._layColumn.setContentsMargins(0, 3, 0, 3)
        self._layColumn.setSpacing(0)
        self._setJoined: set[QWidget] = set()

    def add(self, wgtItem: QWidget, *, blnJoined: bool = False) -> QWidget:
        """``joined`` leaves out the line above, for something that belongs to the row before it."""
        if isinstance(wgtItem, QLabel):
            wgtItem.setContentsMargins(EDGE[0], 0 if blnJoined else EDGE[1], EDGE[2], EDGE[3])
        elif isinstance(wgtItem, (Table, Picked)):
            wgtItem.layout().setContentsMargins(EDGE[0], 0 if blnJoined else EDGE[1], EDGE[2], EDGE[3])
        if blnJoined:
            self._setJoined.add(wgtItem)
        self._layColumn.addWidget(wgtItem)
        return wgtItem

    def empty(self) -> None:
        """Takes every line out."""
        self._setJoined.clear()
        clear(self._layColumn)

    def add_row(self, *varItems: QWidget | int, intSpacing: int = 8, blnJoined: bool = True) -> QLayout:
        """Adds several things beside each other."""
        wgtHolder = QWidget()
        layMain = row(*varItems, intSpacing=intSpacing)
        layMain.setContentsMargins(EDGE[0], 1 if blnJoined else EDGE[1], EDGE[2], EDGE[3] + 2)
        wgtHolder.setLayout(layMain)
        self.add(wgtHolder, blnJoined=blnJoined)
        return layMain

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the panel and a thin line between its rows."""
        pntCanvas = QPainter(self) if self._blnPlain else paint_card(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        pntCanvas.setPen(QPen(theme.color("hair"), 1))
        lstShown = [
            wgtItem
            for intIndex in range(self._layColumn.count())
            if not (wgtItem := self._layColumn.itemAt(intIndex).widget()).isHidden()
        ]
        # Inside another panel the first row also needs a line, to part it from the switch above.
        for wgtItem in lstShown[0 if self._blnPlain else 1 :]:
            if wgtItem not in self._setJoined and wgtItem.height():
                pntCanvas.drawLine(EDGE[0], wgtItem.y(), self.width(), wgtItem.y())


class Section(QWidget):
    """A heading with rows under it."""

    def __init__(self, strTitle: str = "", strText: str = "", wgtSide: QWidget | None = None) -> None:
        """Starts a part of a page with a title and an explanation."""
        super().__init__()
        self.layOuter = QVBoxLayout(self)
        self.layOuter.setContentsMargins(0, 0, 0, 0)
        self.layOuter.setSpacing(4)
        if strTitle:
            layTop = QHBoxLayout()
            layTop.setSpacing(16)
            layTop.addWidget(label(strTitle, "section"), 1)
            if wgtSide is not None:
                layTop.addWidget(wgtSide)
            self.layOuter.addLayout(layTop)
        if strText:
            self.layOuter.addWidget(label(strText, "soft"))

    def add(self, wgtItem: QWidget) -> QWidget:
        """Adds something under the title."""
        self.layOuter.addWidget(wgtItem)
        return wgtItem

    def add_row(self, *varItems: QWidget | int, intSpacing: int = 8) -> QLayout:
        """Adds several things beside each other."""
        layMain = row(*varItems, intSpacing=intSpacing)
        layMain.setContentsMargins(0, 6, 0, 6)
        self.layOuter.addLayout(layMain)
        return layMain


class Card(Section):
    """A heading and what belongs to it, together on one card."""

    def __init__(self, strTitle: str = "", strText: str = "", wgtSide: QWidget | None = None) -> None:
        """Starts a section inside its own card."""
        super().__init__(strTitle, strText, wgtSide)
        self.layOuter.setContentsMargins(18, 15, 18, 16)
        self.layOuter.setSpacing(6)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card."""
        paint_card(self, 16)


class Group(Section):
    """A heading with its rows in a panel."""

    def __init__(
        self, strTitle: str = "", strText: str = "", wgtSide: QWidget | None = None, *, blnPlain: bool = False
    ) -> None:
        """Starts a section with a panel under it."""
        super().__init__(strTitle, strText, wgtSide)
        self.pnlMain = Panel(blnPlain=blnPlain)
        if strTitle or strText:
            self.layOuter.addSpacing(6)
        self.layOuter.addWidget(self.pnlMain)

    def add(self, wgtItem: QWidget, *, blnJoined: bool = False) -> QWidget:
        """Adds a line to the panel."""
        return self.pnlMain.add(wgtItem, blnJoined=blnJoined)

    def add_row(self, *varItems: QWidget | int, intSpacing: int = 8, blnJoined: bool = True) -> QLayout:
        """Adds several things beside each other to the panel."""
        return self.pnlMain.add_row(*varItems, intSpacing=intSpacing, blnJoined=blnJoined)

    def empty(self) -> None:
        """Takes every line out of the panel."""
        self.pnlMain.empty()


class Banner(QWidget):
    """One thing that needs attention, with the button that deals with it."""

    def __init__(self) -> None:
        """Starts an empty message with room for two buttons."""
        super().__init__()
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(14, 11, 12, 11)
        layMain.setSpacing(12)
        self.wgtIcon = Tile("info", "blue")
        layMain.addWidget(self.wgtIcon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.lblWords = label()
        layMain.addWidget(self.lblWords, 1)
        self.btnFirst = button("", strKind="primary")
        self.btnSecond = button("")
        layMain.addWidget(self.btnSecond)
        layMain.addWidget(self.btnFirst)
        self._lstActions: list[Callable[[], object]] = []
        self.btnFirst.clicked.connect(lambda: self._lstActions[0]())
        self.btnSecond.clicked.connect(lambda: self._lstActions[1]())
        self.hide()

    def show_for(self, strText: str, *tupActions: tuple[str, Callable[[], object]]) -> None:
        """Shows a message with the buttons that belong to it."""
        self.lblWords.setText(shown(strText))
        self._lstActions = [fncAction for _, fncAction in tupActions]
        for btnItem, fncChoice in zip((self.btnFirst, self.btnSecond), (*tupActions, None, None), strict=False):
            btnItem.setVisible(fncChoice is not None)
            if fncChoice is not None:
                btnItem.setText(shown(fncChoice[0]))
        self.show()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card behind the message."""
        paint_card(self, 14)


class Page(QScrollArea):
    """A scrolling page. ``refresh`` runs only while the page is on screen."""

    WIDTH = 1240
    blnUnsaved = False

    def __init__(self, strTitle: str, strText: str = "") -> None:
        """Starts a page that scrolls when it does not fit."""
        super().__init__()
        self.setObjectName("page")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        wgtHolder = QWidget()
        wgtHolder.setObjectName("content")
        layOuter = QHBoxLayout(wgtHolder)
        layOuter.setContentsMargins(10, 18, 10, 24)
        wgtColumn = QWidget()
        wgtColumn.setMaximumWidth(self.WIDTH)
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        layOuter.addWidget(wgtColumn, 1000)
        layOuter.addStretch(1)
        self.layBody = QVBoxLayout(wgtColumn)
        self.layBody.setContentsMargins(0, 0, 0, 0)
        self.layBody.setSpacing(26)
        self.layTop = QHBoxLayout()
        self.layTop.setSpacing(10)
        self.lblTitle = label(strTitle, "title", blnWrap=False)
        self.layTop.addWidget(self.lblTitle, 1)
        self.lblText = label("", "soft")
        self.set_text(strText)
        if strTitle:
            layWords = QVBoxLayout()
            layWords.setSpacing(3)
            layWords.addLayout(self.layTop)
            layWords.addWidget(self.lblText)
            self.layBody.addLayout(layWords)
        self.setWidget(wgtHolder)

    def set_text(self, strText: str) -> None:
        """Changes the sentence under the title."""
        self.lblText.setText(shown(strText))
        self.lblText.setVisible(bool(strText))

    def add(self, wgtItem: QWidget) -> QWidget:
        """Adds a part under the last one."""
        self.layBody.addWidget(wgtItem)
        return wgtItem

    def finish(self) -> None:
        """Fills the rest of the page, so that everything stays at the top."""
        self.layBody.addStretch(1)

    def shown(self) -> None:
        """The page came on screen."""

    def hidden(self) -> None:
        """The page left the screen, so timers and watchers should stop."""

    def refresh(self) -> None:
        """New readings are available."""

    def show_detail(self, strName: str) -> None:
        """A search result was chosen, so bring that part of the page into view."""
        for wgtLine in self.findChildren(Line):
            if wgtLine.lblName.text() == shown(strName) and wgtLine.isVisibleTo(self):
                self.widget().layout().activate()
                self.verticalScrollBar().setValue(max(0, wgtLine.mapTo(self.widget(), wgtLine.rect().topLeft()).y() - 40))
                if wgtLine.wgtControl is not None:
                    wgtLine.wgtControl.setFocus(Qt.FocusReason.ShortcutFocusReason)
                return


class Pane(QWidget):
    """What belongs to one tab."""

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__()
        self.layColumn = QVBoxLayout(self)
        self.layColumn.setContentsMargins(0, 0, 0, 0)
        self.layColumn.setSpacing(12)

    def heightForWidth(self, intWidth: int) -> int:
        """The height it needs at a width. Nothing while another tab is open, or the tallest tab would stretch them all."""
        wgtStack = self.parentWidget()
        if isinstance(wgtStack, QStackedWidget) and wgtStack.currentWidget() is not self:
            return 0
        return super().heightForWidth(intWidth)


class Panes(QStackedWidget):
    """The panes of several tabs. It is only as tall as the open one, so a short tab never scrolls."""

    def __init__(self, wgtTabs: Tabs, lstBuild: Sequence[Callable[[Pane], None]]) -> None:
        """Has every pane built, and follows the tabs."""
        super().__init__()
        for fncBuild in lstBuild:
            wgtPane = Pane()
            fncBuild(wgtPane)
            wgtPane.layColumn.addStretch(1)
            self.addWidget(wgtPane)
        wgtTabs.sigChosen.connect(self.setCurrentIndex)
        self.currentChanged.connect(self._follow)
        self._follow(self.currentIndex())

    def _follow(self, intCurrent: int) -> None:
        """Lets only the open pane decide about the height, and starts at the top of it."""
        for intIndex in range(self.count()):
            enmRule = QSizePolicy.Policy.Preferred if intIndex == intCurrent else QSizePolicy.Policy.Ignored
            self.widget(intIndex).setSizePolicy(QSizePolicy.Policy.Preferred, enmRule)
        self.updateGeometry()
        wgtAbove = self.parentWidget()
        while wgtAbove is not None:
            if isinstance(wgtAbove, Page):
                wgtAbove.verticalScrollBar().setValue(0)
                return
            wgtAbove = wgtAbove.parentWidget()

    def _measure(self, sizWhole: QSize) -> QSize:
        """The width of the widest pane, with the height of the open one."""
        wgtOpen = self.currentWidget()
        return QSize(sizWhole.width(), wgtOpen.sizeHint().height()) if wgtOpen is not None else sizWhole

    def sizeHint(self) -> QSize:
        """How big it would like to be."""
        return self._measure(super().sizeHint())

    def minimumSizeHint(self) -> QSize:
        """How small it can be."""
        wgtOpen = self.currentWidget()
        sizWhole = super().minimumSizeHint()
        return QSize(sizWhole.width(), wgtOpen.minimumSizeHint().height()) if wgtOpen is not None else sizWhole

    def hasHeightForWidth(self) -> bool:
        """Texts wrap, so the height depends on the width."""
        return True

    def heightForWidth(self, intWidth: int) -> int:
        """The height the open pane needs at a width."""
        wgtOpen = self.currentWidget()
        if wgtOpen is None:
            return 0
        intHigh = wgtOpen.heightForWidth(intWidth)
        return intHigh if intHigh >= 0 else wgtOpen.sizeHint().height()


class SaveBar(QWidget):
    """Stays at the bottom of a page while it has changes that are not saved."""

    HEIGHT = 54
    GAP = 10

    def __init__(self, frmPage: Page, fncSave: Callable[[], object], fncDiscard: Callable[[], object]) -> None:
        """Prepares the bar that floats at the bottom while there are unsaved changes."""
        super().__init__(frmPage)
        self._frmPage = frmPage
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(20, 8, 12, 8)
        layMain.setSpacing(8)
        self.lblWords = label("", "name")
        layMain.addWidget(self.lblWords, 1)
        layMain.addWidget(button("Discard", fncDiscard))
        layMain.addWidget(button("Save changes", fncSave, "primary"))
        frmPage.installEventFilter(self)
        self.hide()

    def show_for(self, strText: str) -> None:
        """Shows the bar with these words, or hides it when there are none."""
        self.lblWords.setText(shown(strText))
        self.setVisible(bool(strText))
        self._frmPage.setViewportMargins(0, 0, 0, self.HEIGHT + self.GAP * 2 if strText else 0)
        self._fit()

    def _fit(self) -> None:
        """Puts the bar at the bottom of the page."""
        intWide = min(self._frmPage.width() - 20, self._frmPage.WIDTH)
        self.setGeometry(10, self._frmPage.height() - self.HEIGHT - self.GAP, intWide, self.HEIGHT)
        self.raise_()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the bar."""
        paint_card(self, self.HEIGHT / 2, "raised" if theme.objCurrent.dark else "panel")

    def eventFilter(self, objWatched: QObject, evtQt: QEvent) -> bool:
        """Moves the bar along when the page changes size."""
        if objWatched is self._frmPage and evtQt.type() == QEvent.Type.Resize:
            self._fit()
        return False


ICON = Qt.ItemDataRole.UserRole + 1
SHADE = Qt.ItemDataRole.UserRole + 2
NOTE = Qt.ItemDataRole.UserRole + 3
# How wide the badge of a player is in a table.
FACE = 24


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


class Table(QWidget):
    """A sortable list, as tall as its rows until it reaches ``height``. Empty, it says what to do instead."""

    sigPicked = Signal()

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


class Empty(QWidget):
    """Stands where a list would be, and says why there is nothing in it yet."""

    def __init__(self, strIcon: str, strText: str) -> None:
        """Shows an icon and a sentence where a list would be."""
        super().__init__()
        layColumn = QVBoxLayout(self)
        layColumn.setContentsMargins(24, 30, 24, 32)
        layColumn.setSpacing(10)
        layColumn.addWidget(Icon(strIcon, "faint", intSize=34), 0, Qt.AlignmentFlag.AlignHCenter)
        self._lblWords = label(strText, "soft")
        self._lblWords.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layColumn.addWidget(self._lblWords)

    def setText(self, strText: str) -> None:
        """Shows another sentence."""
        self._lblWords.setText(shown(strText))

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card, unless this is already inside one."""
        if not isinstance(self.parent(), (Panel, Table, Card)):
            paint_card(self)


class Picked(QWidget):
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


class Ask(QDialog):
    """A question whose buttons say exactly what will happen."""

    def __init__(self, wgtParent: QWidget, strTitle: str, strText: str, strAction: str, *, blnDanger: bool = False) -> None:
        """Prepares a question with two buttons. The safe one is chosen when it is dangerous."""
        super().__init__(wgtParent)
        self.setWindowTitle(shown(strTitle))
        self.setMinimumWidth(460)
        self.layBody = QVBoxLayout(self)
        self.layBody.setContentsMargins(26, 22, 26, 20)
        self.layBody.setSpacing(12)
        self.layBody.addWidget(label(strTitle, "section"))
        if strText:
            self.layBody.addWidget(label(strText, "soft"))
        self.layFields = QVBoxLayout()
        self.layFields.setSpacing(6)
        self.layBody.addLayout(self.layFields)
        self.lblProblem = label("", "bad")
        self.lblProblem.hide()
        self.layBody.addWidget(self.lblProblem)
        self.btnBack = btnBack = button("Cancel", self.reject)
        self.btnGo = button(strAction, self.accept, "destroy" if blnDanger else "primary")
        self.layBody.addSpacing(6)
        self.layBody.addLayout(row(1, btnBack, self.btnGo))
        if blnDanger:
            btnBack.setDefault(True)
            btnBack.setFocus()
        else:
            self.btnGo.setDefault(True)

    def exec(self) -> int:
        """Freed once answered, so questions do not pile up in memory."""
        # Qt guesses the height of wrapped text from a narrow window, which leaves gaps in a wide one.
        self.ensurePolished()
        self.layBody.activate()
        intWide = max(self.minimumWidth(), self.layBody.minimumSize().width())
        self.resize(
            intWide, self.layBody.heightForWidth(intWide) if self.layBody.hasHeightForWidth() else self.sizeHint().height()
        )
        intAnswer = super().exec()
        self.deleteLater()
        return intAnswer

    @classmethod
    def sure(cls, wgtParent: QWidget, strTitle: str, strText: str, strAction: str, *, blnDanger: bool = False) -> bool:
        """Asks and says if the answer was yes."""
        return cls(wgtParent, strTitle, strText, strAction, blnDanger=blnDanger).exec() == QDialog.DialogCode.Accepted

    @classmethod
    def words(
        cls,
        wgtParent: QWidget,
        strTitle: str,
        strText: str,
        strAction: str,
        strStart: str = "",
        strHint: str = "",
        **varMore: Any,
    ) -> str | None:
        """Ask for one line of text. None means the user backed out."""
        objDialog = cls(wgtParent, strTitle, strText, strAction, **varMore)
        txtField = QLineEdit(strStart)
        txtField.setPlaceholderText(shown(strHint))
        txtField.setAccessibleName(shown(strTitle))
        txtField.setMaxLength(300)
        objDialog.layFields.addWidget(txtField)
        txtField.setFocus()
        return txtField.text().strip() if objDialog.exec() == QDialog.DialogCode.Accepted else None


class Chart(QWidget):
    """A reading with its history under it. It redraws only when it is given new readings."""

    def __init__(self, strTitle: str, strShade: str = "blue", strIcon: str = "", *, blnWhole: bool = False) -> None:
        """Starts an empty graph."""
        super().__init__()
        self._strTitle, self._strShade, self._strIcon = strTitle, strShade, strIcon
        self._strReading = ""
        self._lstPoints: list[tuple[float, float]] = []
        self._dblTop = 1.0
        self._blnWhole = blnWhole
        self._fncDescribe: Callable[[float], str] = lambda dblValue: f"{dblValue:g}"
        self.setFixedHeight(132)
        self.setMinimumWidth(150)
        self.setMouseTracking(True)
        self._dblMouse: float | None = None
        self.setAccessibleName(shown(strTitle))

    def show_values(
        self, lstPoints: Sequence[tuple[float, float]], strReading: str, dblTop: float, fncDescribe: Callable[[float], str]
    ) -> None:
        """Shows other values, at most two for every point on the screen."""
        # Two points for each pixel is plenty, however long the history is.
        intStep = max(1, len(lstPoints) // max(200, self.width() * 2))
        self._lstPoints = list(lstPoints[::intStep])
        if lstPoints and self._lstPoints[-1] != lstPoints[-1]:
            self._lstPoints.append(lstPoints[-1])
        self._strReading, self._dblTop, self._fncDescribe = strReading, max(dblTop, 1e-6), fncDescribe
        self.setAccessibleDescription(shown(strReading))
        self.update()

    def mouseMoveEvent(self, evtQt: Any) -> None:
        """Shows the value under the mouse."""
        self._dblMouse = evtQt.position().x()
        self.update()

    def leaveEvent(self, _evtQt: Any) -> None:
        """The mouse left, so the last value is shown again."""
        self._dblMouse = None
        self.update()

    def _line(self, lstSpots: Sequence[QPointF]) -> QPainterPath:
        """The line through the values, in steps when only whole numbers make sense."""
        shpLine = QPainterPath(lstSpots[0])
        for posBefore, posSpot in itertools.pairwise(lstSpots):
            if self._blnWhole:
                shpLine.lineTo(QPointF(posSpot.x(), posBefore.y()))
            shpLine.lineTo(posSpot)
        return shpLine

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the title, the line and the value."""
        pntCanvas = paint_card(self, 16)
        intWide, intHigh = self.width(), self.height()
        dblLeft = 14.0
        if self._strIcon:
            theme.draw_tile(pntCanvas, QRectF(14, 13, 22, 22), self._strIcon, self._strShade)
            dblLeft = 44.0
        recPlot = QRectF(1, 78, intWide - 2, intHigh - 79)
        strReading, dblMoment = self._strReading, None
        if len(self._lstPoints) >= 2:
            dblFirst, dblLast = self._lstPoints[0][0], self._lstPoints[-1][0]
            dblSpan = max(dblLast - dblFirst, 1.0)
            lstSpots = [
                QPointF(
                    recPlot.left() + (dblAt - dblFirst) / dblSpan * recPlot.width(),
                    recPlot.bottom() - 3 - min(dblValue / self._dblTop, 1.0) * (recPlot.height() - 5),
                )
                for dblAt, dblValue in self._lstPoints
            ]
            shpLine = self._line(lstSpots)
            shpArea = QPainterPath(shpLine)
            shpArea.lineTo(recPlot.bottomRight())
            shpArea.lineTo(recPlot.bottomLeft())
            shpArea.closeSubpath()
            shpCard = QPainterPath()
            shpCard.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 15, 15)
            brsFill = QLinearGradient(recPlot.topLeft(), recPlot.bottomLeft())
            brsFill.setColorAt(0, theme.color(self._strShade, 105))
            brsFill.setColorAt(1, theme.color(self._strShade, 14))
            pntCanvas.save()
            pntCanvas.setClipPath(shpCard)
            pntCanvas.fillPath(shpArea, brsFill)
            brsPen = QPen(
                theme.color(self._strShade), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
            )
            pntCanvas.setPen(brsPen)
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.drawPath(shpLine)
            if self._dblMouse is not None:
                dblMouse = self._dblMouse
                intNearest = min(range(len(lstSpots)), key=lambda intIndex: abs(lstSpots[intIndex].x() - dblMouse))
                dblMoment = self._lstPoints[intNearest][0]
                strReading = self._fncDescribe(self._lstPoints[intNearest][1])
                pntCanvas.setPen(QPen(theme.color("text", 120), 1))
                pntCanvas.drawLine(
                    QPointF(lstSpots[intNearest].x(), recPlot.top()), QPointF(lstSpots[intNearest].x(), recPlot.bottom())
                )
                pntCanvas.setPen(QPen(theme.color("panel"), 2))
                pntCanvas.setBrush(theme.color(self._strShade))
                pntCanvas.drawEllipse(lstSpots[intNearest], 5, 5)
            pntCanvas.restore()
        pntCanvas.setFont(theme.body_font(13, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("soft"))
        strHeading = self._strTitle
        if dblMoment is not None:
            from datetime import datetime

            from ..core.text import clock

            strHeading = clock(datetime.fromtimestamp(dblMoment))
        pntCanvas.drawText(QRectF(dblLeft, 13, intWide - dblLeft - 10, 22), Qt.AlignmentFlag.AlignVCenter, shown(strHeading))
        strBig, _, strSmall = shown(strReading).partition(" ")
        fntText = theme.display_font(26)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.drawText(QRectF(14, 40, intWide - 28, 32), Qt.AlignmentFlag.AlignVCenter, strBig)
        intAfter = 14 + QFontMetrics(fntText).horizontalAdvance(strBig) + 5
        pntCanvas.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("soft"))
        pntCanvas.drawText(
            QRectF(intAfter, 44, max(0.0, intWide - intAfter - 8), 26), Qt.AlignmentFlag.AlignVCenter, strSmall
        )
