"""The main window: pages on the left, the server's state and power buttons on top."""

from __future__ import annotations

import contextlib
import time

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFontMetrics,
    QGuiApplication,
    QHideEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..core import account, desktop, text, themefile
from ..core.engine import Engine, Link, Snapshot, State
from ..core.events import Event, Level
from ..core.language import shown
from ..core.layout import WINDOWS
from . import logo, pages, search, sky, theme
from .bridge import Bridge
from .languages import speak
from .news import Bell
from .pointer import Watcher
from .tray import Tray
from .widgets import Ask, Banner, Nav, Page, Search, button, label, paint_card, row, set_role

WORDS = {
    State.NO_SERVER: ("No server yet", "faint"),
    State.STOPPED: ("Stopped", "faint"),
    State.STARTING: ("Starting", "warn"),
    State.RUNNING: ("Running", "good"),
    State.STOPPING: ("Stopping", "warn"),
    State.INSTALLING: ("Installing", "warn"),
    State.AWAY: ("Not answering", "bad"),
}
WARNINGS = (
    (0, "Now"),
    (60, "After a 1 minute warning"),
    (300, "After a 5 minute warning"),
    (900, "After a 15 minute warning"),
)


class Crest(QWidget):
    """The clan crest and the app's name."""

    def __init__(self) -> None:
        """Leaves room for the clan's mark."""
        super().__init__()
        self.setFixedHeight(62)
        self.setAccessibleName(APP_NAME)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the mark and the name of the app."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pntCanvas.drawPixmap(6, 10, logo.picture(40, self.devicePixelRatioF()))
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.setFont(theme.display_font(17))
        pntCanvas.drawText(QRectF(56, 11, self.width() - 58, 21), Qt.AlignmentFlag.AlignVCenter, "xKiller Clan")
        pntCanvas.setPen(theme.color("soft"))
        pntCanvas.setFont(theme.body_font(12))
        pntCanvas.drawText(QRectF(56, 31, self.width() - 58, 18), Qt.AlignmentFlag.AlignVCenter, shown("Palworld servers"))


