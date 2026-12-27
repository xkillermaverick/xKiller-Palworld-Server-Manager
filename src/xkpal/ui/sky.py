"""The view behind the server's name. It shows how the server is doing, as a weather app shows the weather.

Running follows the time of day and lights one lantern for each player. Stopped is a quiet night, starting is
dawn, stopping is dusk, and a server that does not answer is under gray cloud. The words say the same.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from ..core.engine import State


@dataclass(frozen=True, slots=True)
class Mood:
    """Colors from the top of the sky down to the horizon, and what is in it."""

    sky: tuple[str, str, str]
    far: str
    near: str
    glow: str = ""
    stars: float = 0.0
    moon: bool = False
    sun: float = 0.0
    clouds: str = ""
    lights: bool = False


MOODS = {
    "day": Mood(("#0A4FA8", "#2378CF", "#7DBBEC"), "#2F6FA6", "#17496B", "#FFF3C4", sun=0.74, clouds="#FFFFFF", lights=True),
    "morning": Mood(
        ("#1D4C94", "#5F7FBE", "#F6C08E"), "#6C6A97", "#2C3A63", "#FFD9A0", sun=0.2, clouds="#FFE7D2", lights=True
    ),
    "evening": Mood(
        ("#2A2A6E", "#9A4778", "#F79A5B"), "#6B3B6C", "#2B2147", "#FFC27A", sun=0.14, clouds="#FFC9A3", lights=True
    ),
    "night": Mood(("#0B1744", "#1E3677", "#4F6BB0"), "#24407E", "#101E49", "#9DB7FF", stars=0.8, moon=True, lights=True),
    "asleep": Mood(("#0D0F1C", "#1B1F36", "#33395A"), "#222742", "#10121F", stars=1.0, moon=True),
    "dawn": Mood(("#1F2458", "#6C4482", "#F29A76"), "#4E3A6E", "#211F42", "#FFB98A", stars=0.35, sun=0.02),
    "dusk": Mood(("#17153C", "#4B2A5E", "#B9566A"), "#38264F", "#17132C", "#E58A7A", stars=0.5, sun=-0.12),
    "storm": Mood(("#22272E", "#3A424C", "#5C6672"), "#39424C", "#1C2127", clouds="#8A949F"),
}


# Each landscape's name, and how much of its own ground color the hills take on.
LANDSCAPES = {
    "hills": ("Grassland", "#2F8F5B", 0.24),
    "snow": ("Frozen peaks", "#C9DCF2", 0.3),
    "desert": ("Desert", "#E0A35A", 0.3),
    "volcano": ("Volcano", "#7A2B22", 0.3),
}


def mood(state: State, asleep: bool = False, hour: float | None = None) -> str:
    if asleep or state in (State.STOPPED, State.NO_SERVER):
        return "asleep"
    if state in (State.STARTING, State.INSTALLING):
        return "dawn"
    if state is State.STOPPING:
        return "dusk"
    if state is State.AWAY:
        return "storm"
    if hour is None:
        now = datetime.now()
        hour = now.hour + now.minute / 60
    if 5 <= hour < 9:
        return "morning"
    if 9 <= hour < 17:
        return "day"
    return "evening" if 17 <= hour < 20.5 else "night"


def blend(first: QColor, second: QColor, share: float) -> QColor:
    return QColor.fromRgbF(*(a * (1 - share) + b * share for a, b in zip(first.getRgbF(), second.getRgbF(), strict=True)))


def _ridge(wide: float, base: float, rise: float, seed: float) -> QPainterPath:
    """Hills that keep their shape while the window changes size."""
    path = QPainterPath(QPointF(0, base + rise * 3))
    x = 0.0
    while x <= wide + 12:
        back = (wide - x) / 100
        wave = (
            math.sin(back * 0.62 + seed) * 0.55
            + math.sin(back * 1.31 + seed * 2.3) * 0.3
            + math.sin(back * 2.9 + seed) * 0.1
        )
        path.lineTo(x, base - rise * (0.5 + 0.5 * wave))
        x += 6
    path.lineTo(wide + 12, base + rise * 3)
    path.closeSubpath()
    return path


def _tree(painter: QPainter, foot: QPointF, tall: float, shade: QColor) -> None:
    """The great tree on the horizon."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    trunk = QPainterPath(foot + QPointF(-tall * 0.13, tall * 0.1))
    trunk.cubicTo(
        foot + QPointF(-tall * 0.03, -tall * 0.05),
        foot + QPointF(-tall * 0.03, -tall * 0.42),
        foot + QPointF(-tall * 0.12, -tall * 0.62),
    )
    trunk.lineTo(foot + QPointF(tall * 0.12, -tall * 0.62))
    trunk.cubicTo(
        foot + QPointF(tall * 0.03, -tall * 0.4),
        foot + QPointF(tall * 0.03, -tall * 0.1),
        foot + QPointF(tall * 0.15, tall * 0.1),
    )
    crown = QPainterPath()
    for x, y, wide, high in (
        (-0.36, -0.57, 0.34, 0.15),
        (0.37, -0.6, 0.36, 0.16),
        (-0.2, -0.7, 0.4, 0.2),
        (0.2, -0.74, 0.4, 0.2),
        (0.0, -0.82, 0.38, 0.2),
        (0.0, -0.64, 0.56, 0.18),
    ):
        blob = QPainterPath()
        blob.addEllipse(foot + QPointF(x * tall, y * tall), wide * tall / 1.7, high * tall / 1.5)
        crown = crown.united(blob)
    painter.drawPath(trunk.united(crown))


