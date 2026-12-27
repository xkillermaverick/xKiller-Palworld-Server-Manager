"""How the server is doing, what happened and what is planned."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QGridLayout, QLineEdit, QVBoxLayout, QWidget

from ...core import addresses, text
from ...core.engine import Link, State
from ...core.events import Event, Kind, Level
from .. import theme
from ..widgets import Banner, Chart, Page, Section, button, label, set_role

if TYPE_CHECKING:
    from ..window import Window

HALF = 12 * 3600
SHOWN = {
    Kind.STARTED,
    Kind.STOPPED,
    Kind.CRASHED,
    Kind.GAVE_UP,
    Kind.UPDATED,
    Kind.BACKUP_DONE,
    Kind.BACKUP_FAILED,
    Kind.RESTORED,
    Kind.SAVE_STALLED,
    Kind.TASK_FAILED,
}
SHADE = {Level.GOOD: "good", Level.WARNING: "warn", Level.ERROR: "bad"}


class Timeline(QWidget):
    """The last twelve hours and the next twelve, with now in the middle."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(104)
        self.setMouseTracking(True)
        self.setAccessibleName("Timeline of the last and next twelve hours")
        self._past: list[Event] = []
        self._plans: list[tuple[float, str]] = []
        self._mouse: float | None = None

    def show_plan(self, past: list[Event], plans: list[tuple[float, str]]) -> None:
        self._past, self._plans = past, plans
        self.setAccessibleDescription(". ".join(f"{words} {text.when(at)}" for at, words in plans) or "Nothing is planned")
        self.update()

    def mouseMoveEvent(self, event) -> None:
        self._mouse = event.position().x()
        self.update()

    def leaveEvent(self, _event) -> None:
        self._mouse = None
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        now = time.time()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, middle = self.width(), 56.0

        def place(at: float) -> float:
            return (at - now + HALF) / (2 * HALF) * width

        painter.fillRect(QRectF(0, middle - 13, width / 2, 26), theme.color("band", 52))
        painter.fillRect(QRectF(width / 2, middle - 13, width / 2, 26), theme.color("field"))
        painter.setFont(theme.body_font(13))
        hour = datetime.fromtimestamp(now - HALF).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while (at := hour.timestamp()) < now + HALF:
            if hour.hour % 3 == 0:
                spot = place(at)
                painter.setPen(QPen(theme.color("raised"), 1))
                painter.drawLine(QPointF(spot, middle - 13), QPointF(spot, middle + 13))
                if 24 < spot < width - 24:
                    painter.setPen(theme.color("soft"))
                    words = hour.strftime("%I %p").lstrip("0")
                    painter.drawText(QRectF(spot - 30, middle + 18, 60, 18), Qt.AlignmentFlag.AlignHCenter, words)
            hour += timedelta(hours=1)

        marks: list[tuple[float, str, str]] = []
        for event in self._past:
            shade = SHADE.get(event.level, "ice")
            marks.append((place(event.at), shade, f"{event.title}, {text.clock(datetime.fromtimestamp(event.at))}"))
            painter.setPen(QPen(theme.color(shade), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(place(event.at), middle - 9), QPointF(place(event.at), middle + 9))
        for at, words in self._plans:
            spot = place(at)
            if spot > width:
                continue
            marks.append((spot, "ice", f"{words}, {text.clock(datetime.fromtimestamp(at))}"))
            painter.setPen(QPen(theme.color("ice"), 2))
            painter.setBrush(theme.color("window"))
            painter.drawEllipse(QPointF(spot, middle), 6, 6)

        painter.setPen(QPen(theme.color("text"), 2))
        painter.drawLine(QPointF(width / 2, middle - 20), QPointF(width / 2, middle + 20))
        near = None
        if self._mouse is not None and marks:
            mouse = self._mouse
            near = min(marks, key=lambda mark: abs(mark[0] - mouse))
        painter.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        if near is not None:
            spot, _, words = near
            room = painter.fontMetrics().horizontalAdvance(words) + 8
            left = min(max(0.0, spot - room / 2), width - room)
            painter.setPen(theme.color("text"))
            painter.drawText(QRectF(left, 6, room, 22), Qt.AlignmentFlag.AlignVCenter, words)
        else:
            painter.setPen(theme.color("text"))
            painter.drawText(QRectF(width / 2 - 40, 8, 80, 22), Qt.AlignmentFlag.AlignCenter, "Now")


class Dashboard(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Dashboard")
        self.window_ = window
        self.engine = window.engine
        self.banner = Banner()
        self.add(self.banner)
        if not self.engine.distant:
            self.top.addWidget(button("Copy address", self._copy))

        self.day = label("", "soft", wrap=False)
        self.top.insertWidget(1, self.day)
        distant = self.engine.distant
        charts = QGridLayout()
        charts.setHorizontalSpacing(28)
        charts.setVerticalSpacing(18)
        # Another computer's memory and processor cannot be seen from here.
        self.charts = [Chart("Players", whole=True), Chart("Server speed")]
        if not distant:
            self.charts += [Chart("Memory"), Chart("Processor")]
        for index, chart in enumerate(self.charts):
            charts.addWidget(chart, index // 2, index % 2)
        readings = QVBoxLayout()
        readings.setSpacing(10)
        readings.addLayout(charts)
        self.span = label("", "soft")
        readings.addWidget(self.span)
        self.body.addLayout(readings)

        plan = Section("Today")
        self.timeline = Timeline()
        plan.add(self.timeline)
        self.next = label("", "soft")
        plan.add(self.next)
        self.add(plan)
        plan.setVisible(not distant)

        talk = Section("Message everyone in the game")
        self.words = QLineEdit()
        self.words.setPlaceholderText("Restarting in ten minutes")
        self.words.setMaxLength(200)
        self.words.setAccessibleName("Message to players")
        self.words.returnPressed.connect(self._say)
        self.send = button("Send", self._say)
        self.save = button("Save world", self._save)
        talk.add_row(self.words, self.send, self.save)
        self.add(talk)

        recent = Section("Recent events")
        self.events = QVBoxLayout()
        self.events.setSpacing(8)
        recent.outer.addLayout(self.events)
        self.add(recent)
        self.finish()
        self._drawn: list[Event] | None = None

    def _copy(self) -> None:
        address = addresses.home() or "127.0.0.1"
        words = f"{address}:{self.engine.settings.server.launch.port}"
        QGuiApplication.clipboard().setText(words)
        self.window_.say(
            f"Copied {words}. It works for people in your home. Friends elsewhere need the internet address under Server setup."
        )

    def _say(self) -> None:
        words = " ".join(self.words.text().split())
        if words:
            self.window_.bridge.run(lambda: self.engine.say(words), lambda _: self.words.clear(), said="Message sent.")

    def _save(self) -> None:
        self.window_.bridge.run(self.engine.save_world, said="World saved.")

    def refresh(self) -> None:
        if self.window_.needs_setup:
            self.window_.open("dashboard")
            return
        engine, now = self.engine, self.window_.latest
        self._show_banner()
        live = now.metrics
        gap = "-"
        self.day.setText(f"World day {live.days:,}" if live else "")
        self.day.setVisible(bool(live))
        ready = now.link is Link.READY
        for item in (self.words, self.send, self.save):
            item.setEnabled(ready)

        moment = time.time()
        plans = [(at, words) for at, words in ((now.restart_at, "Restart"), (now.backup_at, "Backup")) if at]
        self.timeline.show_plan([item for item in engine.history.recent(since=moment - HALF) if item.kind in SHOWN], plans)
        self.next.setText(
            " ".join(f"{words} {text.when(at, inside=True)}." for at, words in sorted(plans)) or self._no_plans()
        )

        samples = engine.metrics.samples()
        self.span.setText(f"From {text.when(samples[0].at, inside=True)} until now." if len(samples) > 1 else "")
        self.span.setVisible(len(samples) > 1)
        most = live.max_players if live else 32
        self.charts[0].show_values(
            [(s.at, s.players) for s in samples],
            f"{live.players} of {live.max_players}" if live else gap,
            most,
            lambda v: text.count(round(v), "player"),
        )
        self.charts[1].show_values(
            [(s.at, s.fps) for s in samples], f"{live.fps} fps" if live else gap, 60, lambda v: f"{v:.0f} fps"
        )
        if not engine.distant:
            top = max((item.memory for item in samples), default=1024**3) * 1.2
            busiest = max([100.0, *(item.cpu for item in samples)])
            self.charts[2].show_values(
                [(s.at, s.memory) for s in samples], text.size(now.memory) if now.memory else gap, top, text.size
            )
            self.charts[3].show_values(
                [(s.at, s.cpu) for s in samples], f"{now.cpu:.0f}%" if now.running else gap, busiest, lambda v: f"{v:.0f}%"
            )
        self._show_events()

    def _no_plans(self) -> str:
        features = self.engine.settings.features
        if features.get("backups") or features.get("scheduled_restart"):
            return "Backups and restarts are planned once the server is running."
        return "No backups or restarts are planned. Turn them on under Automation."

    def _show_events(self) -> None:
        recent = list(reversed(self.engine.history.recent(12)))
        if recent == self._drawn:
            return
        self._drawn = recent
        from ..widgets import clear, row

        clear(self.events)
        if not recent:
            self.events.addWidget(label("Nothing has happened yet.", "soft"))
        for event in recent:
            at = label(text.when(event.at), "soft", wrap=False)
            at.setFixedWidth(158)
            words = label(f"{event.title}. {event.detail}" if event.detail else event.title)
            set_role(words, SHADE.get(event.level, "") if event.level != Level.GOOD else "")
            line = row(at, words, spacing=12)
            line.setStretch(1, 1)
            line.setAlignment(at, Qt.AlignmentFlag.AlignTop)
            self.events.addLayout(line)

    def _show_banner(self) -> None:
        engine, window, now = self.engine, self.window_, self.window_.latest
        updates, news = engine.features.get("app_updates"), engine.features.get("server_updates")
        if now.link is Link.OFF and engine.world is not None:
            self.banner.show_for(
                "The app cannot see players or save the world, because the server's connection (REST API) is off.",
                ("Turn it on", self._connect),
            )
        elif engine.distant and now.state is State.AWAY:
            refused = now.link is Link.REFUSED
            self.banner.show_for(
                "The server refused the admin password." if refused else "The other computer is not answering.",
                ("Check the connection", lambda: window.open("server")),
            )
        elif now.link is Link.REFUSED:
            self.banner.show_for(
                "The running server uses a different admin password from its settings file. A restart fixes this.",
                ("Restart now", lambda: window.bridge.attempt(engine.restart_server)),
            )
        elif now.settings_waiting and now.running:
            self.banner.show_for(
                f"{text.count(now.settings_waiting, 'world setting')} will change at the next restart.",
                ("Restart now", lambda: window.bridge.attempt(engine.restart_server)),
                ("Review", lambda: window.open("world")),
            )
        elif news is not None and news.available and now.state is not State.INSTALLING:
            self.banner.show_for(
                "A newer Palworld server is out. Players with the new version cannot join until you update.",
                (
                    "Update server",
                    lambda: window.bridge.attempt(lambda: engine.install_server(seconds=60 if now.running else 0)),
                ),
            )
        elif updates is not None and updates.release is not None:
            self.banner.show_for(
                f"Version {updates.release.version} of this app is out.", ("See what is new", lambda: window.open("about"))
            )
        else:
            self.banner.hide()

    def _connect(self) -> None:
        engine = self.engine
        self.window_.bridge.run(
            lambda: engine.world and engine.change_world_settings(engine.world.connection_changes()),
            lambda now: self.window_.say("Turned on." if now else "It turns on at the next restart.", "good" if now else ""),
        )


create = Dashboard
