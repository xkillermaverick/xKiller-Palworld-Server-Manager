"""A whole page, parts of it behind tabs, and the bar that asks to save."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import (
    QEvent,
    QObject,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QScroller,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.language import shown
from .. import theme
from .basics import GAP, button, label, paint_card
from .lines import Line
from .navigation import Tabs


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
        layOuter.setContentsMargins(0, 8, GAP, 24)
        wgtColumn = QWidget()
        wgtColumn.setMaximumWidth(self.WIDTH)
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        layOuter.addWidget(wgtColumn, 1000)
        layOuter.addStretch(1)
        self.layBody = QVBoxLayout(wgtColumn)
        self.layBody.setContentsMargins(0, 0, 0, 0)
        self.layBody.setSpacing(24)
        # The title with what belongs to it. The window shows it in its row at the top, where it stays while the page moves.
        self.wgtHead = QWidget()
        self.wgtHead.setObjectName("content")
        self.layTop = QHBoxLayout(self.wgtHead)
        self.layTop.setContentsMargins(0, 0, 0, 0)
        self.layTop.setSpacing(10)
        self.lblTitle = label(strTitle, "title", blnWrap=False)
        self.layTop.addWidget(self.lblTitle)
        self.layTop.addStretch(1)
        self._strHome = strTitle
        self._wgtHub: Tabs | None = None
        self._wgtOwn: Tabs | None = None
        self._layWords: QVBoxLayout | None = None
        self.lblText = label("", "soft")
        self.set_text(strText)
        if strTitle:
            self._layWords = QVBoxLayout()
            self._layWords.setSpacing(4)
            self._layWords.addWidget(self.wgtHead)
            self._layWords.addWidget(self.lblText)
            self.layBody.addLayout(self._layWords)
        else:
            self.wgtHead.setParent(self)
            self.wgtHead.hide()
        self.setWidget(wgtHolder)
        self._layOuter = layOuter
        # The content keeps its place when the scroll bar comes, so everything on the page lines up with what is above it.
        self.verticalScrollBar().rangeChanged.connect(self._make_room)

    def _make_room(self, _intFrom: int, intTo: int) -> None:
        """Takes the width of the scroll bar from the empty edge beside it."""
        intBar = self.verticalScrollBar().sizeHint().width() if intTo > 0 else 0
        objRoom = self._layOuter.contentsMargins()
        if objRoom.right() != max(0, GAP - intBar):
            objRoom.setRight(max(0, GAP - intBar))
            self._layOuter.setContentsMargins(objRoom)

    def lend_head(self) -> QWidget | None:
        """Hands out the title, for the row at the top of the window."""
        if self._layWords is None:
            return None
        self._layWords.removeWidget(self.wgtHead)
        self.wgtHead.installEventFilter(self)
        return self.wgtHead

    def take_head(self) -> None:
        """Takes the title back, before the row it was in goes away."""
        if self._layWords is not None and self._layWords.indexOf(self.wgtHead) < 0:
            self.wgtHead.removeEventFilter(self)
            self._layWords.insertWidget(0, self.wgtHead)

    def eventFilter(self, objWatched: QObject, evtQt: QEvent) -> bool:
        """Fits the tabs again when the row at the top has another width."""
        if objWatched is self.wgtHead and evtQt.type() == QEvent.Type.Resize:
            self._fit_hub()
        return super().eventFilter(objWatched, evtQt)

    def add_tabs(self, lstTabs: Sequence[str]) -> Tabs:
        """Gives the page tabs of its own. They stand beside the title, like the ones between pages."""
        self._wgtOwn = self._wgtHub = Tabs(lstTabs)
        self._wgtOwn.setAccessibleName(self.lblTitle.text())
        self.layTop.insertWidget(1, self._wgtOwn)
        self._fit_hub()
        return self._wgtOwn

    def join(self, strHub: str, lstTabs: Sequence[str], intOpen: int, fncOpen: Callable[[int], None]) -> None:
        """Shows it as one of several pages under a common name. The tabs beside the name open the others."""
        self._strHome = strHub
        self.lblTitle.setText(shown(strHub))
        if self._wgtOwn is not None:
            # The page has tabs too. They go below, since there is only one place beside the name.
            self.layTop.removeWidget(self._wgtOwn)
            self._layWords.removeWidget(self._wgtOwn)
            self.layBody.insertWidget(1, self._wgtOwn, 0, Qt.AlignmentFlag.AlignLeft)
        self._wgtHub = Tabs(lstTabs)
        self._wgtHub.pick(intOpen)
        self._wgtHub.sigChosen.connect(fncOpen)
        self._wgtHub.setAccessibleName(shown(strHub))
        self.layTop.insertWidget(1, self._wgtHub)
        self._fit_hub()

    def name(self, strName: str) -> None:
        """Gives the page the name that the user chose for it."""
        self._strHome = strName
        self.lblTitle.setText(shown(strName))

    def set_title(self, strTitle: str = "") -> None:
        """Changes the title while something else is open on the page. Without a name it gets its own one back."""
        self.lblTitle.setText(shown(strTitle or self._strHome))
        if self._wgtHub is not None:
            self._wgtHub.setVisible(not strTitle)

    def head_width(self) -> int:
        """The room that the title and its buttons need. Tabs do not count, as they can go to the next line."""
        lstParts = [self.layTop.itemAt(intIndex).widget() for intIndex in range(self.layTop.count())]
        return sum(
            wgtPart.sizeHint().width() + 10
            for wgtPart in lstParts
            if wgtPart is not None and wgtPart is not self._wgtHub and not wgtPart.isHidden()
        )

    def _fit_hub(self) -> None:
        """Puts the tabs beside the title, or below it when there is no room for both."""
        if self._wgtHub is None or self._layWords is None:
            return
        blnLent = self._layWords.indexOf(self.wgtHead) < 0
        intRoom = self.wgtHead.width() if blnLent else self.viewport().width() - GAP
        blnBeside = self.head_width() + self._wgtHub.sizeHint().width() <= intRoom
        if blnBeside != (self.layTop.indexOf(self._wgtHub) >= 0):
            if blnBeside:
                self._layWords.removeWidget(self._wgtHub)
                self.layTop.insertWidget(1, self._wgtHub)
            else:
                self.layTop.removeWidget(self._wgtHub)
                self._layWords.insertWidget(0 if blnLent else 1, self._wgtHub, 0, Qt.AlignmentFlag.AlignLeft)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Fits the tabs again after a change of size."""
        super().resizeEvent(evtQt)
        self._fit_hub()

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
        lstLines = [wgtLine for wgtLine in self.findChildren(Line) if wgtLine.lblName.text() == shown(strName)]
        for wgtLine in lstLines:
            # Its choices may be behind an arrow.
            wgtAbove = wgtLine.parentWidget()
            while wgtAbove is not None and wgtAbove is not self:
                if hasattr(wgtAbove, "reveal"):
                    wgtAbove.reveal()
                wgtAbove = wgtAbove.parentWidget()
            if wgtLine.isVisibleTo(self):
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


