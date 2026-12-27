"""Choosing how the app looks, by picture instead of by name."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QHBoxLayout, QWidget

from . import sky, theme

Paint = Callable[[QPainter, QRectF, str], None]
OWN = "own"


class Choice(QAbstractButton):
    """One of several, of which exactly one is chosen."""

    def __init__(self, key: str, name: str) -> None:
        super().__init__()
        self.key = key
        self.setText(name)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class Choices(QWidget):
    def __init__(self, name: str, items: Sequence[Choice], current: str, picked: Callable[[str], None], gap: int) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self._items = {item.key: item for item in items}
        self._group = QButtonGroup(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(gap)
        for item in items:
            self._group.addButton(item)
            item.clicked.connect(lambda _on=False, key=item.key: picked(key))
            row.addWidget(item)
        row.addStretch(1)
        self.choose(current)

    def choose(self, key: str) -> None:
        self._items.get(key, next(iter(self._items.values()))).setChecked(True)


class Thumb(Choice):
    WIDE, HIGH = 124, 74

    def __init__(self, key: str, name: str, paint: Paint) -> None:
        super().__init__(key, name)
        self._paint = paint

    def sizeHint(self) -> QSize:
        return QSize(self.WIDE + 8, self.HIGH + 32)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(4, 4, self.WIDE, self.HIGH)
        shape = QPainterPath()
        shape.addRoundedRect(box, 9, 9)
        painter.save()
        painter.setClipPath(shape)
        self._paint(painter, box, self.key)
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(theme.color("line"), 1))
        painter.drawRoundedRect(box, 9, 9)
        chosen = self.isChecked()
        if chosen or self.hasFocus():
            painter.setPen(QPen(theme.color("ink" if chosen else "soft"), 3 if chosen else 2))
            painter.drawRoundedRect(box.adjusted(-2.5, -2.5, 2.5, 2.5), 11.5, 11.5)
        painter.setFont(theme.body_font(13, theme.QFont.Weight.DemiBold if chosen else theme.QFont.Weight.Normal))
        painter.setPen(theme.color("text" if chosen else "soft"))
        painter.drawText(QRectF(0, self.HIGH + 11, self.width(), 20), Qt.AlignmentFlag.AlignCenter, self.text())


class Gallery(Choices):
    """Small pictures of each choice."""

    def __init__(
        self, name: str, options: Sequence[tuple[str, str, Paint]], current: str, picked: Callable[[str], None]
    ) -> None:
        super().__init__(name, [Thumb(*option) for option in options], current, picked, 8)


class Swatch(Choice):
    def __init__(self, key: str, name: str, shade: str) -> None:
        super().__init__(key, name)
        self.shade = shade

    def sizeHint(self) -> QSize:
        return QSize(34, 34)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = QPointF(17, 17)
        painter.setPen(QPen(theme.color("line"), 1))
        if self.shade:
            painter.setBrush(QColor(self.shade))
        else:
            wheel = QConicalGradient(middle, 90)
            for step in range(7):
                wheel.setColorAt(step / 6, QColor.fromHsvF((step % 6) / 6, 0.72, 0.95))
            painter.setBrush(wheel)
        painter.drawEllipse(middle, 11, 11)
        if self.isChecked() or self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.color("text" if self.isChecked() else "soft"), 2))
            painter.drawEllipse(middle, 15, 15)
        if self.isChecked():
            dark = QColor("#1D1D1F")
            shade = QColor(self.shade or "#8944AB")
            light = theme.contrast(QColor("#FFFFFF"), shade) >= theme.contrast(dark, shade)
            painter.drawPixmap(
                10, 10, theme.icon("check", "#FFFFFF" if light else dark.name(), 14, self.devicePixelRatioF())
            )


class Swatches(Choices):
    """The accent colors, and a color wheel for any other."""

    def __init__(self, current: str, picked: Callable[[str], None]) -> None:
        items = [Swatch(key, name, shade) for key, (name, shade) in theme.ACCENTS.items()]
        self._own = Swatch(OWN, "Your own color", "")
        super().__init__("Accent color", [*items, self._own], "blue", picked, 4)
        self.choose(current)

    def choose(self, key: str) -> None:
        own = key.startswith("#")
        self._own.shade = key if own else ""
        super().choose(OWN if own else key)
        self._own.update()


def paint_scene(painter: QPainter, box: QRectF, key: str) -> None:
    """A landscape in the evening, drawn large and shown small."""
    scene = sky.picture("evening", 420, 200, 4, 1.0, key)
    part = QRectF(420 - 200 * box.width() / box.height(), 0, 200 * box.width() / box.height(), 200)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(box, scene, part)


def paint_theme(painter: QPainter, box: QRectF, key: str) -> None:
    """The app itself in light, dark, or half and half."""
    _window(painter, box, theme.DARK if key == "dark" else theme.LIGHT)
    if key == "system":
        half = QPainterPath()
        half.addRect(QRectF(box.center().x(), box.top(), box.width() / 2, box.height()))
        painter.setClipPath(half, Qt.ClipOperation.IntersectClip)
        _window(painter, box, theme.DARK)


def _window(painter: QPainter, box: QRectF, look: theme.Palette) -> None:
    painter.fillRect(box, QColor(look.window))
    painter.setPen(Qt.PenStyle.NoPen)

    def block(x: float, y: float, wide: float, high: float, shade: str) -> None:
        painter.setBrush(QColor(shade))
        painter.drawRoundedRect(QRectF(box.left() + x, box.top() + y, wide, high), 3.5, 3.5)

    block(6, 6, 28, 62, look.side)
    block(9, 11, 22, 7, theme.current.accent)
    for y in (22, 31, 40):
        block(9, y, 18, 4, look.raised)
    block(39, 6, 79, 24, "#2A5DA8")
    block(39, 34, 37, 34, look.panel)
    block(81, 34, 37, 34, look.panel)
    block(43, 40, 20, 4, look.faint)
    block(85, 40, 20, 4, look.faint)
