"""The main window: pages on the left, the server's state and power buttons on top."""

from __future__ import annotations

import contextlib
from collections.abc import Callable

from PySide6.QtCore import QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import (
    QCloseEvent,
    QGuiApplication,
    QHideEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..core import account, agreement, arrangement, brand, desktop, free, text
from ..core.engine import Engine, Snapshot
from ..core.events import Event, Kind, Level
from ..core.language import shown
from ..core.uninstall import Way
from . import greeting, logo, pages, renewing, theme
from .bridge import Bridge
from .focus import TabKey, follow
from .languages import speak
from .license import Reminding
from .look.desk import Desk
from .look.player import Player
from .notice import Notice
from .pointer import Watcher
from .scenery import Stage
from .sidebar import Sidebar
from .topbar import TopBar
from .tray import Tray
from .widgets import GAP, Ask, Banner, Page

# A window narrower than this has no room for the names of the pages.
SMALL = 1000


class Ground(QWidget):
    """What everything in the window lies on. It shows the background when that is behind the whole window."""

    def __init__(self, objStage: Stage) -> None:
        """Paints again whenever the background moved on."""
        super().__init__()
        self._objStage = objStage
        objStage.sigFrame.connect(self._new_frame)

    def _new_frame(self) -> None:
        """The background moved on."""
        if theme.objSkin.whole and self.isVisible():
            self.update()

    def paintEvent(self, evtQt: QPaintEvent) -> None:
        """Paints the background, or the plain color of the window."""
        pntCanvas = QPainter(self)
        if theme.objSkin.whole:
            self._objStage.paint_whole(pntCanvas, QRectF(self.rect()), theme.objCurrent)
        else:
            pntCanvas.fillRect(evtQt.rect(), theme.color("window"))


class Window(TabKey, QMainWindow):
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
        self._blnReminding = False
        # The one page that can be seen until the agreement is accepted, or while this install is blocked.
        self.blnAgreed = agreement.accepted(objEngine.objPaths)
        # How the app leaves this computer once it is closed, when somebody asked for that.
        self.objLeaving: Way | None = None
        self._strOnly = self._only_page()
        self._setLocked = free.closed_pages(objEngine)
        strProfile = objEngine.objPaths.strProfile
        self.setWindowTitle(f"{APP_NAME}: {strProfile}" if strProfile else APP_NAME)
        self.setMinimumSize(720, 520)
        follow()
        self.objStage = Stage(self)
        self.objStage.sigTrouble.connect(self.say)
        self.objDesk = Desk(self)
        self.objPlayer = Player(self)
        # The page that was open last behind each entry at the side.
        self._dicLast: dict[str, str] = {}

        self._build()
        self.objBridge.sigSnapshot.connect(self._new_snapshot)
        self.objBridge.sigEvent.connect(self._new_event)
        self.objBridge.sigSettings.connect(self._refresh)
        self.objBridge.sigNotice.connect(self.say)
        self.objBridge.sigLogo.connect(self.use_logo)
        self.wgtTray = Tray(self)
        self._place()
        self.open("dashboard")

    def _build(self) -> None:
        """Puts everything in its place that stays while the pages change."""
        wgtHolder = Ground(self.objStage)
        layAcross = QHBoxLayout(wgtHolder)
        layAcross.setContentsMargins(GAP, GAP, 0, 0)
        layAcross.setSpacing(GAP)
        self.wgtSide = Sidebar(self)
        layLeft = QVBoxLayout()
        layLeft.setContentsMargins(0, 0, 0, GAP)
        layLeft.addWidget(self.wgtSide)
        layAcross.addLayout(layLeft)
        layMain = QVBoxLayout()
        layMain.setSpacing(0)
        self.wgtTop = TopBar(self)
        layAbove = QVBoxLayout()
        layAbove.setContentsMargins(0, 0, GAP, 4)
        layAbove.setSpacing(GAP)
        layAbove.addWidget(self.wgtTop)
        # Words from the website's owner, and a license that soon needs the website.
        self.wgtStanding = Banner()
        self.wgtStanding.wgtIcon.show_as("key-round", "orange")
        layAbove.addWidget(self.wgtStanding)
        layMain.addLayout(layAbove)
        self.wgtStack = QStackedWidget()
        layMain.addWidget(self.wgtStack, 1)
        self.wgtNotice = Notice(wgtHolder, self)
        layAcross.addLayout(layMain, 1)
        self.setCentralWidget(wgtHolder)
        self.wgtSide.tblNav.sigChosen.connect(self._chosen)
        self.objPlayer.begin()
        self.objStage.wear(theme.objSkin, theme.objCurrent.accent)
        self._show_frame()

    def use_language(self) -> None:
        """Shows the window in the chosen language. A page with changes that are not saved yet stays as it is."""
        speak(self.objEngine.settings.objInterface, self.objEngine.objPaths)
        self.use_theme()  # Another language may need other fonts.
        self._leave()
        self.forget_pages()
        for frmPage in self._dicPages.values():
            self.wgtTop.drop(frmPage)
            frmPage.setParent(None)
        self._build()
        for frmPage in self._dicPages.values():
            self.wgtStack.addWidget(frmPage)
        self.wgtTray.write()
        self.wgtTray.show_snapshot(self.objLatest)
        self.wgtTop.show_snapshot(self.objLatest, self.server_name())
        self.wgtSide.set_small(self.width() < SMALL)
        self.open(self.strCurrent)

    # Pages

    def fill_nav(self) -> None:
        """Fills the list at the side again, for example because there are other pages now."""
        self.wgtSide.fill()

    def arranged(self) -> None:
        """The order, the names or what is left out changed: shows it and keeps it."""
        self.objBridge.save_soon()
        self.fill_nav()
        self.forget_pages("appearance")
        self.open(self.strCurrent)

    def _chosen(self, strTarget: str) -> None:
        """An entry at the side was chosen, or something the search found."""
        if strTarget in pages.HUBS and not self.wgtSide.txtFind.text():
            strTarget = self._dicLast.get(strTarget, "") or self._behind(strTarget)[0].strId
        self.open(strTarget)
        self.wgtSide.chosen()

    def _behind(self, strHub: str) -> list[pages.Entry]:
        """The pages behind an entry. The first steps stand in for a dashboard without a server."""
        return self.wgtSide.behind(strHub)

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
        if strTarget == "settings":
            strTarget = self._dicLast.get(strTarget, "server")
        strPageId, _, strDetail = strTarget.partition(":")
        self.strCurrent = strPageId
        strHub = pages.hub(strPageId)
        self._dicLast[strHub] = strPageId
        self.wgtSide.select(strTarget)
        self.wgtTop.spread(strPageId == "dashboard")
        strActual = "setup" if strPageId == "dashboard" and self.needs_setup else strPageId
        if strPageId == "server" and self.objEngine.distant:
            strActual = "distant"
        if strActual in self._setLocked:
            strActual, strDetail = f"locked:{strActual}", ""
        if self._strOnly:
            strActual, strDetail = self._strOnly, ""
        self._leave()
        frmPage = self._dicPages.get(strActual)
        if frmPage is None:
            frmPage = self._dicPages[strActual] = pages.build(strActual, self)
            self._join(frmPage, strHub, strPageId)
            self.wgtStack.addWidget(frmPage)
        self.wgtStack.setCurrentWidget(frmPage)
        if self._strOnly or strActual == "setup":
            self.wgtTop.drop(frmPage)  # There is no title at the top now, so the page keeps its own.
        else:
            self.wgtTop.hold(frmPage)
        if self.isVisible():
            frmPage.shown()
            frmPage.refresh()
        self._watch_stage()
        if strDetail:
            frmPage.show_detail(strDetail)

    def _join(self, frmPage: Page, strHub: str, strPageId: str) -> None:
        """Gives a page the tabs to the others behind the same entry, and the name the user gave that entry."""
        objInterface = self.objEngine.settings.objInterface
        if strHub not in pages.HUBS or strPageId == "dashboard":
            return
        lstBehind = self._behind(strHub)
        lstIds = [objEntry.strId for objEntry in lstBehind]
        if len(lstBehind) > 1 and strPageId in lstIds:
            frmPage.join(
                arrangement.name(objInterface, strHub),
                [objEntry.strTab for objEntry in lstBehind],
                lstIds.index(strPageId),
                lambda intTab: self.open(lstIds[intTab]),
            )
        elif objInterface.dicPageNames.get(strHub):
            frmPage.name(arrangement.name(objInterface, strHub))

    def _watch_stage(self) -> None:
        """The landscape only moves while it can be seen."""
        self.objStage.see(self.isVisible() and (self.strCurrent == "dashboard" or theme.objSkin.whole))

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """A small window shows only the icons of the list at the side."""
        super().resizeEvent(evtQt)
        self.wgtSide.set_small(self.width() < SMALL)
        self.wgtTop.fit_again()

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
            self.wgtTop.drop(frmPage)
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
        self._close_off()
        self._lock_pages()
        self._show_standing()
        self._remind()
        if self.isVisible() and self.page is not None:
            self.page.refresh()

    def _show_standing(self) -> None:
        """Shows the one thing that has to be read now, on every page until it is over or was put away."""
        objLicense = self.objEngine.objLicense
        tupKey = "Enter product key", lambda: self.open("about:Commercial license")
        if strWords := "\n".join(account.notices(self.objEngine)):
            self._stand(strWords, ("Open Remote control", lambda: self.open("remote")))
            self.wgtStanding.btnFirst.setVisible(self.strCurrent != "remote")
        elif self.needs_setup or self._strOnly:
            self.wgtStanding.hide()
        elif strWords := self.objEngine.objUsage.away:
            self._stand(strWords, ("Check again", self._reach))
        elif strWords := objLicense.notice:
            self._stand(strWords, tupKey, ("Later", lambda: self._settled(objLicense.read)))
        elif self.objEngine.objWebsite.changed and not self.blnUpdating:
            strWords = "This app was changed or damaged. It can download the original and repair itself. Your settings stay."
            self._stand(
                strWords,
                ("Repair the app", lambda: renewing.repair(self)),
                ("Keep it", lambda: self._settled(self._keep_changes)),
            )
        else:
            self.wgtStanding.hide()

    def _reach(self) -> None:
        """Asks the website now, because somebody opened the way to it. The words at the top go with its first answer."""

        def done(blnReached: bool) -> None:
            """Says what came out."""
            objWebsite = self.objEngine.objWebsite
            self.say("The website answers again." if blnReached else objWebsite.strProblem, "good" if blnReached else "warn")
            self._refresh()

        self.objBridge.run(self.objEngine.objWebsite.ask_now, done)

    def _remind(self) -> None:
        """Reminds a business of its license, once nothing else is asked and somebody can see it."""
        if self._blnReminding or not self.objEngine.objReminder.notice or self.needs_setup or self._strOnly:
            return
        if not self.isVisible() or self.isMinimized() or QApplication.activeModalWidget() is not None:
            return
        self._blnReminding = True

        def show() -> None:
            """Comes a moment later, so that whatever led here is finished."""
            try:
                if self.objEngine.objReminder.notice:
                    Reminding.show_now(self)
            finally:
                self._blnReminding = False

        QTimer.singleShot(0, self, show)

    def _only_page(self) -> str:
        """The page that stands in for all others, or nothing."""
        return "agreement" if not self.blnAgreed else "blocked" if self.objEngine.objUsage.blocked else ""

    def agreed(self) -> None:
        """The agreement was accepted, so the app opens, and the website may hear of this install."""
        self.blnAgreed = True
        self.wgtTray.show_snapshot(self.objLatest)
        self.objEngine.objWebsite.ask_soon()
        self._refresh()

    def _close_off(self) -> None:
        """Leaves only one page while that has to be, and brings everything back when it is over."""
        if self._only_page() == self._strOnly:
            return
        self._strOnly = self._only_page()
        self._show_frame()
        self.open("dashboard")

    def _lock_pages(self) -> None:
        """Follows the website's owner, who can keep pages for activated apps and open them again."""
        setNow = free.closed_pages(self.objEngine)
        if setNow == self._setLocked:
            return
        setMoved, self._setLocked = setNow ^ self._setLocked, setNow
        if self.strCurrent in setMoved:
            self.open(self.strCurrent)

    def _show_frame(self) -> None:
        """Shows the list at the side and the row at the top, unless there is nowhere to go."""
        self.wgtSide.setHidden(bool(self._strOnly))
        self.wgtTop.setHidden(bool(self._strOnly))

    def _stand(self, strWords: str, *tupActions: tuple[str, Callable[[], object]]) -> None:
        """Puts words at the top, and leaves them alone while they are the same."""
        if shown(strWords) != self.wgtStanding.lblWords.text() or self.wgtStanding.isHidden():
            self.wgtStanding.show_for(strWords, *tupActions)
        self.wgtStanding.btnFirst.show()

    def _keep_changes(self) -> None:
        """Somebody wants the app as it is. Another change asks again."""
        self.objEngine.settings.objInterface.strKeptChanges = self.objEngine.objWebsite.objOwn.mark
        self.objBridge.save_soon()

    def _settled(self, fncAnswer: Callable[[], None]) -> None:
        """Somebody answered at the top. The next thing to read, if there is one, takes its place."""
        fncAnswer()
        self._refresh()

    def _new_event(self, objEvent: Event) -> None:
        """Something happened: shows it here and beside the clock."""
        dicRoles = {Level.GOOD: "good", Level.WARNING: "warn", Level.ERROR: "bad"}
        # The page of a blocked install says it already, in large letters.
        blnShown = bool(objEvent.strDetail) and objEvent.strDetail == self.objEngine.objUsage.block
        if objEvent.strLevel in dicRoles and not blnShown:
            self.say(
                f"{objEvent.strTitle}. {objEvent.strDetail}" if objEvent.strDetail else f"{objEvent.strTitle}.",
                dicRoles[objEvent.strLevel],
            )
        elif objEvent.strKind == Kind.GREETING:
            self.say(f"{objEvent.strTitle}. {objEvent.strDetail}" if objEvent.strDetail else f"{objEvent.strTitle}.")
            greeting.show_on(self.wgtNotice.wgtIcon, objEvent.strPicture, self.objEngine.objPaths.pthRoot)
        self.wgtTop.btnBell.count()
        self.wgtTray.tell(objEvent)
        self._refresh()

    def start_server(self) -> None:
        """Starts the server. One that is paused, because a customer did not pay for example, is asked about first."""
        strHeld = self.objEngine.settings.objServer.strHeld
        if not strHeld:
            self.objBridge.attempt(self.objEngine.start_server)
        elif Ask.sure(self, "Start anyway?", f"The server is paused. {strHeld}", "Start"):
            self.objBridge.attempt(lambda: self.objEngine.hold(""))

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
        self._watch_stage()

    def hideEvent(self, evtQt: QHideEvent) -> None:
        """The window is hidden: the page can rest."""
        super().hideEvent(evtQt)
        self._leave()
        self.objStage.see(False)

    def closeEvent(self, evtQt: QCloseEvent) -> None:
        """The close button hides the window or closes the app, as the user chose."""
        evtQt.ignore()
        # A service that is set up goes on by itself, and may as well do that now.
        blnStay = self.objEngine.settings.objInterface.blnCloseToTray and self.blnAgreed and not self.objEngine.unattended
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
        if intChanges := self.objEngine.unsaved_edits:
            strText = f"{text.count(intChanges, 'change')} would be lost."
            if not Ask.sure(self, "Close without saving the world?", strText, "Close anyway", blnDanger=True):
                return
        QApplication.quit()

    def leave_for_good(self, objWay: Way) -> None:
        """Closes the app, and uninstalls it after that. This was already asked, so nothing is asked again."""
        self.objLeaving = objWay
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
        self.objStage.end()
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
        objInterface = self.objEngine.settings.objInterface
        theme.wear(QApplication.instance(), objInterface, self.objEngine.objPaths.themes, self.blnFingers)
        self.objStage.wear(theme.objSkin, theme.objCurrent.accent)
        self._watch_stage()
        self.wgtSide.fill()
        self.wgtTop.fit_again()
        for wgtItem in self.findChildren(QWidget):
            wgtItem.updateGeometry()
            wgtItem.update()

    def use_logo(self) -> None:
        """Shows the logo everywhere it is used, after another one was saved."""
        from .app import show_logo

        show_logo(QApplication.instance(), self.objEngine.objPaths, brand.logo(self.objEngine))
        self.wgtTray.setIcon(logo.icon())
        self.forget_pages("about")
        self.update()

    def _use_fingers(self, blnFingers: bool) -> None:
        """The user changed to touch or back."""
        self.blnFingers = blnFingers
        if self.objEngine.settings.objInterface.strTouch == "auto":
            self.use_theme()