class Bar(QWidget):
    """A bar that floats at the bottom of a page, whatever is in it."""

    HEIGHT = 54

    def __init__(self, frmPage: Page) -> None:
        """Starts hidden."""
        super().__init__(frmPage)
        self._frmPage = frmPage
        self.layMain = QHBoxLayout(self)
        self.layMain.setContentsMargins(20, 8, 12, 8)
        self.layMain.setSpacing(8)
        frmPage.installEventFilter(self)
        self.hide()

    def show_when(self, blnOn: bool) -> None:
        """Shows the bar, and makes room for it under what is on the page, or takes both away."""
        self.setVisible(blnOn)
        self._frmPage.setViewportMargins(0, 0, 0, self.HEIGHT + GAP * 2 if blnOn else 0)
        self._fit()

    def _fit(self) -> None:
        """Puts the bar at the bottom of the page."""
        intWide = min(self._frmPage.width() - GAP, self._frmPage.WIDTH)
        self.setGeometry(0, self._frmPage.height() - self.HEIGHT - GAP, intWide, self.HEIGHT)
        self.raise_()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the bar."""
        paint_card(self, None, "raised" if theme.objCurrent.dark else "panel")

    def eventFilter(self, objWatched: QObject, evtQt: QEvent) -> bool:
        """Moves the bar along when the page changes size."""
        if objWatched is self._frmPage and evtQt.type() == QEvent.Type.Resize:
            self._fit()
        return False


class SaveBar(Bar):
    """Stays at the bottom of a page while it has changes that are not saved."""

    def __init__(self, frmPage: Page, fncSave: Callable[[], object], fncDiscard: Callable[[], object]) -> None:
        """Prepares the bar that floats at the bottom while there are unsaved changes."""
        super().__init__(frmPage)
        self.lblWords = label("", "name")
        self.layMain.addWidget(self.lblWords, 1)
        self.layMain.addWidget(button("Discard", fncDiscard))
        self.layMain.addWidget(button("Save changes", fncSave, "primary"))

    def show_for(self, strText: str) -> None:
        """Shows the bar with these words, or hides it when there are none."""
        self.lblWords.setText(shown(strText))
        self.show_when(bool(strText))
