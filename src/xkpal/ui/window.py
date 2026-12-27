"""The main window: pages on the left, the server's state and power buttons on top."""

from __future__ import annotations

import contextlib
import time

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRectF, QSettings, QSize, Qt, QTimer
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
    QPixmap,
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
from ..core import text
from ..core.engine import Engine, Link, Snapshot, State
from ..core.events import Event, Level
from ..core.layout import WINDOWS
from ..core.paths import asset
from . import pages, search, sky, theme
from .bridge import Bridge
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
        super().__init__()
        self.setFixedHeight(62)
        self._mark = QPixmap(str(asset("images", "mark.png")))
        self.setAccessibleName(APP_NAME)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size, ratio = 40, self.devicePixelRatioF()
        mark = self._mark.scaled(
            QSize(round(size * ratio), round(size * ratio)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        mark.setDevicePixelRatio(ratio)
        painter.drawPixmap(6, 10, mark)
        painter.setPen(theme.color("text"))
        painter.setFont(theme.display_font(17))
        painter.drawText(QRectF(56, 11, self.width() - 58, 21), Qt.AlignmentFlag.AlignVCenter, "xKiller Clan")
        painter.setPen(theme.color("soft"))
        painter.setFont(theme.body_font(12))
        painter.drawText(QRectF(56, 31, self.width() - 58, 18), Qt.AlignmentFlag.AlignVCenter, "Palworld servers")


class Side(QWidget):
    """The sidebar. It floats on the window, as on the Mac."""

    def paintEvent(self, _event: QPaintEvent) -> None:
        paint_card(self, 16, "side")


class TopBar(QWidget):
    """The server's name, how it is doing and the only power buttons.

    It is tall on the dashboard and shrinks to a strip on the other pages, so there is never a second set.
    """

    SMALL, TALL, JOB = 68, 232, 44

    def __init__(self, window: Window) -> None:
        super().__init__()
        self.window_ = window
        engine = window.engine
        self._name, self._words, self._role, self._mood = "", "", "faint", "asleep"
        self._facts, self._players = "", 0
        self._open = 1.0
        self._move = QPropertyAnimation(self, b"openness", self)
        self._move.setDuration(260)
        self._move.setEasingCurve(QEasingCurve.Type.InOutCubic)

        self.start = button("Start server", lambda: window.bridge.attempt(engine.start_server), "sun")
        self.restart = self._menu("Restart", engine.restart_server)
        self.stop = self._menu("Stop", engine.stop_server)
        self.stop.menu().addSeparator()
        self.stop.menu().addAction("End without saving", self._end)
        self.power = QWidget(self)
        self.power.setLayout(row(self.start, self.restart, self.stop, spacing=8))
        self.power.layout().setContentsMargins(0, 0, 0, 0)

        self.job = QWidget(self)
        self.job_text = label("", wrap=False)
        self.job_text.setStyleSheet("color: #FFFFFF; font-weight: 500;")
        self.bar = QProgressBar()
        self.bar.setObjectName("sky")
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(200)
        self.cancel = button("Cancel", engine.cancel, "sky")
        across = row(self.job_text, self.bar, self.cancel, spacing=14)
        across.setStretch(0, 1)
        across.setContentsMargins(0, 0, 0, 0)
        self.job.setLayout(across)
        self.job.hide()
        self._fit()

    def _menu(self, name: str, action) -> QPushButton:
        item = button(name, kind="sky")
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

    # Size

    def spread(self, tall: bool) -> None:
        end = 1.0 if tall else 0.0
        self._move.stop()
        if not self.isVisible() or theme.calm():
            self.openness = end
        elif self._open != end:
            self._move.setEndValue(end)
            self._move.start()

    def _get_open(self) -> float:
        return self._open

    def _set_open(self, value: float) -> None:
        self._open = value
        self._fit()
        self.update()

    openness = QtProperty(float, _get_open, _set_open)

    def _fit(self) -> None:
        more = self.JOB if not self.job.isHidden() else 0
        high = round(self.SMALL + (self.TALL - self.SMALL) * self._open) + more
        self.setFixedHeight(high)
        size = self.power.sizeHint()
        # In the strip the buttons are at the right. On the dashboard they are under the name.
        down = (self.SMALL - size.height()) / 2 + (
            self.TALL - 24 - size.height() - (self.SMALL - size.height()) / 2
        ) * self._open
        right = self.width() - size.width() - 18
        self.power.setGeometry(round(right + (26 - right) * self._open), round(down), size.width(), size.height())
        inset = round(20 + 6 * self._open)
        self.job.setGeometry(inset, high - more - 2, max(0, self.width() - inset * 2), 34)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            # The buttons may have a new size, which they only know once every one of them has the new style.
            QTimer.singleShot(0, self, self._fit)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 16, 16)
        painter.setClipPath(shape)
        ratio = self.devicePixelRatioF()
        chosen = self.window_.engine.settings.interface
        look = chosen.landscape, chosen.picture
        # The two pictures are blended while the size changes, so nothing has to be drawn again for each step.
        extra = self.height() - round(self.SMALL + (self.TALL - self.SMALL) * self._open)
        for tall, share in ((False, 1.0), (True, self._open)):
            if share <= 0 or (not tall and self._open >= 1):
                continue
            high = (self.TALL if tall else self.SMALL) + extra
            scene = sky.picture(self._mood, max(1, self.width()), high, self._players if tall else 0, ratio, *look)
            painter.setOpacity(share)
            painter.drawPixmap(0, self.height() - high, scene)
        painter.setOpacity(1.0)
        self._write(painter)

    def _write(self, painter: QPainter) -> None:
        share = self._open
        left = 20 + 6 * share
        room = self.width() - left - 20 - (0 if share > 0.5 else self.power.width() + 16)
        font = theme.display_font(18 + 18 * share)
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        name = QFontMetrics(font).elidedText(self._name, Qt.TextElideMode.ElideRight, int(room))
        painter.drawText(QRectF(left, 11 + 45 * share, room, 24 + 22 * share), Qt.AlignmentFlag.AlignVCenter, name)
        font = theme.body_font(13 + 2 * share, theme.QFont.Weight.Medium)
        painter.setFont(font)
        line = QRectF(left, 35 - 9 * share, room, 20 + 4 * share)
        painter.setPen(QPen(QColor(255, 255, 255, 210), 1.5))
        painter.setBrush(QColor({"good": "#30D158", "warn": "#FFB340", "bad": "#FF6961"}.get(self._role, "#8E8E93")))
        painter.drawEllipse(QRectF(left + 1, line.center().y() - 4.5, 9, 9))
        painter.setPen(QColor("#FFFFFF"))
        words = QFontMetrics(font).elidedText(self._words, Qt.TextElideMode.ElideRight, int(room - 18))
        painter.drawText(line.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, words)
        if share > 0.3 and self._facts:
            painter.setOpacity((share - 0.3) / 0.7)
            facts = QFontMetrics(font).elidedText(self._facts, Qt.TextElideMode.ElideRight, int(room))
            painter.drawText(QRectF(left, 106, room, 26), Qt.AlignmentFlag.AlignVCenter, facts)

    # Readings

    def show_snapshot(self, now: Snapshot, name: str) -> None:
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
        live = now.metrics
        facts = []
        if live is not None:
            facts = [f"{live.players} of {text.count(live.max_players, 'player')}", f"World day {live.days:,}"]
        if now.info is not None and now.info.version:
            facts.append(f"Palworld {now.info.version.removeprefix('v')}")
        view = (name, words, role, sky.mood(now.state, now.asleep), ", ".join(facts), live.players if live else 0)
        if view != (self._name, self._words, self._role, self._mood, self._facts, self._players):
            self._name, self._words, self._role, self._mood, self._facts, self._players = view
            self.setAccessibleName(f"{name}. {words}. {self._facts}")
            self.update()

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
        self._fit()


class Window(QMainWindow):
    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.bridge = Bridge(engine)
        self.latest = engine.snapshot
        self.current = ""
        self._pages: dict[str, Page] = {}
        self.fingers = False
        self._watcher: Watcher | None = None
        self._quitting = False
        self._told_about_tray = False
        self.updating = False
        profile = engine.paths.profile
        self.setWindowTitle(f"{APP_NAME}: {profile}" if profile else APP_NAME)
        self.setMinimumSize(900, 620)

        holder = QWidget()
        across = QHBoxLayout(holder)
        across.setContentsMargins(10, 10, 0, 0)
        across.setSpacing(0)
        side = Side()
        side.setFixedWidth(226)
        down = QVBoxLayout(side)
        down.setContentsMargins(10, 6, 10, 10)
        down.setSpacing(6)
        down.addWidget(Crest())
        self.find = Search("Search")
        self.find.setObjectName("find")
        self.find.setToolTip("Finds pages, features and world settings")
        self.find.textChanged.connect(lambda _: self._fill_nav())
        self.find.returnPressed.connect(self._open_first)
        QShortcut(QKeySequence.StandardKey.Find, self, self.find.setFocus)
        down.addWidget(self.find)
        self.nav = Nav()
        down.addWidget(self.nav, 1)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 10)
        left.addWidget(side)
        across.addLayout(left)
        main = QVBoxLayout()
        main.setSpacing(0)
        self.top = TopBar(self)
        above = QVBoxLayout()
        above.setContentsMargins(10, 0, 10, 0)
        above.addWidget(self.top)
        main.addLayout(above)
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        self.notice = Notice()
        below = QVBoxLayout()
        below.setContentsMargins(10, 0, 10, 10)
        below.addWidget(self.notice)
        main.addLayout(below)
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
        listed = [entry and (entry.id, entry.title, entry.icon, entry.shade) for entry in shown]
        words = self.find.text().lower().split()
        if words:
            listed = search.find(words, [entry for entry in shown if entry], world=not distant)
        self.nav.blockSignals(True)
        self.nav.fill(listed, "" if words else self.current)
        self.nav.blockSignals(False)

    def _open_first(self) -> None:
        if self.nav.count() and (target := self.nav.item(0).data(Qt.ItemDataRole.UserRole)):
            self.open(target)

    @property
    def needs_setup(self) -> bool:
        if self.engine.distant:
            return False
        layout = self.engine.layout
        return layout is None or not layout.installed

    def open(self, target: str) -> None:
        """Open a page. A search result also says which setting to show there, after a colon."""
        page_id, _, detail = target.partition(":")
        self.current = page_id
        self.nav.blockSignals(True)
        self.nav.select(target)
        self.nav.blockSignals(False)
        self.top.spread(page_id == "dashboard")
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
        if detail:
            page.show_detail(detail)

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
        if self._watcher is None and self.windowHandle() is not None:
            self._watcher = Watcher(self.windowHandle(), self._use_fingers)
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
        large = self.fingers if chosen.touch == "auto" else chosen.touch == "on"
        theme.apply(QApplication.instance(), chosen.theme, chosen.accent, large)
        for item in self.findChildren(QWidget):
            item.updateGeometry()
            item.update()

    def _use_fingers(self, fingers: bool) -> None:
        self.fingers = fingers
        if self.engine.settings.interface.touch == "auto":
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
        super().__init__()
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)

    def say(self, words: str, role: str) -> None:
        self.show_for(words, ("Dismiss", self.hide))
        set_role(self.words, role)
        self.icon.show_as(*NOTICES.get(role, NOTICES[""]))
        self._timer.start(30000 if role == "bad" else 7000)
