"""Where players and bases are, on a plain grid with the same numbers as the in-game map."""

from __future__ import annotations

import colorsys
import math
import zlib
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QFileDialog, QWidget

from ...core.engine import Link
from ...core.rest import Actor, map_position
from .. import theme
from ..forms import FeatureForm
from ..widgets import Page, Table, button, label

if TYPE_CHECKING:
    from ..window import Window

# The part of the world a whole-map picture covers, in map numbers.
LEFT, BOTTOM = (round(value) for value in map_position(-1099400, -724400))
RIGHT, TOP = (round(value) for value in map_position(349400, 724400))


def guild_color(guild_id: str) -> QColor:
    """The same guild always gets the same color."""
    hue = zlib.crc32(guild_id.encode()) % 360 / 360
    red, green, blue = colorsys.hls_to_rgb(hue, 0.66 if theme.current.dark else 0.36, 0.6)
    return QColor.fromRgbF(red, green, blue)


class Chart(QWidget):
    picked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(520)
        self.setMouseTracking(True)
        self.setAccessibleName("Map")
        self.actors: list[Actor] = []
        self.picture: QPixmap | None = None
        self._zoom = 1.0
        self._middle = QPointF((LEFT + RIGHT) / 2, (BOTTOM + TOP) / 2)
        self._drag: QPointF | None = None
        self._mouse: QPointF | None = None

    @property
    def _scale(self) -> float:
        return min(self.width() / (RIGHT - LEFT), self.height() / (TOP - BOTTOM)) * self._zoom

    def _place(self, x: float, y: float) -> QPointF:
        return QPointF(
            self.width() / 2 + (x - self._middle.x()) * self._scale, self.height() / 2 - (y - self._middle.y()) * self._scale
        )

    def _read(self, spot: QPointF) -> QPointF:
        return QPointF(
            self._middle.x() + (spot.x() - self.width() / 2) / self._scale,
            self._middle.y() - (spot.y() - self.height() / 2) / self._scale,
        )

    def center_on(self, actor: Actor) -> None:
        self._middle = QPointF(*map_position(actor.x, actor.y))
        self._zoom = max(self._zoom, 3.0)
        self.update()

    def whole(self) -> None:
        self._zoom, self._middle = 1.0, QPointF((LEFT + RIGHT) / 2, (BOTTOM + TOP) / 2)
        self.update()

    def wheelEvent(self, event) -> None:
        before = self._read(event.position())
        self._zoom = min(30.0, max(1.0, self._zoom * math.pow(1.0015, event.angleDelta().y())))
        self._middle += before - self._read(event.position())
        self.update()
        event.accept()

    def mousePressEvent(self, event) -> None:
        self._drag = event.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self, _event) -> None:
        self._drag = None
        self.unsetCursor()

    def mouseMoveEvent(self, event) -> None:
        self._mouse = event.position()
        if self._drag is not None:
            self._middle += self._read(self._drag) - self._read(event.position())
            self._drag = event.position()
        self.update()

    def leaveEvent(self, _event) -> None:
        self._mouse = None
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), theme.color("side"))
        if self.picture is not None:
            painter.drawPixmap(
                QRectF(self._place(LEFT, TOP), self._place(RIGHT, BOTTOM)), self.picture, QRectF(self.picture.rect())
            )
        self._grid(painter)
        near: tuple[float, Actor] | None = None
        painter.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        for actor in sorted(self.actors, key=lambda item: item.kind == "Player"):
            spot = self._place(*map_position(actor.x, actor.y))
            if actor.kind == "Player":
                painter.setPen(QPen(theme.color("side"), 2))
                painter.setBrush(theme.color("accent"))
                painter.drawEllipse(spot, 6, 6)
                self._words(painter, spot, actor.name)
            else:
                painter.setPen(QPen(theme.color("side"), 1.5))
                painter.setBrush(guild_color(actor.guild_id))
                painter.drawRect(QRectF(spot.x() - 5, spot.y() - 5, 10, 10))
            if self._mouse is not None:
                away = math.dist((spot.x(), spot.y()), (self._mouse.x(), self._mouse.y()))
                if away < 14 and (near is None or away <= near[0]):
                    near = away, actor
        if near is not None and near[1].kind != "Player":
            self._words(painter, self._place(*map_position(near[1].x, near[1].y)), f"Base of {near[1].guild or 'no guild'}")
        if self._mouse is not None:
            at = self._read(self._mouse)
            self._words(painter, QPointF(-2, self.height() - 14), f"{at.x():.0f}, {at.y():.0f}")

    def _words(self, painter: QPainter, spot: QPointF, words: str) -> None:
        room = painter.fontMetrics().horizontalAdvance(words) + 12
        left = spot.x() + 10 if spot.x() + 10 + room < self.width() else spot.x() - 10 - room
        box = QRectF(left, spot.y() - 11, room, 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("side", 215))
        painter.drawRoundedRect(box, 3, 3)
        painter.setPen(theme.color("text"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, words)

    def _grid(self, painter: QPainter) -> None:
        step = next(size for size in (50, 100, 200, 500, 1000) if size * self._scale >= 56 or size == 1000)
        first, last = self._read(QPointF(0, self.height())), self._read(QPointF(self.width(), 0))
        painter.setFont(theme.body_font(12))
        for number in range(math.ceil(first.x() / step) * step, int(last.x()) + 1, step):
            spot = self._place(number, 0).x()
            painter.setPen(QPen(theme.color("line" if number == 0 else "raised", 150), 1))
            painter.drawLine(QPointF(spot, 0), QPointF(spot, self.height()))
            painter.setPen(theme.color("soft"))
            painter.drawText(QPointF(spot + 4, 14), str(number))
        for number in range(math.ceil(first.y() / step) * step, int(last.y()) + 1, step):
            spot = self._place(0, number).y()
            painter.setPen(QPen(theme.color("line" if number == 0 else "raised", 150), 1))
            painter.drawLine(QPointF(0, spot), QPointF(self.width(), spot))
            if spot > 34:
                painter.setPen(theme.color("soft"))
                painter.drawText(QPointF(4, spot - 4), str(number))


class Map(Page):
    WIDTH = 1500

    def __init__(self, window: Window) -> None:
        super().__init__("Map")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        form = FeatureForm(window.bridge, "world_map", lambda _on: self.refresh())
        self.words = label("", "soft")
        form.inside.add(self.words)
        self.chart = Chart()
        form.inside.add_row(self.chart, joined=False)
        self.remove = button("Remove picture", lambda: self._use(""))
        form.inside.add_row(
            button("Show whole map", self.chart.whole), button("Use your own map picture", self._choose), self.remove, 1
        )
        self.bases = Table(
            [
                ("Guild", lambda a: a.guild or "No guild", lambda a: a.guild.lower()),
                ("Map position", lambda a: "{}, {}".format(*map_position(a.x, a.y)), None),
            ],
            "No bases to show.",
            icon="map",
            height=280,
            name="Bases",
        )
        self.bases.picked.connect(lambda: self.bases.current and self.chart.center_on(self.bases.current))
        form.inside.add(label("Bases", "section"))
        form.inside.add(self.bases, joined=True)
        self.add(form)
        self.finish()
        self._timer = QTimer(self, interval=5000)
        self._timer.timeout.connect(self._ask)
        self._asking = False
        self._use(self.engine.settings.interface.map_picture)

    def shown(self) -> None:
        self._timer.start()
        self._ask()

    def hidden(self) -> None:
        self._timer.stop()

    def _choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self.window_, "Choose a picture of the whole map", "", "Pictures (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            self._use(path)

    def _use(self, path: str) -> None:
        picture = QPixmap(path) if path and Path(path).is_file() else QPixmap()
        if path and picture.isNull():
            self.window_.say("That picture could not be opened.", "bad")
            path = ""
        self.chart.picture = None if picture.isNull() else picture
        self.remove.setVisible(self.chart.picture is not None)
        if self.engine.settings.interface.map_picture != path:
            self.engine.settings.interface.map_picture = path
            self.bridge.save_soon()
        self.chart.update()

    def _ask(self) -> None:
        if self._asking or not self.engine.settings.features.get("world_map") or self.window_.latest.link is not Link.READY:
            return
        self._asking = True

        def read() -> list[Actor] | None:
            try:
                return [actor for actor in self.engine.client().world_actors() if actor.kind in ("Player", "PalBox")]
            except Exception:
                return None

        self.bridge.run(read, self._show)

    def _show(self, actors: list[Actor] | None) -> None:
        self._asking = False
        if actors is None:
            self.words.setText("The running server is not sharing its map. It starts doing that at its next restart.")
            self.words.show()
            return
        self.words.hide()
        self.chart.actors = actors
        self.chart.update()
        self.bases.fill([actor for actor in actors if actor.kind == "PalBox"])

    def refresh(self) -> None:
        if self.window_.latest.link is not Link.READY:
            self.words.setText("The map fills in while the server is running.")
            self.words.show()
            self.chart.actors = []
            self.chart.update()


create = Map
