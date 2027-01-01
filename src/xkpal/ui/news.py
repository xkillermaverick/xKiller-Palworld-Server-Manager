"""The notification center: a bell with a number, and the list that opens under it."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from ..core import text
from ..core.events import Event, Kind, Level
from ..core.language import shown
from . import greeting, theme
from .focus import framed
from .widgets import Tile, button, clear, label, row, set_role

if TYPE_CHECKING:
    from .window import Window

MOST = 40
ROLES = {Level.GOOD: "good", Level.WARNING: "warn", Level.ERROR: "bad"}
# The page that has more about each kind of event.
PLACES = {
    Kind.CRASHED: "console:Crashes",
    Kind.CRASH_REASON: "console:Crashes",
    Kind.GAVE_UP: "console",
    Kind.UPDATED: "updates",
    Kind.UPDATE_AVAILABLE: "updates",
    Kind.APP_UPDATE: "updates",
    Kind.BACKUP_DONE: "backups",
    Kind.BACKUP_FAILED: "backups",
    Kind.RESTORED: "backups",
    Kind.SAVE_STALLED: "backups",
    Kind.MEMORY_HIGH: "tuneup:This computer",
    Kind.PLAYER_MODERATED: "players",
    Kind.PLAYER_RULE: "protection:Player rules",
    Kind.THREAT: "protection:Virus scanners",
    Kind.WATCH: "protection",
    Kind.UNREACHABLE: "servers",
    Kind.QUESTION: "remote",
}


class Bell(QAbstractButton):
    """Opens the list. The number says how much is new, and it is gone when there is nothing."""

    SIZE = 32

    def __init__(self, wgtParent: QWidget, frmWindow: Window) -> None:
        """Puts the bell on the picture at the top."""
        super().__init__(wgtParent)
        self.frmWindow, self._intNew = frmWindow, 0
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(self._open)
        self._pnlNews: News | None = None
        self._blnPicture = True
        self.count()

    def set_on_picture(self, blnPicture: bool) -> None:
        """Changes its colors: light on the landscape, those of a button elsewhere."""
        self._blnPicture = blnPicture
        self.update()

    def count(self) -> None:
        """Counts what came since the list was open last."""
        objEngine = self.frmWindow.objEngine
        lstNew = objEngine.objHistory.recent(dblSince=objEngine.settings.objInterface.dblReadAt + 0.001)
        self._intNew = sum(objEvent.worth_telling for objEvent in lstNew)
        strWords = f"Notifications, {self._intNew} new" if self._intNew else "Notifications"
        self.setAccessibleName(shown(strWords))
        self.setToolTip(shown(strWords))
        self.update()

    def _open(self) -> None:
        """Opens the list under the bell."""
        self._pnlNews = News(self.frmWindow, self)
        self._pnlNews.open_under(self)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the bell and the number."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        strShade = "#FFFFFF" if self._blnPicture else "button_text"
        pntCanvas.setPen(QPen(theme.color(strShade), 2) if framed(self) else Qt.PenStyle.NoPen)
        if self._blnPicture:
            pntCanvas.setBrush(QColor(14, 18, 30, 205 if self.isDown() else 170 if self.underMouse() else 120))
        else:
            pntCanvas.setBrush(
                theme.color("hover") if self.underMouse() else theme.see("raised", theme.objSkin.intSeeButtons)
            )
        dblCorner = min(theme.objSkin.intButtons, self.SIZE / 2 - 1)
        pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), dblCorner, dblCorner)
        pixBell = theme.icon("bell", strShade, 17, self.devicePixelRatioF())
        intInset = (self.width() - 17) // 2
        pntCanvas.drawPixmap(intInset, intInset, pixBell)
        if not self._intNew:
            return
        strCount = "9+" if self._intNew > 9 else str(self._intNew)
        dblWide = 16.0 if len(strCount) == 1 else 21.0
        recSpot = QRectF(self.width() - dblWide, 0, dblWide, 16)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(QColor("#E0302A"))
        pntCanvas.drawRoundedRect(recSpot, 8, 8)
        pntCanvas.setPen(QColor("#FFFFFF"))
        pntCanvas.setFont(theme.body_font(11, theme.QFont.Weight.DemiBold))
        pntCanvas.drawText(recSpot, Qt.AlignmentFlag.AlignCenter, shown(strCount))


class Story(QAbstractButton):
    """One event in the list. A click opens the page that has more about it."""

    def __init__(self, objEvent: Event, blnNew: bool, pthRoot: Path) -> None:
        """Shows what happened and when. A message to everybody has a picture."""
        super().__init__()
        self._blnNew = blnNew
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        strAt = text.when(objEvent.dblAt)
        self.setAccessibleName(shown(f"{objEvent.strTitle}. {objEvent.strDetail} {strAt}"))
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(24, 8, 12, 9)
        layAcross.setSpacing(11)
        if objEvent.strKind == Kind.GREETING:
            wgtPicture = greeting.show_on(Tile("", "", 36), objEvent.strPicture, pthRoot)
            layAcross.addWidget(wgtPicture, 0, Qt.AlignmentFlag.AlignTop)
        layMain = QVBoxLayout()
        layAcross.addLayout(layMain, 1)
        layMain.setSpacing(2)
        lblTitle = label(objEvent.strTitle, "name")
        set_role(
            lblTitle, ROLES.get(Level(objEvent.strLevel), "name") if objEvent.strLevel in ("warning", "error") else "name"
        )
        # The day is the heading above, so only the time is left to say.
        layTop = row(
            lblTitle, label(strAt.split(" ", 1)[-1] if "," not in strAt else strAt.split(", ")[-1], "soft", blnWrap=False)
        )
        layTop.setStretch(0, 1)
        layMain.addLayout(layTop)
        if objEvent.strDetail:
            layMain.addWidget(label(objEvent.strDetail, "soft"))
        if objEvent.strBy:
            layMain.addWidget(label(f"Requested by {objEvent.strBy}", "soft"))
        for wgtInner in self.findChildren(QWidget):
            wgtInner.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the ground while the mouse is on it, and a dot when it is new."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        if self.underMouse() or framed(self):
            pntCanvas.setBrush(theme.color("raised"))
            pntCanvas.drawRoundedRect(QRectF(self.rect()), 9, 9)
        if self._blnNew:
            pntCanvas.setBrush(theme.color("accent"))
            pntCanvas.drawEllipse(QRectF(9, 14, 7, 7))


class News(QFrame):
    """The newest events that somebody should know about, by day. Closing it marks them all as seen."""

    WIDE = 392

    def __init__(self, frmWindow: Window, btnBell: Bell) -> None:
        """Fills the list."""
        super().__init__(frmWindow, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.frmWindow, self._btnBell = frmWindow, btnBell
        self.setFixedWidth(self.WIDE)
        layOuter = QVBoxLayout(self)
        layOuter.setContentsMargins(8, 12, 8, 10)
        layOuter.setSpacing(8)
        layTitle = row(label("Notifications", "section"), 1, button("All events", self._everything, "link"))
        layTitle.setContentsMargins(10, 0, 4, 0)
        layOuter.addLayout(layTitle)
        self.wgtScroll = QScrollArea()
        self.wgtScroll.setWidgetResizable(True)
        self.wgtScroll.setFrameShape(QFrame.Shape.NoFrame)
        self.wgtScroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wgtScroll.setStyleSheet("background: transparent;")
        self._wgtList = QWidget()
        self._layList = QVBoxLayout(self._wgtList)
        self._layList.setContentsMargins(0, 0, 0, 0)
        self._layList.setSpacing(1)
        self.wgtScroll.setWidget(self._wgtList)
        layOuter.addWidget(self.wgtScroll)
        self._fill()

    def _fill(self) -> None:
        """Puts the events under the days they happened on."""
        clear(self._layList)
        objEngine = self.frmWindow.objEngine
        dblReadAt = objEngine.settings.objInterface.dblReadAt
        lstEvents = [objEvent for objEvent in objEngine.objHistory.recent() if objEvent.worth_telling][-MOST:]
        strDay = ""
        for objEvent in sorted(lstEvents, key=lambda objOne: objOne.dblAt, reverse=True):
            if (strNew := text.day(objEvent.dblAt)) != strDay:
                strDay = strNew
                lblDay = label(strDay, "soft")
                lblDay.setContentsMargins(10, 8, 0, 3)
                self._layList.addWidget(lblDay)
            btnStory = Story(objEvent, objEvent.dblAt > dblReadAt, objEngine.objPaths.pthRoot)
            btnStory.clicked.connect(lambda _blnOn=False, objEvent=objEvent: self._go(objEvent))
            self._layList.addWidget(btnStory)
        if not lstEvents:
            lblNone = label("Nothing to report.", "soft")
            lblNone.setContentsMargins(10, 6, 10, 10)
            self._layList.addWidget(lblNone)
        self._layList.addStretch(1)

    def open_under(self, btnBell: Bell) -> None:
        """Opens it with its right edge under the bell, as tall as it needs to be."""
        self._wgtList.setFixedWidth(self.WIDE - 24)
        self._wgtList.layout().activate()
        intRoom = max(220, self.frmWindow.height() - 120)
        intHigh = self._layList.totalHeightForWidth(self.WIDE - 24)
        self.wgtScroll.setFixedHeight(min(intRoom, intHigh))
        self.adjustSize()
        posCorner = btnBell.mapToGlobal(QPoint(btnBell.width(), btnBell.height() + 8))
        self.move(posCorner.x() - self.WIDE, posCorner.y())
        self.show()

    def _go(self, objEvent: Event) -> None:
        """Opens the page with more about an event."""
        self.close()
        self.frmWindow.open(
            PLACES.get(Kind(objEvent.strKind), "console:Events") if objEvent.strKind in set(Kind) else "console:Events"
        )

    def _everything(self) -> None:
        """Opens the list of all events."""
        self.close()
        self.frmWindow.open("console:Events")

    def hideEvent(self, evtQt: QHideEvent) -> None:
        """What was shown counts as seen."""
        super().hideEvent(evtQt)
        self.frmWindow.objEngine.settings.objInterface.dblReadAt = time.time()
        self.frmWindow.objBridge.save_soon()
        self._btnBell.count()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(QPen(theme.color("hair"), 1))
        pntCanvas.setBrush(theme.color("panel"))
        pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
