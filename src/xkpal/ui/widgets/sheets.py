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
from .basics import button, label, paint_card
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