def _cloud(painter: QPainter, at: QPointF, size: float, shade: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(at.x() - size, at.y(), size * 2, size * 0.42), size * 0.21, size * 0.21)
    for x, radius in ((-0.42, 0.34), (0.08, 0.46), (0.52, 0.28)):
        puff = QPainterPath()
        puff.addEllipse(QPointF(at.x() + x * size, at.y() + size * 0.12), radius * size, radius * size)
        shape = shape.united(puff)
    cut = QPainterPath()
    cut.addRect(QRectF(at.x() - size * 1.2, at.y() - size, size * 2.4, size * 1.42))
    painter.drawPath(shape.intersected(cut))


def _peaks(painter: QPainter, wide: float, ground: float, high: float, shade: QColor, snow: QColor, small: bool) -> None:
    """Sharp mountains with white tops."""
    middle = wide * 0.5 if small else wide - max(170, wide * 0.2)
    painter.setPen(Qt.PenStyle.NoPen)
    for x, tall, broad in ((-0.95, 0.4, 0.62), (0.85, 0.46, 0.66), (0.0, 0.68, 0.72)):
        top = QPointF(middle + x * high * 0.8, ground - tall * high)
        left, right = top + QPointF(-broad * high, tall * high), top + QPointF(broad * high, tall * high)
        body = QPainterPath(top)
        body.lineTo(right)
        body.lineTo(left)
        body.closeSubpath()
        painter.setBrush(shade.lighter(round(100 + 10 * tall)))
        painter.drawPath(body)
        cap = QPainterPath(top)
        for share, down in ((0.3, 0.3), (0.16, 0.24), (0.06, 0.34), (-0.05, 0.23), (-0.16, 0.33), (-0.3, 0.3)):
            cap.lineTo(top + QPointF(share * broad * high, down * tall * high))
        cap.closeSubpath()
        painter.setBrush(snow)
        painter.drawPath(cap)


def _mesas(painter: QPainter, wide: float, ground: float, high: float, shade: QColor, small: bool) -> None:
    """Flat-topped rocks, as in the desert."""
    middle = wide * 0.5 if small else wide - max(150, wide * 0.2)
    painter.setPen(Qt.PenStyle.NoPen)
    for x, tall, broad, lighter in ((-1.0, 0.34, 0.3, 112), (0.95, 0.42, 0.34, 112), (0.0, 0.56, 0.42, 100)):
        at, w, h = middle + x * high, broad * high, tall * high
        rock = QPainterPath(QPointF(at - w * 0.62, ground - h))
        for dx, dy in ((0.62, 1), (0.66, 0.8), (0.78, 0.76), (0.84, 0.42), (1.1, 0.34), (1.45, 0)):
            rock.lineTo(QPointF(at + w * dx, ground - h * dy))
        for dx, dy in ((-1.45, 0), (-1.08, 0.36), (-0.82, 0.44), (-0.76, 0.78), (-0.65, 0.82)):
            rock.lineTo(QPointF(at + w * dx, ground - h * dy))
        rock.closeSubpath()
        painter.setBrush(shade.lighter(lighter))
        painter.drawPath(rock)


