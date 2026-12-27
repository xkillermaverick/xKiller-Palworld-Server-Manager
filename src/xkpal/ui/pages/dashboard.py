"""How the server is doing, what happened and what is planned."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ...core import addresses, text
from ...core.engine import Link, State
from ...core.events import Event, Kind, Level
from ...core.rest import Player
from .. import theme
from ..widgets import Banner, Card, Chart, Page, button, clear, label, row, set_role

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
SHADE = {Level.WARNING: "warn", Level.ERROR: "bad"}
DOT = {Level.GOOD: "green", Level.WARNING: "orange", Level.ERROR: "red"}
FACES = ("blue", "purple", "pink", "orange", "teal", "indigo", "green", "red")


class Timeline(QWidget):
    """The last twelve hours and the next twelve, with now in the middle."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(84)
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
        width, middle = self.width(), 48.0
        track = QRectF(0, middle - 12, width, 24)

        def place(at: float) -> float:
            return (at - now + HALF) / (2 * HALF) * width

        shape = QPainterPath()
        shape.addRoundedRect(track, 12, 12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillPath(shape, theme.color("field"))
        painter.save()
        painter.setClipPath(shape)
        past = QLinearGradient(0, 0, width / 2, 0)
        past.setColorAt(0, theme.color("blue", 50))
        past.setColorAt(1, theme.color("blue", 130))
        painter.fillRect(QRectF(0, track.top(), width / 2, 24), past)
        painter.restore()
        painter.setFont(theme.body_font(12, theme.QFont.Weight.Medium))
        hour = datetime.fromtimestamp(now - HALF).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while (at := hour.timestamp()) < now + HALF:
            if hour.hour % 3 == 0:
                spot = place(at)
                painter.setPen(QPen(theme.color("text", 36), 1))
                painter.drawLine(QPointF(spot, track.top() + 6), QPointF(spot, track.bottom() - 6))
                if 24 < spot < width - 24:
                    painter.setPen(theme.color("soft"))
                    words = hour.strftime("%I %p").lstrip("0")
                    painter.drawText(QRectF(spot - 30, middle + 17, 60, 18), Qt.AlignmentFlag.AlignHCenter, words)
            hour += timedelta(hours=1)

        marks: list[tuple[float, str]] = []
        card = theme.color("panel")
        for event in self._past:
            spot = place(event.at)
            marks.append((spot, f"{event.title}, {text.clock(datetime.fromtimestamp(event.at))}"))
            painter.setPen(QPen(card, 2))
            painter.setBrush(theme.color(DOT.get(event.level, "blue")))
            painter.drawEllipse(QPointF(spot, middle), 6, 6)
        for at, words in self._plans:
            spot = place(at)
            if spot > width:
                continue
            marks.append((spot, f"{words}, {text.clock(datetime.fromtimestamp(at))}"))
            # A ring is something that has not happened yet.
            painter.setPen(QPen(theme.color("ink"), 2.5))
            painter.setBrush(card)
            painter.drawEllipse(QPointF(spot, middle), 6, 6)

        painter.setPen(QPen(theme.color("text"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(width / 2, middle - 17), QPointF(width / 2, middle + 17))
        words, spot = "Now", width / 2
        if self._mouse is not None and marks:
            mouse = self._mouse
            spot, words = min(marks, key=lambda mark: abs(mark[0] - mouse))
        painter.setFont(theme.body_font(13, theme.QFont.Weight.DemiBold))
        room = painter.fontMetrics().horizontalAdvance(words) + 6
        left = min(max(0.0, spot - room / 2), width - room)
        painter.drawText(QRectF(left, 4, room, 22), Qt.AlignmentFlag.AlignCenter, words)


class Face(QWidget):
    """A round badge with the first letters of a player's name, always in the same color for the same player."""

    def __init__(self, player: Player) -> None:
        super().__init__()
        parts = player.name.split()
        self._letters = (parts[0][:1] + parts[1][:1] if len(parts) > 1 else player.name[:2]).upper()
        self._shade = FACES[sum(player.user_id.encode()) % len(FACES)]
        self.setFixedSize(32, 32)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The darker of the two system colors, so the white letters are easy to read.
        base = theme.QColor(theme.SYSTEM[self._shade][0]).darker(135)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(base)
        painter.drawEllipse(QRectF(0, 0, 32, 32))
        painter.setPen(theme.QColor("#FFFFFF"))
        painter.setFont(theme.body_font(12, theme.QFont.Weight.Bold))
        painter.drawText(QRectF(0, 0, 32, 32), Qt.AlignmentFlag.AlignCenter, self._letters)


class Dashboard(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("")
        self.window_ = window
        self.engine = window.engine
        self.body.setSpacing(12)
        self.banner = Banner()
        self.add(self.banner)

        # Another computer's memory and processor cannot be seen from here.
        self.charts = [Chart("Players", "blue", "users", whole=True), Chart("Server speed", "green", "zap")]
        if not self.engine.distant:
            self.charts += [Chart("Memory", "purple", "memory-stick"), Chart("Processor", "orange", "cpu")]
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        self._across = 0
        self.body.addLayout(self.grid)

        self.next = label("", "soft")
        plan = Card("Today")
        self.timeline = Timeline()
        plan.add(self.timeline)
        plan.add(self.next)
        self.add(plan)
        plan.setVisible(not self.engine.distant)

        self.pair = QHBoxLayout()
        self.pair.setSpacing(12)
        here = Card("Playing now", side=button("Copy address", self._copy, "link") if not self.engine.distant else None)
        self.players = QVBoxLayout()
        self.players.setSpacing(8)
        self.players.setContentsMargins(0, 4, 0, 8)
        here.outer.addLayout(self.players)
        here.outer.addStretch(1)
        self.words = QLineEdit()
        self.words.setPlaceholderText("Message everyone in the game")
        self.words.setMaxLength(200)
        self.words.setAccessibleName("Message to players")
        self.words.returnPressed.connect(self._say)
        self.send = button("Send", self._say)
        self.save = button("Save world", self._save)
        here.add_row(self.words, self.send, self.save)
        recent = Card(
            "Recent events",
            side=None if window.engine.distant else button("Console", lambda: window.open("console"), "link"),
        )
        self.events = QVBoxLayout()
        self.events.setSpacing(9)
        self.events.setContentsMargins(0, 4, 0, 0)
        recent.outer.addLayout(self.events)
        recent.outer.addStretch(1)
        self.pair.addWidget(here, 1)
        self.pair.addWidget(recent, 1)
        self.body.addLayout(self.pair)
        self.finish()
        self._drawn: list[Event] | None = None
        self._here: list[tuple[str, str, int]] | None = None
        self._arrange(4)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange(4 if event.size().width() >= 740 else 2)

    def _arrange(self, across: int) -> None:
        """Four small cards beside each other, or two on a narrow window."""
        if across == self._across:
            return
        self._across = across
        for index, chart in enumerate(self.charts):
            self.grid.addWidget(chart, index // across, index % across)
        for column in range(4):
            self.grid.setColumnStretch(column, 1 if column < min(across, len(self.charts)) else 0)
        way = QHBoxLayout.Direction.LeftToRight if across == 4 else QHBoxLayout.Direction.TopToBottom
        self.pair.setDirection(way)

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
        gap = "None"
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
        self._show_players()
        self._show_events()

    def _no_plans(self) -> str:
        features = self.engine.settings.features
        if features.get("backups") or features.get("scheduled_restart"):
            return "Backups and restarts are planned once the server is running."
        return "No backups or restarts are planned. Turn them on under Automation."

    def _show_players(self) -> None:
        """Up to six names. The Players page has the rest."""
        players = self.window_.latest.players or ()
        here = [(player.user_id, player.name, player.level) for player in players]
        if here == self._here:
            return
        self._here = here
        clear(self.players)
        if not players:
            running = self.window_.latest.running
            words = "Nobody is playing right now." if running else "Players show up here while the server runs."
            self.players.addWidget(label(words, "soft"))
        for player in players[:6]:
            line = row(
                Face(player), label(player.name, "name"), label(f"Level {player.level}", "soft", wrap=False), spacing=10
            )
            line.setStretch(1, 1)
            self.players.addLayout(line)
        if len(players) > 6:
            more = button(f"Show all {len(players)}", lambda: self.window_.open("players"), "link")
            self.players.addLayout(row(more, 1))

    def _show_events(self) -> None:
        recent = list(reversed(self.engine.history.recent(7)))
        if recent == self._drawn:
            return
        self._drawn = recent
        clear(self.events)
        if not recent:
            self.events.addWidget(label("Nothing has happened yet.", "soft"))
        for event in recent:
            words = label(f"{event.title}. {event.detail}" if event.detail else event.title)
            set_role(words, SHADE.get(event.level, ""))
            at = label(text.when(event.at), "soft", wrap=False)
            line = row(words, at, spacing=12)
            line.setStretch(0, 1)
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
                f"{text.count(now.settings_waiting, 'setting')} will change at the next restart.",
                ("Restart now", lambda: window.bridge.attempt(engine.restart_server)),
                ("Review", lambda: window.open("world" if engine.world.waiting else "tuneup")),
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