class Side(QWidget):
    """The sidebar. It floats on the window, as on the Mac."""

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card behind the list of pages."""
        paint_card(self, 16, "side")


class TopBar(QWidget):
    """The server's name, how it is doing and the only power buttons.

    It is tall on the dashboard and shrinks to a strip on the other pages, so there is never a second set.
    """

    SMALL, TALL = 68, 232

    def __init__(self, frmWindow: Window) -> None:
        """Prepares the picture at the top, with the name, the state and the buttons."""
        super().__init__()
        self.frmWindow = frmWindow
        objEngine = frmWindow.objEngine
        self._strName, self._strWords, self._strRole, self._strMood = "", "", "faint", "asleep"
        self._strFacts, self._intPlayers = "", 0
        self._dblOpen = 1.0
        self._objMove = QPropertyAnimation(self, b"dblOpenness", self)
        self._objMove.setDuration(260)
        self._objMove.setEasingCurve(QEasingCurve.Type.InOutCubic)

        self.btnStart = button("Start server", lambda: frmWindow.objBridge.attempt(objEngine.start_server), "sun")
        self.btnRestart = self._menu("Restart", objEngine.restart_server)
        self.btnStop = self._menu("Stop", objEngine.stop_server)
        self.btnStop.menu().addSeparator()
        self.btnStop.menu().addAction(shown("End without saving"), self._end)
        self.wgtPower = QWidget(self)
        self.wgtPower.setLayout(row(self.btnStart, self.btnRestart, self.btnStop, intSpacing=8))
        self.wgtPower.layout().setContentsMargins(0, 0, 0, 0)

        self.btnBell = Bell(self, frmWindow)

        self.wgtJob = QWidget(self)
        self.lblJobText = label("", blnWrap=False)
        self.lblJobText.setStyleSheet("color: #FFFFFF; font-weight: 500;")
        self.barBar = QProgressBar()
        self.barBar.setObjectName("sky")
        self.barBar.setTextVisible(False)
        self.barBar.setFixedWidth(200)
        self.btnCancel = button("Cancel", objEngine.cancel, "sky")
        layAcross = row(self.lblJobText, self.barBar, self.btnCancel, intSpacing=14)
        layAcross.setStretch(0, 1)
        layAcross.setContentsMargins(0, 0, 0, 0)
        self.wgtJob.setLayout(layAcross)
        self.wgtJob.hide()
        self._fit()

    def _menu(self, strName: str, fncAction) -> QPushButton:
        """Makes a button that asks how long to warn first."""
        btnItem = button(strName, strKind="sky")
        mnuChoices = QMenu(btnItem)
        for intSeconds, strWords in WARNINGS:
            mnuChoices.addAction(
                shown(strWords),
                lambda intSeconds=intSeconds: self.frmWindow.objBridge.attempt(lambda: fncAction(intSeconds)),
            )
        btnItem.setMenu(mnuChoices)
        return btnItem

    def _end(self) -> None:
        """Ends the server without saving, after a clear warning."""
        if Ask.sure(
            self.frmWindow,
            "End the server without saving?",
            "Everything since the last save is lost. Use this only when Stop does not work.",
            "End without saving",
            blnDanger=True,
        ):
            self.frmWindow.objBridge.attempt(self.frmWindow.objEngine.stop_without_saving)

    # Size

    def spread(self, blnTall: bool) -> None:
        """Makes the picture tall on the first page and small on the others."""
        dblEnd = 1.0 if blnTall else 0.0
        self._objMove.stop()
        if not self.isVisible() or theme.calm():
            self.dblOpenness = dblEnd
        elif self._dblOpen != dblEnd:
            self._objMove.setEndValue(dblEnd)
            self._objMove.start()

    def _get_open(self) -> float:
        """How far the picture is open, from 0 to 1."""
        return self._dblOpen

    def _set_open(self, dblValue: float) -> None:
        """Opens the picture further. The animation calls this."""
        self._dblOpen = dblValue
        self._fit()
        self.update()

    dblOpenness = QtProperty(float, _get_open, _set_open)

    def _fit(self) -> None:
        """Works out the height and puts the buttons in their place."""
        # The button in this line is taller when the app is used with fingers.
        intLine = max(34, self.wgtJob.sizeHint().height())
        intMore = intLine + 10 if not self.wgtJob.isHidden() else 0
        intHigh = round(self.SMALL + (self.TALL - self.SMALL) * self._dblOpen) + intMore
        self.setFixedHeight(intHigh)
        sizWhole = self.wgtPower.sizeHint()
        # The bell stays in the corner. In the strip the buttons are beside it, on the dashboard under the name.
        self.btnBell.move(self.width() - Bell.SIZE - 18, (self.SMALL - Bell.SIZE) // 2)
        dblDown = (self.SMALL - sizWhole.height()) / 2 + (
            self.TALL - 24 - sizWhole.height() - (self.SMALL - sizWhole.height()) / 2
        ) * self._dblOpen
        intRight = self.width() - sizWhole.width() - 18 - Bell.SIZE - 10
        self.wgtPower.setGeometry(
            round(intRight + (26 - intRight) * self._dblOpen), round(dblDown), sizWhole.width(), sizWhole.height()
        )
        intInset = round(20 + 6 * self._dblOpen)
        self.wgtJob.setGeometry(intInset, intHigh - intMore - 2, max(0, self.width() - intInset * 2), intLine)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Fits again after a change of size."""
        super().resizeEvent(evtQt)
        self._fit()

    def changeEvent(self, evtQt: QEvent) -> None:
        """Fits again after a change of look."""
        super().changeEvent(evtQt)
        if evtQt.type() == QEvent.Type.StyleChange:
            # The buttons may have a new size, which they only know once every one of them has the new style.
            QTimer.singleShot(0, self, self._fit)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the landscape and the words on it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        shpOutline = QPainterPath()
        shpOutline.addRoundedRect(QRectF(self.rect()), 16, 16)
        pntCanvas.setClipPath(shpOutline)
        dblRatio = self.devicePixelRatioF()
        objChosen = self.frmWindow.objEngine.settings.objInterface
        tupLook = objChosen.strLandscape, objChosen.strPicture
        # The two pictures are blended while the size changes, so nothing has to be drawn again for each step.
        intExtra = self.height() - round(self.SMALL + (self.TALL - self.SMALL) * self._dblOpen)
        for blnTall, dblShare in ((False, 1.0), (True, self._dblOpen)):
            if dblShare <= 0 or (not blnTall and self._dblOpen >= 1):
                continue
            intHigh = (self.TALL if blnTall else self.SMALL) + intExtra
            pixScene = sky.picture(
                self._strMood, max(1, self.width()), intHigh, self._intPlayers if blnTall else 0, dblRatio, *tupLook
            )
            pntCanvas.setOpacity(dblShare)
            pntCanvas.drawPixmap(0, self.height() - intHigh, pixScene)
        pntCanvas.setOpacity(1.0)
        self._write(pntCanvas)

    def _write(self, pntCanvas: QPainter) -> None:
        """Paints the name, the state and the facts."""
        dblShare = self._dblOpen
        dblLeft = 20 + 6 * dblShare
        dblRoom = self.width() - dblLeft - 30 - Bell.SIZE - (0 if dblShare > 0.5 else self.wgtPower.width() + 16)
        fntText = theme.display_font(18 + 18 * dblShare)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(QColor("#FFFFFF"))
        strName = QFontMetrics(fntText).elidedText(self._strName, Qt.TextElideMode.ElideRight, int(dblRoom))
        pntCanvas.drawText(
            QRectF(dblLeft, 11 + 45 * dblShare, dblRoom, 24 + 22 * dblShare), Qt.AlignmentFlag.AlignVCenter, strName
        )
        fntText = theme.body_font(13 + 2 * dblShare, theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntText)
        recLine = QRectF(dblLeft, 35 - 9 * dblShare, dblRoom, 20 + 4 * dblShare)
        pntCanvas.setPen(QPen(QColor(255, 255, 255, 210), 1.5))
        pntCanvas.setBrush(QColor({"good": "#30D158", "warn": "#FFB340", "bad": "#FF6961"}.get(self._strRole, "#8E8E93")))
        pntCanvas.drawEllipse(QRectF(dblLeft + 1, recLine.center().y() - 4.5, 9, 9))
        pntCanvas.setPen(QColor("#FFFFFF"))
        strWords = QFontMetrics(fntText).elidedText(shown(self._strWords), Qt.TextElideMode.ElideRight, int(dblRoom - 18))
        pntCanvas.drawText(recLine.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, strWords)
        if dblShare > 0.3 and self._strFacts:
            pntCanvas.setOpacity((dblShare - 0.3) / 0.7)
            strFacts = QFontMetrics(fntText).elidedText(self._strFacts, Qt.TextElideMode.ElideRight, int(dblRoom))
            pntCanvas.drawText(QRectF(dblLeft, 106, dblRoom, 26), Qt.AlignmentFlag.AlignVCenter, strFacts)

    # Readings

    def show_snapshot(self, objNow: Snapshot, strName: str) -> None:
        """Shows what the server is doing now."""
        strWords, strRole = WORDS[objNow.enmState]
        if objNow.blnAsleep:
            strWords = "Asleep until someone joins"
        elif objNow.enmState is State.AWAY and objNow.enmLink is Link.REFUSED:
            strWords = "It refused the admin password"
        elif objNow.enmState is State.RUNNING and objNow.dblStartedAt:
            strWords = f"Running for {text.duration(time.time() - objNow.dblStartedAt)}"
            if objNow.enmLink is Link.WAITING:
                strWords, strRole = "Running, but not answering", "warn"
            elif objNow.enmLink is Link.REFUSED:
                strWords, strRole = "Running, but it refused the admin password", "warn"
        objLive = objNow.objMetrics
        lstFacts = []
        if objLive is not None:
            lstFacts = [
                f"{objLive.intPlayers} of {text.count(objLive.intMaxPlayers, 'player')}",
                f"World day {objLive.intDays:,}",
            ]
        if objNow.objInfo is not None and objNow.objInfo.strVersion:
            lstFacts.append(f"Palworld {objNow.objInfo.strVersion.removeprefix('v')}")
        tupView = (
            strName,
            strWords,
            strRole,
            sky.mood(objNow.enmState, objNow.blnAsleep),
            shown(", ".join(lstFacts)),
            objLive.intPlayers if objLive else 0,
        )
        if tupView != (self._strName, self._strWords, self._strRole, self._strMood, self._strFacts, self._intPlayers):
            self._strName, self._strWords, self._strRole, self._strMood, self._strFacts, self._intPlayers = tupView
            self.setAccessibleName(f"{strName}. {shown(strWords)}. {self._strFacts}")
            self.update()

        blnIdle, blnUp = objNow.objTask is None or objNow.objTask.strName.startswith("Backing up"), objNow.running
        self.btnStart.setVisible(not blnUp and objNow.enmState in (State.STOPPED, State.STARTING))
        self.btnStart.setEnabled(blnIdle)
        self.btnRestart.setVisible(blnUp and self.frmWindow.objEngine.can_start)
        self.btnStop.setVisible(blnUp)
        self.btnRestart.setEnabled(blnIdle)
        # Ending a stuck server has to stay possible while a job waits for it.
        self.btnStop.setEnabled(blnIdle)
        self.wgtJob.setVisible(objNow.objTask is not None)
        if objNow.objTask is not None:
            self.lblJobText.setText(shown(objNow.objTask.strDetail or objNow.objTask.strName))
            self.barBar.setRange(0, 0 if objNow.objTask.dblPercent is None else 100)
            if objNow.objTask.dblPercent is not None:
                self.barBar.setValue(round(objNow.objTask.dblPercent))
            self.btnCancel.setVisible(objNow.objTask.blnCanCancel)
        self._fit()