def _volcano(painter: QPainter, wide: float, ground: float, high: float, shade: QColor, lit: bool, small: bool) -> None:
    """A smoking mountain. It glows while the server runs."""
    middle = wide * 0.5 if small else wide - max(170, wide * 0.2)
    top = ground - high * 0.6
    painter.setPen(Qt.PenStyle.NoPen)
    for index in range(5):
        reach = high * (0.07 + 0.035 * index)
        painter.setBrush(QColor(210, 200, 205, 58 - index * 9))
        painter.drawEllipse(QPointF(middle + index * high * 0.13, top - high * (0.04 + 0.055 * index)), reach * 1.5, reach)
    if lit:
        glow = QRadialGradient(QPointF(middle, top), high * 0.42)
        glow.setColorAt(0, QColor(255, 120, 50, 200))
        glow.setColorAt(1, QColor(255, 90, 40, 0))
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(middle, top), high * 0.42, high * 0.42)
    cone = QPainterPath(QPointF(middle - high * 0.13, top))
    cone.lineTo(middle - high * 0.05, top + high * 0.035)
    cone.lineTo(middle + high * 0.06, top + high * 0.03)
    cone.lineTo(middle + high * 0.13, top)
    cone.cubicTo(
        middle + high * 0.3, top + high * 0.32, middle + high * 0.5, ground - high * 0.12, middle + high * 0.95, ground
    )
    cone.lineTo(middle - high * 0.95, ground)
    cone.cubicTo(
        middle - high * 0.5, ground - high * 0.12, middle - high * 0.3, top + high * 0.32, middle - high * 0.13, top
    )
    painter.setBrush(shade)
    painter.drawPath(cone)
    if lit:
        painter.setPen(QPen(QColor("#FF9A4A"), max(1.5, high * 0.013), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for x, bend, down in ((-0.03, -0.05, 0.3), (0.03, 0.09, 0.22)):
            flow = QPainterPath(QPointF(middle + x * high, top + high * 0.035))
            flow.cubicTo(
                QPointF(middle + (x - bend * 0.4) * high, top + high * down * 0.4),
                QPointF(middle + (x + bend * 1.4) * high, top + high * down * 0.7),
                QPointF(middle + (x + bend) * high, top + high * down),
            )
            painter.drawPath(flow)


def _own(painter: QPainter, path: str, look: Mood, wide: int, high: int, ratio: float) -> bool:
    """Your own picture, filling the space. It gets darker while the server is not running."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid():
        return False
    target = QSize(round(wide * ratio), round(high * ratio))
    # Read at the size it is shown, so a large photo does not fill the memory.
    reader.setScaledSize(size.scaled(target, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    photo = QPixmap.fromImage(reader.read())
    if photo.isNull():
        return False
    photo.setDevicePixelRatio(ratio)
    painter.drawPixmap(QPointF((wide - photo.width() / ratio) / 2, (high - photo.height() / ratio) / 2), photo)
    painter.fillRect(0, 0, wide, high, QColor(0, 0, 0, 40 if look.lights else 130))
    return True


@lru_cache(maxsize=8)
def picture(name: str, wide: int, high: int, players: int, ratio: float, landscape: str = "hills", own: str = "") -> QPixmap:
    """The whole scene. Kept, so moving the mouse over the buttons does not draw it again."""
    look = MOODS[name]
    image = QPixmap(round(wide * ratio), round(high * ratio))
    image.setDevicePixelRatio(ratio)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if landscape == "own" and own and _own(painter, own, look, wide, high, ratio):
        _shade(painter, wide, high, 130)
        painter.end()
        return image
    _, soil, share = LANDSCAPES.get(landscape, LANDSCAPES["hills"])
    fill = QLinearGradient(0, 0, 0, high)
    for place, shade in zip((0.0, 0.5, 1.0), look.sky, strict=True):
        fill.setColorAt(place, QColor(shade))
    painter.fillRect(0, 0, wide, high, fill)

    small = high < 150
    ground = high - (6 if small else 26)
    rise = min(high * 0.2, 46)
    center = QPointF(wide * 0.5 if small else wide - max(150, wide * 0.2), ground)

    if look.stars:
        for index in range(110):
            x, y = (index * 0.6180339887) % 1 * wide, ((index * 0.7548776662) % 1) ** 1.3 * high * 0.75
            bright = 0.35 + 0.65 * ((index * 0.5698402909) % 1)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, round(210 * look.stars * bright)))
            painter.drawEllipse(QPointF(x, y), 0.5 + 0.7 * bright, 0.5 + 0.7 * bright)
    light = QPointF(wide - max(90, wide * 0.1), high * 0.3)
    if look.sun:
        light = QPointF(wide - max(250, wide * 0.38), ground - look.sun * high * 0.85)
    if look.glow:
        reach = high * (1.5 if look.sun else 0.9)
        halo = QRadialGradient(light, reach)
        glow = QColor(look.glow)
        for place, strength in ((0.0, 150), (0.25, 70), (1.0, 0)):
            glow.setAlpha(strength)
            halo.setColorAt(place, glow)
        painter.fillRect(0, 0, wide, high, halo)
    size = 13.0 if small else 21.0
    painter.setPen(Qt.PenStyle.NoPen)
    if look.sun:
        painter.setBrush(QColor(look.glow).lighter(106))
        painter.drawEllipse(light, size, size)
    elif look.moon and not small:
        moon, bite = QPainterPath(), QPainterPath()
        moon.addEllipse(light, size * 0.86, size * 0.86)
        bite.addEllipse(light + QPointF(-size * 0.42, -size * 0.2), size * 0.78, size * 0.78)
        painter.setBrush(QColor("#EEF2FF"))
        painter.drawPath(moon.subtracted(bite))
    if look.clouds:
        shade = QColor(look.clouds)
        heavy = name == "storm"
        spots = (
            ((0.52, 0.24, 46), (0.7, 0.13, 62), (0.92, 0.27, 74), (0.36, 0.1, 40))
            if heavy
            else ((0.55, 0.2, 34), (0.95, 0.2, 44))
        )
        for x, y, reach in spots:
            shade.setAlpha(90 if heavy else 105)
            _cloud(painter, QPointF(x * wide, y * high), reach * (0.45 if small else 1), shade)

    def tint(near: float) -> QColor:
        return blend(blend(QColor(look.far), QColor(look.near), near), QColor(soil), share * (1 if look.lights else 0.35))

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(tint(0.0))
    painter.drawPath(_ridge(wide, ground - rise * 0.9, rise * 1.1, 1.0))
    shown, base = high * (0.62 if small else 0.66), ground - rise * 0.6
    if landscape == "snow":
        _peaks(
            painter, wide, base, high, tint(0.3), blend(tint(0.1), QColor("#FFFFFF"), 0.62 if look.lights else 0.25), small
        )
    elif landscape == "desert":
        _mesas(painter, wide, base, high, tint(0.32), small)
    elif landscape == "volcano":
        _volcano(painter, wide, base, high, tint(0.4), look.lights, small)
    else:
        _tree(painter, center + QPointF(0, -rise * 0.95), shown, tint(0.28))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(tint(0.5))
    painter.drawPath(_ridge(wide, ground - rise * 0.25, rise * 0.95, 3.4))
    painter.setBrush(tint(1.0))
    front = _ridge(wide, ground + rise * 0.35, rise * 0.8, 5.1)
    painter.drawPath(front)
    if not small:
        _camp(painter, front, wide, look, tint(1.0), players)

    _shade(painter, wide, high, 108)
    painter.end()
    return image


def _shade(painter: QPainter, wide: int, high: int, strength: int) -> None:
    """Keeps white words easy to read on the bright skies."""
    shadow = QLinearGradient(0, 0, wide * 0.72, 0)
    shadow.setColorAt(0, QColor(0, 0, 0, strength))
    shadow.setColorAt(0.6, QColor(0, 0, 0, round(strength * 0.85)))
    shadow.setColorAt(1, QColor(0, 0, 0, 0))
    painter.fillRect(0, 0, wide, high, shadow)


def _camp(painter: QPainter, hill: QPainterPath, wide: int, look: Mood, shade: QColor, players: int) -> None:
    """The base on the near hill: its windows are lit while the server runs, with a lantern for each player."""

    def top(x: float) -> float:
        # The hill is drawn from left to right, one point every six pixels.
        point = hill.elementAt(min(hill.elementCount() - 3, max(1, round(x / 6) + 1)))
        return point.y

    warm = QColor("#FFD27A")
    start = wide - 170.0
    wall = shade.darker(128)
    for offset, size in ((0, 26), (38, 19), (68, 23)):
        x = start + offset
        w, h = size, size * 0.72
        y = top(x + w / 2) + 3
        house = QPainterPath(QPointF(x, y))
        house.lineTo(x, y - h)
        house.lineTo(x + w / 2, y - h * 1.75)
        house.lineTo(x + w, y - h)
        house.lineTo(x + w, y)
        house.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(wall)
        painter.drawPath(house)
        painter.setBrush(warm if look.lights else QColor(255, 255, 255, 26))
        pane = 4.6
        painter.drawRoundedRect(QRectF(x + w * 0.24, y - h * 0.72, pane, pane), 0.8, 0.8)
        painter.drawRoundedRect(QRectF(x + w * 0.58, y - h * 0.72, pane, pane), 0.8, 0.8)
    if not look.lights:
        return
    for index in range(min(players, 32)):
        x = start - (16 + index * 15)
        y = top(x) - 9
        painter.setPen(QPen(wall, 1.4))
        painter.drawLine(QPointF(x, y), QPointF(x, y + 12))
        halo = QRadialGradient(QPointF(x, y), 11)
        halo.setColorAt(0, QColor(255, 205, 110, 190))
        halo.setColorAt(1, QColor(255, 205, 110, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(x, y), 11, 11)
        painter.setBrush(QColor("#FFE9B8"))
        painter.drawEllipse(QPointF(x, y), 2.3, 2.3)
