"""The main window: pages on the left, the server's state and power buttons on top."""

from __future__ import annotations

import contextlib
import time

from PySide6.QtCore import QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QGuiApplication, QHideEvent, QPainter, QPaintEvent, QPixmap, QShowEvent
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
from ..core import text
from ..core.engine import Engine, Link, Snapshot, State
from ..core.events import Event, Level
from ..core.layout import WINDOWS
from ..core.paths import asset
from . import pages, theme
from .bridge import Bridge
from .tray import Tray
from .widgets import Ask, Banner, Nav, Page, button, label, set_role

WORDS = {
    State.NO_SERVER: ("No server yet", "soft"),
    State.STOPPED: ("Stopped", "soft"),
    State.STARTING: ("Starting", "warn"),
    State.RUNNING: ("Running", "good"),
    State.STOPPING: ("Stopping", "warn"),
    State.INSTALLING: ("Installing", "warn"),
    State.AWAY: ("Not answering", "warn"),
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
        super().__init__()
        self.setFixedHeight(92)
        self._mark = QPixmap(str(asset("images", "mark.png")))
        self.setAccessibleName(APP_NAME)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = 52
        ratio = self.devicePixelRatioF()
        mark = self._mark.scaled(
            QSize(round(size * ratio), round(size * ratio)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        mark.setDevicePixelRatio(ratio)
        painter.drawPixmap(16, 20, mark)
        painter.setPen(theme.color("text"))
        painter.setFont(theme.display_font(23))
        painter.drawText(QRectF(80, 20, 140, 28), Qt.AlignmentFlag.AlignVCenter, "xKiller Clan")
        painter.setPen(theme.color("soft"))
        painter.setFont(theme.body_font(14))
        painter.drawText(QRectF(80, 46, 140, 22), Qt.AlignmentFlag.AlignVCenter, "Palworld servers")


class TopBar(QWidget):
    """The only place with power buttons, so there is never a second one to look for."""

    def __init__(self, window: Window) -> None:
        super().__init__()
        self.setObjectName("topbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.window_ = window
        engine = window.engine
        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 14, 28, 14)
        outer.setSpacing(10)
        line = QHBoxLayout()
        line.setSpacing(10)
        self.name = label("", "server", wrap=False)
        self.name.setMinimumWidth(80)
        self.state = label("", "soft", wrap=False)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(self.name)
        words.addWidget(self.state)
        line.addLayout(words, 1)
        self.start = button("Start server", lambda: window.bridge.attempt(engine.start_server), "primary")
        self.restart = self._menu("Restart", engine.restart_server)
        self.stop = self._menu("Stop", engine.stop_server)
        self.stop.menu().addSeparator()
        self.stop.menu().addAction("End without saving", self._end)
        for item in (self.restart, self.stop, self.start):
            line.addWidget(item)
        outer.addLayout(line)
        self.job = QWidget()
        job = QHBoxLayout(self.job)
        job.setContentsMargins(0, 0, 0, 0)
        job.setSpacing(12)
        self.job_text = label("", wrap=False)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(200)
        self.cancel = button("Cancel", engine.cancel)
        job.addWidget(self.job_text, 1)
        job.addWidget(self.bar)
        job.addWidget(self.cancel)
        outer.addWidget(self.job)
        self.job.hide()

    def _menu(self, name: str, action) -> QPushButton:
        item = button(name)
        menu = QMenu(item)
        for seconds, words in WARNINGS:
            menu.addAction(words, lambda seconds=seconds: self.window_.bridge.attempt(lambda: action(seconds)))
        item.setMenu(menu)
        return item

    def _end(self) -> None:
        if Ask.sure(
            self.window_,
            "End the server without saving?",
            "Everything since the last save is lost. Use this only when Stop does not work.",
            "End without saving",
            danger=True,
        ):
            self.window_.bridge.attempt(self.window_.engine.stop_without_saving)

    def show_snapshot(self, now: Snapshot, name: str) -> None:
        self.name.setText(self.name.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, max(120, self.name.width())))
        words, role = WORDS[now.state]
        if now.asleep:
            words = "Asleep until someone joins"
        elif now.state is State.AWAY and now.link is Link.REFUSED:
            words = "It refused the admin password"
        elif now.state is State.RUNNING and now.started_at:
            words = f"Running for {text.duration(time.time() - now.started_at)}"
            if now.link is Link.WAITING:
                words, role = "Running, but not answering", "warn"
            elif now.link is Link.REFUSED:
                words, role = "Running, but it refused the admin password", "warn"
        self.state.setText(words)
        set_role(self.state, role)
        idle, up = now.task is None or now.task.name.startswith("Backing up"), now.running
        self.start.setVisible(not up and now.state in (State.STOPPED, State.STARTING))
        self.start.setEnabled(idle)
        self.restart.setVisible(up and not self.window_.engine.distant)
        self.stop.setVisible(up)
        self.restart.setEnabled(idle)
        # Ending a stuck server has to stay possible while a job waits for it.
        self.stop.setEnabled(idle)
        self.job.setVisible(now.task is not None)
        if now.task is not None:
            self.job_text.setText(now.task.detail or now.task.name)
            self.bar.setRange(0, 0 if now.task.percent is None else 100)
            if now.task.percent is not None:
                self.bar.setValue(round(now.task.percent))
            self.cancel.setVisible(now.task.can_cancel)


class Window(QMainWindow):
    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.bridge = Bridge(engine)
        self.latest = engine.snapshot
        self.current = ""
        self._pages: dict[str, Page] = {}
        self._quitting = False
        self._told_about_tray = False
        self.updating = False
        profile = engine.paths.profile
        self.setWindowTitle(f"{APP_NAME}: {profile}" if profile else APP_NAME)
        self.setMinimumSize(900, 620)

        holder = QWidget()
        across = QHBoxLayout(holder)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(0)
        side = QWidget()
        side.setObjectName("side")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side.setFixedWidth(224)
        down = QVBoxLayout(side)
        down.setContentsMargins(0, 0, 0, 12)
        down.setSpacing(0)
        down.addWidget(Crest())
        self.nav = Nav()
        down.addWidget(self.nav, 1)
        across.addWidget(side)
        main = QVBoxLayout()
        main.setSpacing(0)
        self.top = TopBar(self)
        main.addWidget(self.top)
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        self.notice = Notice()
        main.addWidget(self.notice)
        across.addLayout(main, 1)
        self.setCentralWidget(holder)

        self._fill_nav()
        self.nav.chosen.connect(self.open)
        self.bridge.snapshot.connect(self._new_snapshot)
        self.bridge.event.connect(self._new_event)
        self.bridge.settings.connect(self._refresh)
        self.bridge.notice.connect(self.say)
        self.tray = Tray(self)
        self._place()
        self.nav.select("dashboard")

    # Pages

    def _fill_nav(self) -> None:
        distant = self.engine.distant
        shown = [
            entry
            for entry in pages.PAGES
            if entry is None or not ((entry.here and distant) or (entry.windows and not WINDOWS))
        ]
        self.nav.blockSignals(True)
        self.nav.fill([entry and (entry.id, entry.title, entry.icon) for entry in shown], "")
        self.nav.blockSignals(False)

    @property
    def needs_setup(self) -> bool:
        if self.engine.distant:
            return False
        layout = self.engine.layout
        return layout is None or not layout.installed

    def open(self, page_id: str) -> None:
        self.current = page_id
        self.nav.blockSignals(True)
        self.nav.select(page_id)
        self.nav.blockSignals(False)
        actual = "setup" if page_id == "dashboard" and self.needs_setup else page_id
        if page_id == "server" and self.engine.distant:
            actual = "distant"
        self._leave()
        page = self._pages.get(actual)
        if page is None:
            page = self._pages[actual] = pages.build(actual, self)
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        if self.isVisible():
            page.shown()
            page.refresh()

    @property
    def page(self) -> Page | None:
        found = self.stack.currentWidget()
        return found if isinstance(found, Page) else None

    def _leave(self) -> None:
        if self.page is not None:
            self.page.hidden()

    def forget_pages(self, *keep: str) -> None:
        """Pages are made again when next opened, so they never hold memory for nothing."""
        for page_id in [name for name in self._pages if name not in keep and not self._pages[name].unsaved]:
            page = self._pages.pop(page_id)
            self.stack.removeWidget(page)
            page.deleteLater()

    def reload(self) -> None:
        """Build the current page again, for example after a server was chosen."""
        self._leave()
        self.forget_pages()
        self._fill_nav()
        self.open(self.current)

    # News

    def server_name(self) -> str:
        from ..core import ini

        if self.latest.info and self.latest.info.name:
            return self.latest.info.name
        if self.engine.world is not None and not self.needs_setup:
            with contextlib.suppress(OSError, ValueError):
                return ini.unquote(self.engine.world.raw().get("ServerName", "")) or "Palworld server"
        return self.engine.paths.profile or "Palworld server"

    def _new_snapshot(self, now: Snapshot) -> None:
        self.latest = now
        self.tray.show_snapshot(now)
        if self.isVisible():
            self.top.show_snapshot(now, self.server_name())
            self._refresh()

    def _refresh(self) -> None:
        if self.isVisible() and self.page is not None:
            self.page.refresh()

    def _new_event(self, event: Event) -> None:
        roles = {Level.GOOD: "good", Level.WARNING: "warn", Level.ERROR: "bad"}
        if event.level in roles:
            self.say(f"{event.title}. {event.detail}" if event.detail else f"{event.title}.", roles[event.level])
        self.tray.tell(event)
        self._refresh()

    def say(self, words: str, role: str = "") -> None:
        self.notice.say(words, role)

    # Closing, hiding and showing

    @property
    def tray_ready(self) -> bool:
        return self.tray.ready

    def bring_forward(self) -> None:
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.top.show_snapshot(self.latest, self.server_name())
        if self.page is not None:
            self.page.shown()
            self.page.refresh()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._leave()

    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()
        if self.engine.settings.interface.close_to_tray and self.tray.ready:
            self.hide()
            self.forget_pages(self.current)
            if not self._told_about_tray:
                self._told_about_tray = True
                self.tray.showMessage(APP_NAME, "Still looking after your server. Open it again from here.")
            return
        self.quit()

    def quit(self) -> None:
        now = self.latest
        if now.task is not None:
            question = f"{now.task.name} is not finished", "Closing the app now stops it part-way.", "Close anyway"
            if not Ask.sure(self, *question, danger=True):
                return
        elif now.running and any(self.engine.settings.features.get(name) for name in ("crash_restart", "backups", "remote")):
            question = (
                "Close the app?",
                "Your Palworld server keeps running, but backups, restarts and remote control stop until you open the app again.",
                "Close the app",
            )
            if not Ask.sure(self, *question):
                return
        QApplication.quit()

    def save_now(self) -> None:
        self.bridge.close()

    def finish(self) -> None:
        self._leave()
        QSettings(str(self.engine.paths.root / "window.ini"), QSettings.Format.IniFormat).setValue(
            "place", self.saveGeometry()
        )
        self.tray.hide()
        self.bridge.close()

    def _place(self) -> None:
        saved = QSettings(str(self.engine.paths.root / "window.ini"), QSettings.Format.IniFormat).value("place")
        if saved is None or not self.restoreGeometry(saved):
            room = QGuiApplication.primaryScreen().availableGeometry()
            self.resize(min(1240, room.width() - 40), min(860, room.height() - 60))
            self.move(room.center() - self.rect().center())

    def follow_theme(self) -> None:
        if self.engine.settings.interface.theme == "system":
            self.use_theme()

    def use_theme(self) -> None:
        chosen = self.engine.settings.interface
        theme.apply(QApplication.instance(), chosen.theme, chosen.accent)
        for item in self.findChildren(QWidget):
            item.update()


class Notice(Banner):
    """What just happened. Leaves by itself, except for problems."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("footer")
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)

    def say(self, words: str, role: str) -> None:
        self.show_for(words, ("Dismiss", self.hide))
        set_role(self.words, role)
        set_role(self.first, "")
        self._timer.start(30000 if role == "bad" else 7000)