class Window(QMainWindow):
    """The app's one window."""

    def __init__(self, objEngine: Engine) -> None:
        """Builds the window. The pages are only built when they are opened."""
        super().__init__()
        self.objEngine = objEngine
        self.objBridge = Bridge(objEngine)
        self.objLatest = objEngine.objSnapshot
        self.strCurrent = ""
        self._dicPages: dict[str, Page] = {}
        self.blnFingers = False
        self._objWatcher: Watcher | None = None
        self._blnQuitting = False
        self._blnToldAboutTray = False
        self.blnUpdating = False
        strProfile = objEngine.objPaths.strProfile
        self.setWindowTitle(f"{APP_NAME}: {strProfile}" if strProfile else APP_NAME)
        self.setMinimumSize(900, 620)

        self._build()
        self.objBridge.sigSnapshot.connect(self._new_snapshot)
        self.objBridge.sigEvent.connect(self._new_event)
        self.objBridge.sigSettings.connect(self._refresh)
        self.objBridge.sigNotice.connect(self.say)
        self.objBridge.sigLogo.connect(self.use_logo)
        self.wgtTray = Tray(self)
        self._place()
        self.tblNav.select("dashboard")

    def _build(self) -> None:
        """Puts everything in its place that stays while the pages change."""
        wgtHolder = QWidget()
        layAcross = QHBoxLayout(wgtHolder)
        layAcross.setContentsMargins(10, 10, 0, 0)
        layAcross.setSpacing(0)
        self.wgtSide = wgtSide = Side()
        layDown = QVBoxLayout(wgtSide)
        layDown.setContentsMargins(10, 6, 10, 10)
        layDown.setSpacing(6)
        layDown.addWidget(Crest())
        self.txtFind = Search("Search")
        self.txtFind.setObjectName("find")
        self.txtFind.setToolTip(shown("Finds pages, features and world settings"))
        self.txtFind.textChanged.connect(lambda _: self.fill_nav())
        self.txtFind.returnPressed.connect(self._open_first)
        # It belongs to what is built here, so there is never a second one with the same keys.
        QShortcut(QKeySequence.StandardKey.Find, wgtHolder, self.txtFind.setFocus)
        layDown.addWidget(self.txtFind)
        self.tblNav = Nav()
        layDown.addWidget(self.tblNav, 1)
        layLeft = QVBoxLayout()
        layLeft.setContentsMargins(0, 0, 0, 10)
        layLeft.addWidget(wgtSide)
        layAcross.addLayout(layLeft)
        layMain = QVBoxLayout()
        layMain.setSpacing(0)
        self.wgtTop = TopBar(self)
        layAbove = QVBoxLayout()
        layAbove.setContentsMargins(10, 0, 10, 0)
        layAbove.setSpacing(8)
        layAbove.addWidget(self.wgtTop)
        # Words from the website's owner, and a license that soon needs the website.
        self.wgtStanding = Banner()
        self.wgtStanding.wgtIcon.show_as("key-round", "orange")
        layAbove.addWidget(self.wgtStanding)
        layMain.addLayout(layAbove)
        self.wgtStack = QStackedWidget()
        layMain.addWidget(self.wgtStack, 1)
        self.wgtNotice = Notice()
        layBelow = QVBoxLayout()
        layBelow.setContentsMargins(10, 0, 10, 10)
        layBelow.addWidget(self.wgtNotice)
        layMain.addLayout(layBelow)
        layAcross.addLayout(layMain, 1)
        self.setCentralWidget(wgtHolder)

        self.fill_nav()
        self.tblNav.sigChosen.connect(self.open)

    def use_language(self) -> None:
        """Shows the window in the chosen language. A page with changes that are not saved yet stays as it is."""
        speak(self.objEngine.settings.objInterface, self.objEngine.objPaths)
        self.use_theme()  # Another language may need other fonts.
        self._leave()
        self.forget_pages()
        for frmPage in self._dicPages.values():
            frmPage.setParent(None)
        self._build()
        for frmPage in self._dicPages.values():
            self.wgtStack.addWidget(frmPage)
        self.wgtTray.write()
        self.wgtTray.show_snapshot(self.objLatest)
        self.wgtTop.show_snapshot(self.objLatest, self.server_name())
        self.tblNav.select(self.strCurrent)
        self.open(self.strCurrent)

    # Pages

    def fill_nav(self) -> None:
        """Fills the list at the side, or shows what the search found."""
        blnDistant = self.objEngine.distant
        # Wine runs the server for Windows on other systems too, and a container the one for Linux on Windows.
        objLayout = self.objEngine.objLayout
        blnWindows = objLayout.blnWindows if objLayout is not None else WINDOWS
        lstShown = [
            objEntry
            for objEntry in pages.PAGES
            if objEntry is None or not ((objEntry.blnHere and blnDistant) or (objEntry.blnWindows and not blnWindows))
        ]
        lstListed = [
            objEntry and (objEntry.strId, objEntry.strTitle, objEntry.strIcon, objEntry.strShade) for objEntry in lstShown
        ]
        strWords = self.txtFind.text().lower().split()
        if strWords:
            objGuard = self.objEngine.objGuard
            lstListed = search.find(
                strWords,
                [objEntry for objEntry in lstShown if objEntry],
                blnWorld=not blnDistant,
                blnGuard=objGuard is not None and objGuard.installed,
            )
        self.tblNav.blockSignals(True)
        if not strWords:
            # The names are longer in some languages. A little more room is better than names that are cut off.
            self.wgtSide.setFixedWidth(min(max(226, self.tblNav.room(lstListed) + 32), 256))
        self.tblNav.fill(lstListed, "" if strWords else self.strCurrent)
        self.tblNav.blockSignals(False)

    def _open_first(self) -> None:
        """Opens the first thing the search found."""
        if self.tblNav.count() and (strTarget := self.tblNav.item(0).data(Qt.ItemDataRole.UserRole)):
            self.open(strTarget)

    @property
    def needs_setup(self) -> bool:
        """Says if there is no server to look after yet."""
        if self.objEngine.distant:
            return False
        objLayout = self.objEngine.objLayout
        return objLayout is None or not objLayout.installed

    def open(self, strTarget: str) -> None:
        """Open a page. A search result also says which setting to show there, after a colon."""
        if strTarget == "setup":
            strTarget = "dashboard"  # The first steps are not a page of their own. They stand in for the dashboard.
        strPageId, _, strDetail = strTarget.partition(":")
        self.strCurrent = strPageId
        self.tblNav.blockSignals(True)
        self.tblNav.select(strTarget)
        self.tblNav.blockSignals(False)
        self.wgtTop.spread(strPageId == "dashboard")
        strActual = "setup" if strPageId == "dashboard" and self.needs_setup else strPageId
        if strPageId == "server" and self.objEngine.distant:
            strActual = "distant"
        self._leave()
        frmPage = self._dicPages.get(strActual)
        if frmPage is None:
            frmPage = self._dicPages[strActual] = pages.build(strActual, self)
            self.wgtStack.addWidget(frmPage)
        self.wgtStack.setCurrentWidget(frmPage)
        if self.isVisible():
            frmPage.shown()
            frmPage.refresh()
        if strDetail:
            frmPage.show_detail(strDetail)

    @property
    def page(self) -> Page | None:
        """The page that is open now."""
        wgtFound = self.wgtStack.currentWidget()
        return wgtFound if isinstance(wgtFound, Page) else None

    def _leave(self) -> None:
        """Lets the open page know that it is no longer seen."""
        if self.page is not None:
            self.page.hidden()

    def forget_pages(self, *strKeep: str) -> None:
        """Pages are made again when next opened, so they never hold memory for nothing."""
        for strPageId in [
            strName for strName in self._dicPages if strName not in strKeep and not self._dicPages[strName].blnUnsaved
        ]:
            frmPage = self._dicPages.pop(strPageId)
            self.wgtStack.removeWidget(frmPage)
            frmPage.deleteLater()

    def reload(self) -> None:
        """Build the current page again, for example after a server was chosen."""
        self._leave()
        self.forget_pages()
        self.fill_nav()
        self.open(self.strCurrent)

    # News

    def server_name(self) -> str:
        """The name of the server: as it runs now, or as it is in the file."""
        from ..core import ini

        if self.objLatest.objInfo and self.objLatest.objInfo.strName:
            return self.objLatest.objInfo.strName
        if self.objEngine.objWorld is not None and not self.needs_setup:
            with contextlib.suppress(OSError, ValueError):
                return ini.unquote(self.objEngine.objWorld.raw().get("ServerName", "")) or "Palworld server"
        return self.objEngine.objPaths.strProfile or "Palworld server"

    def _new_snapshot(self, objNow: Snapshot) -> None:
        """The engine looked at the server: shows what it found."""
        self.objLatest = objNow
        self.wgtTray.show_snapshot(objNow)
        if self.isVisible():
            self.wgtTop.show_snapshot(objNow, self.server_name())
            self._refresh()

    def _refresh(self) -> None:
        """Brings the open page and the message at the top up to date, unless the window is hidden."""
        self._show_standing()
        if self.isVisible() and self.page is not None:
            self.page.refresh()

    def _show_standing(self) -> None:
        """Shows what has to be read about the account or the product key, on every page until it is over."""
        objUsage = self.objEngine.objUsage
        strWords = "\n".join([*account.notices(self.objEngine), *objUsage.notices()])
        if not strWords and not self.needs_setup and objUsage.question:
            self._ask_use(objUsage.question)
            return
        if not strWords:
            self.wgtStanding.hide()
        elif shown(strWords) != self.wgtStanding.lblWords.text() or self.wgtStanding.isHidden():
            self.wgtStanding.show_for(strWords, ("Open Remote control", lambda: self.open("remote")))
        self.wgtStanding.btnFirst.setVisible(self.strCurrent != "remote")

    def _ask_use(self, strQuestion: str) -> None:
        """Asks once if the server is a business, when something looks like it. Saying no is the easy answer."""

        def answer(blnBusiness: bool) -> None:
            """Keeps the answer and takes the question away."""
            self.objEngine.objUsage.answer(blnBusiness=blnBusiness)
            self._refresh()

        if shown(strQuestion) != self.wgtStanding.lblWords.text() or self.wgtStanding.isHidden():
            self.wgtStanding.show_for(strQuestion, ("No", lambda: answer(False)), ("Yes", lambda: answer(True)))
        self.wgtStanding.btnFirst.show()

    def _new_event(self, objEvent: Event) -> None:
        """Something happened: shows it here and beside the clock."""
        dicRoles = {Level.GOOD: "good", Level.WARNING: "warn", Level.ERROR: "bad"}
        if objEvent.strLevel in dicRoles:
            self.say(
                f"{objEvent.strTitle}. {objEvent.strDetail}" if objEvent.strDetail else f"{objEvent.strTitle}.",
                dicRoles[objEvent.strLevel],
            )
        self.wgtTop.btnBell.count()
        self.wgtTray.tell(objEvent)
        self._refresh()

    def say(self, strWords: str, strRole: str = "") -> None:
        """Shows a short message at the top."""
        self.wgtNotice.say(strWords, strRole)

    # Closing, hiding and showing

    @property
    def tray_ready(self) -> bool:
        """Says if there is an icon beside the clock."""
        return self.wgtTray.blnReady

    def bring_forward(self) -> None:
        """Shows the window in front of all others."""
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def showEvent(self, evtQt: QShowEvent) -> None:
        """The window is seen: starts watching for touch and brings the page up to date."""
        super().showEvent(evtQt)
        if self._objWatcher is None and self.windowHandle() is not None:
            self._objWatcher = Watcher(self.windowHandle(), self._use_fingers)
            with contextlib.suppress(OSError):
                desktop.name_window(int(self.winId()), self.objEngine.objPaths)
        self.wgtTop.show_snapshot(self.objLatest, self.server_name())
        if self.page is not None:
            self.page.shown()
            self.page.refresh()

    def hideEvent(self, evtQt: QHideEvent) -> None:
        """The window is hidden: the page can rest."""
        super().hideEvent(evtQt)
        self._leave()

    def closeEvent(self, evtQt: QCloseEvent) -> None:
        """The close button hides the window or closes the app, as the user chose."""
        evtQt.ignore()
        # A service that is set up goes on by itself, and may as well do that now.
        blnStay = self.objEngine.settings.objInterface.blnCloseToTray and not self.objEngine.unattended
        if blnStay and self.wgtTray.blnReady:
            self.hide()
            self.forget_pages(self.strCurrent)
            if not self._blnToldAboutTray:
                self._blnToldAboutTray = True
                self.wgtTray.showMessage(APP_NAME, shown("Still looking after your server. Open it again from here."))
            return
        self.quit()

    def quit(self) -> None:
        """Closes the app, and asks first when something would stop working."""
        objNow = self.objLatest
        if objNow.objTask is not None:
            tupQuestion = (
                f"{objNow.objTask.strName} is not finished",
                "Closing the app now stops it part-way.",
                "Close anyway",
            )
            if not Ask.sure(self, *tupQuestion, blnDanger=True):
                return
        elif (
            objNow.running
            and not self.objEngine.unattended
            and any(self.objEngine.settings.dicFeatures.get(strName) for strName in ("crash_restart", "backups", "remote"))
        ):
            tupQuestion = (
                "Close the app?",
                "Your Palworld server keeps running, but backups, restarts and remote control stop until you open the app again.",
                "Close the app",
            )
            if not Ask.sure(self, *tupQuestion):
                return
        QApplication.quit()

    def save_now(self) -> None:
        """Saves the settings at once."""
        self.objBridge.close()

    def finish(self) -> None:
        """Remembers the place of the window and ends the background work."""
        self._leave()
        QSettings(str(self.objEngine.objPaths.pthRoot / "window.ini"), QSettings.Format.IniFormat).setValue(
            "place", self.saveGeometry()
        )
        self.wgtTray.hide()
        self.objBridge.close()

    def _place(self) -> None:
        """Puts the window where it was, or in the middle of the screen."""
        varSaved = QSettings(str(self.objEngine.objPaths.pthRoot / "window.ini"), QSettings.Format.IniFormat).value("place")
        if varSaved is None or not self.restoreGeometry(varSaved):
            recRoom = QGuiApplication.primaryScreen().availableGeometry()
            self.resize(min(1240, recRoom.width() - 40), min(860, recRoom.height() - 60))
            self.move(recRoom.center() - self.rect().center())

    def follow_theme(self) -> None:
        """Changes along with the computer between light and dark."""
        if self.objEngine.settings.objInterface.strTheme == "system":
            self.use_theme()

    def use_theme(self) -> None:
        """Gives every part of the window the chosen look."""
        objChosen = self.objEngine.settings.objInterface
        blnLarge = self.blnFingers if objChosen.strTouch == "auto" else objChosen.strTouch == "on"
        objFile = themefile.find(objChosen.strThemeFile, self.objEngine.objPaths.themes)
        theme.apply(QApplication.instance(), objChosen.strTheme, objChosen.strAccent, blnLarge, objFile)
        for wgtItem in self.findChildren(QWidget):
            wgtItem.updateGeometry()
            wgtItem.update()

    def use_logo(self) -> None:
        """Shows the logo everywhere it is used, after another one was saved."""
        from .app import show_logo

        show_logo(QApplication.instance(), self.objEngine.objPaths)
        self.wgtTray.setIcon(logo.icon())
        self.forget_pages("about")
        self.update()

    def _use_fingers(self, blnFingers: bool) -> None:
        """The user changed to touch or back."""
        self.blnFingers = blnFingers
        if self.objEngine.settings.objInterface.strTouch == "auto":
            self.use_theme()


NOTICES = {
    "": ("info", "blue"),
    "good": ("check", "green"),
    "warn": ("circle-alert", "orange"),
    "bad": ("circle-alert", "red"),
}


class Notice(Banner):
    """What just happened. Leaves by itself, except for problems."""

    def __init__(self) -> None:
        """Prepares the short message, which goes away by itself."""
        super().__init__()
        self._tmrWait = QTimer(self, singleShot=True)
        self._tmrWait.timeout.connect(self.hide)

    def say(self, strWords: str, strRole: str) -> None:
        """Shows a message, longer when something is wrong."""
        self.show_for(strWords, ("Dismiss", self.hide))
        set_role(self.lblWords, strRole)
        self.wgtIcon.show_as(*NOTICES.get(strRole, NOTICES[""]))
        self._tmrWait.start(30000 if strRole == "bad" else 7000)
