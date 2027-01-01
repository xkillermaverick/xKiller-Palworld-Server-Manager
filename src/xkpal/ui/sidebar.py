"""The sidebar: the clan's logo, the search and the list of pages.

It is a card with names on a normal window, and a narrow strip of icons on a small one. Its order, its names and what is
left out of it are the user's own, see `core/arrangement.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QKeySequence, QMouseEvent, QPainter, QPaintEvent, QPen, QShortcut
from PySide6.QtWidgets import QAbstractButton, QMenu, QVBoxLayout, QWidget

from ..core import arrangement, brand
from ..core.language import Name, shown
from ..core.layout import WINDOWS
from . import branding, logo, pages, search, theme
from .focus import framed
from .widgets import Ask, Nav, Search, paint_card

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .window import Window

# The width of the strip, and the least and the most of the card. Longer names are cut off with dots.
NARROW, LEAST, MOST = 62, 204, 252
CLAN = Name("xKiller Clan")


class Logo(QAbstractButton):
    """The logo with its name, or only the logo where there is little room. A click opens a menu."""

    def __init__(self, frmWindow: Window) -> None:
        """Leaves room for both."""
        super().__init__()
        self.frmWindow, self.blnNarrow = frmWindow, False
        self.setFixedHeight(56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(shown("Menu"))
        self.mnuHome = QMenu(self)
        self.clicked.connect(self.unfold)

    def unfold(self) -> None:
        """Opens the menu below the logo."""
        self.mnuHome.clear()
        branding.fill(self.mnuHome, self.frmWindow)
        self.mnuHome.popup(self.mapToGlobal(QPoint(0, self.height() + 2)))

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the logo, the name and a small arrow."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or framed(self):
            pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else Qt.PenStyle.NoPen)
            pntCanvas.setBrush(theme.color("raised", 120))
            dblCorner = min(float(theme.objSkin.intRows), 14.0)
            pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(1, 5, -1, -4), dblCorner, dblCorner)
        intSize = 34
        intLeft = (self.width() - intSize) // 2 if self.blnNarrow else 6
        pntCanvas.drawPixmap(intLeft, 11, logo.picture(intSize, self.devicePixelRatioF()))
        if self.blnNarrow:
            return
        pntCanvas.drawPixmap(self.width() - 22, 21, theme.icon("chevron-down", "soft", 14, self.devicePixelRatioF()))
        recName = QRectF(50, 11, self.width() - 76, 18)
        for strWords, fntText, strShade in (
            (Name(brand.name(self.frmWindow.objEngine)) or CLAN, theme.display_font(15), "side_text"),
            (shown("Palworld servers"), theme.body_font(12), "soft"),
        ):
            pntCanvas.setPen(theme.color(strShade))
            pntCanvas.setFont(fntText)
            strFit = QFontMetrics(fntText).elidedText(strWords, Qt.TextElideMode.ElideRight, int(recName.width()))
            pntCanvas.drawText(recName, Qt.AlignmentFlag.AlignVCenter, strFit)
            recName.translate(0, 17)


class Lens(QAbstractButton):
    """Stands for the search box in the narrow strip. It opens the whole sidebar."""

    def __init__(self) -> None:
        """A round button with a magnifying glass."""
        super().__init__()
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(shown("Search"))
        self.setToolTip(shown("Search"))

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the magnifying glass."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        if self.underMouse() or framed(self):
            pntCanvas.setBrush(theme.color("raised", 120))
            dblCorner = min(float(theme.objSkin.intRows), self.height() / 2)
            pntCanvas.drawRoundedRect(QRectF(self.rect()), dblCorner, dblCorner)
        pixLens = theme.icon("search", "soft", 18, self.devicePixelRatioF())
        pntCanvas.drawPixmap((self.width() - 18) // 2, (self.height() - 18) // 2, pixLens)


class Sidebar(QWidget):
    """The card or the strip at the side of the window."""

    def __init__(self, frmWindow: Window) -> None:
        """Puts the logo, the search and the list under each other."""
        super().__init__()
        self.frmWindow = frmWindow
        self._blnSmall, self._blnPeek = False, False
        self._layDown = QVBoxLayout(self)
        self._layDown.setContentsMargins(9, 2, 9, 9)
        self._layDown.setSpacing(6)
        self._wgtLogo = Logo(frmWindow)
        self._layDown.addWidget(self._wgtLogo)
        self.txtFind = Search("Search")
        self.txtFind.setObjectName("find")
        self.txtFind.setToolTip(shown("Finds pages, features and world settings"))
        self.txtFind.textChanged.connect(lambda _: self.fill())
        self.txtFind.returnPressed.connect(self._open_first)
        self.txtFind.editingFinished.connect(self._done)
        # Typing starts with a click or with Ctrl+F. Until then the arrow keys belong to the page.
        self.txtFind.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        QShortcut(QKeySequence.StandardKey.Find, self, self.look_for)
        self._layDown.addWidget(self.txtFind)
        self._btnLens = Lens()
        self._btnLens.clicked.connect(self.look_for)
        self._layDown.addWidget(self._btnLens)
        self.tblNav = Nav()
        self.tblNav.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tblNav.customContextMenuRequested.connect(self._menu)
        self._layDown.addWidget(self.tblNav, 1)
        self.fill()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card behind it all."""
        paint_card(self, None, "side")

    def mousePressEvent(self, evtQt: QMouseEvent) -> None:
        """A click beside everything ends the search."""
        super().mousePressEvent(evtQt)
        self.txtFind.clearFocus()

    # Size

    def set_small(self, blnSmall: bool) -> None:
        """Shows only the icons, or the names as well."""
        if blnSmall != self._blnSmall:
            self._blnSmall, self._blnPeek = blnSmall, False
            self.fill()

    @property
    def _narrow(self) -> bool:
        """Says if it is the strip now. The search opens the whole one for a moment."""
        return self._blnSmall and not self._blnPeek

    def look_for(self) -> None:
        """Starts the search."""
        if self._narrow:
            self._blnPeek = True
            self.fill()
        self.txtFind.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.txtFind.selectAll()

    def _done(self) -> None:
        """The search box was left. Without words in it the strip comes back."""
        if self._blnPeek and not self.txtFind.text():
            self._blnPeek = False
            self.fill()

    def chosen(self) -> None:
        """A page was opened, so a search in the narrow strip is over."""
        if self._blnPeek:
            self._blnPeek = False
            self.txtFind.clear()
            self.fill()

    # The list

    def _entries(self) -> list[tuple[str, str, str, str]]:
        """The entries there are for this server, in the user's order and with the user's names."""
        objEngine = self.frmWindow.objEngine
        objInterface = objEngine.settings.objInterface
        return [
            (strHub, arrangement.name(objInterface, strHub), *pages.HUBS[strHub])
            for strHub in arrangement.pages(objInterface)
            if self.behind(strHub)
        ]

    def behind(self, strHub: str) -> list[pages.Entry]:
        """The pages behind one entry that make sense for this server."""
        objEngine = self.frmWindow.objEngine
        # Wine runs the server for Windows on other systems too, and a container the one for Linux on Windows.
        blnWindows = objEngine.objLayout.blnWindows if objEngine.objLayout is not None else WINDOWS
        return pages.of_hub(strHub, blnDistant=objEngine.distant, blnWindows=blnWindows)

    def fill(self) -> None:
        """Fills the list, or shows what the search found."""
        strWords = self.txtFind.text().lower().split()
        lstListed: Sequence[tuple[str, ...]] = self._entries()
        blnNarrow = self._narrow
        # The names are longer in some languages. A little more room is better than names that are cut off.
        self.setFixedWidth(NARROW if blnNarrow else min(max(LEAST, self.tblNav.room(lstListed) + 24), MOST))
        self._wgtLogo.blnNarrow = self.tblNav.blnNarrow = blnNarrow
        self.txtFind.setVisible(not blnNarrow)
        self._btnLens.setVisible(blnNarrow)
        if strWords:
            objGuard = self.frmWindow.objEngine.objGuard
            lstListed = search.find(
                strWords,
                [objEntry for strHub in pages.HUBS for objEntry in self.behind(strHub)],
                blnWorld=not self.frmWindow.objEngine.distant,
                blnGuard=objGuard is not None and objGuard.installed,
            )
        self.tblNav.blockSignals(True)
        self.tblNav.fill(lstListed, "" if strWords else pages.hub(self.frmWindow.strCurrent))
        self.tblNav.blockSignals(False)
        self.update()

    def select(self, strTarget: str) -> None:
        """Marks the entry that belongs to a page."""
        self.tblNav.blockSignals(True)
        self.tblNav.select(strTarget if self.txtFind.text() else pages.hub(strTarget.partition(":")[0]))
        self.tblNav.blockSignals(False)

    def _open_first(self) -> None:
        """Opens the first thing the search found."""
        if self.tblNav.count() and (strTarget := self.tblNav.item(0).data(Qt.ItemDataRole.UserRole)):
            self.tblNav.sigChosen.emit(strTarget)

    # Changing it

    def _menu(self, posAt: QPoint) -> None:
        """What can be done with one entry: another name, put away, or the whole arrangement."""
        objItem = self.tblNav.itemAt(posAt)
        strHub = objItem.data(Qt.ItemDataRole.UserRole) if objItem is not None else ""
        mnuEntry = QMenu(self)
        if strHub in arrangement.PAGES:
            mnuEntry.addAction(shown("Rename"), lambda: self._rename(strHub))
            if strHub not in arrangement.FIXED:
                mnuEntry.addAction(shown("Hide"), lambda: self._hide(strHub))
            mnuEntry.addSeparator()
        mnuEntry.addAction(shown("Arrange"), lambda: self.frmWindow.open("appearance:Arrange"))
        mnuEntry.exec(self.tblNav.viewport().mapToGlobal(posAt))

    def _rename(self, strHub: str) -> None:
        """Asks for another name. An empty one brings the usual name back."""
        objInterface = self.frmWindow.objEngine.settings.objInterface
        strNow = objInterface.dicPageNames.get(strHub, "")
        strNew = Ask.words(self.frmWindow, "Rename", "", "Rename", strNow, arrangement.PAGES[strHub])
        if strNew is None:
            return
        dicNames = {strOne: strName for strOne, strName in objInterface.dicPageNames.items() if strOne != strHub}
        if strNew := arrangement.words(strNew):
            dicNames[strHub] = strNew
        self.frmWindow.objDesk.arrange("names", dicPageNames=dicNames)

    def _hide(self, strHub: str) -> None:
        """Puts an entry away. The search still finds its pages."""
        objInterface = self.frmWindow.objEngine.settings.objInterface
        self.frmWindow.objDesk.arrange(f"lstPagesAway.{strHub}", lstPagesAway=[*objInterface.lstPagesAway, strHub])
        self.frmWindow.say("Hidden. Bring it back under Appearance.")
