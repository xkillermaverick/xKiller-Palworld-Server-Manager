"""What holds rows together: cards, groups with a title, notices, and what stands where a list is empty."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import (
    Qt,
)
from PySide6.QtGui import (
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLayout,
    QVBoxLayout,
    QWidget,
)

from ...core.language import shown
from .. import theme
from .basics import EDGE, Broad, Icon, Tile, button, clear, label, paint_card, row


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
        elif isinstance(wgtItem, Broad):
            wgtItem.layout().setContentsMargins(
                *(wgtItem.tupEdge or (EDGE[0], 0 if blnJoined else EDGE[1], EDGE[2], EDGE[3]))
            )
        if blnJoined:
            self._setJoined.add(wgtItem)
        self._layColumn.addWidget(wgtItem)
        return wgtItem

    @property
    def blnNothing(self) -> bool:
        """Says if there is no line in it."""
        return self._layColumn.count() == 0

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
        paint_card(self)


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

    @property
    def blnNothing(self) -> bool:
        """Says if there is no line in the panel."""
        return self.pnlMain.blnNothing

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
        paint_card(self)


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
        if not isinstance(self.parent(), (Panel, Broad, Card)):
            paint_card(self)
