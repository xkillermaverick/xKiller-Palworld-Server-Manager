"""The icons and colors of the save editor: elements, work, kinds of items, and how rare something is.

They are Lucide icons in Apple's system colors. No picture of the game is used, because those belong to Pocketpair.
"""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen

from .. import theme


class Mark(NamedTuple):
    """How something looks, and what to call it."""

    strIcon: str
    strShade: str
    strName: str


NEUTRAL = Mark("circle", "gray", "Neutral")
# By the name the save has for them.
ELEMENTS = {
    "Normal": NEUTRAL,
    "Fire": Mark("flame", "orange", "Fire"),
    "Water": Mark("droplet", "blue", "Water"),
    "Leaf": Mark("leaf", "green", "Grass"),
    "Electricity": Mark("zap", "yellow", "Electric"),
    "Ice": Mark("snowflake", "teal", "Ice¦element"),
    "Earth": Mark("mountain", "brown", "Ground"),
    "Dark": Mark("moon", "purple", "Dark¦element"),
    "Dragon": Mark("origami", "indigo", "Dragon"),
}
WORK = {
    "EmitFlame": Mark("flame", "orange", "Kindling"),
    "Watering": Mark("droplet", "blue", "Watering"),
    "Seeding": Mark("sprout", "green", "Planting"),
    "GenerateElectricity": Mark("zap", "yellow", "Generating electricity"),
    "Handcraft": Mark("hammer", "brown", "Handiwork"),
    "Collection": Mark("hand", "green", "Gathering"),
    "Deforest": Mark("axe", "brown", "Lumbering"),
    "Mining": Mark("pickaxe", "gray", "Mining"),
    "Transport": Mark("package", "orange", "Transporting"),
    "MonsterFarm": Mark("wheat", "yellow", "Farming"),
    "ProductMedicine": Mark("pill", "pink", "Medicine production"),
    "OilExtraction": Mark("fuel", "black", "Oil extraction"),
    "Cool": Mark("snowflake", "teal", "Cooling"),
}
ITEMS = {
    "Weapon": Mark("sword", "red", "Weapon"),
    "Pal Weapon": Mark("sword", "red", "Weapon"),
    "Armor": Mark("shirt", "blue", "Armor"),
    "Accessory": Mark("gem", "purple", "Accessory"),
    "Food": Mark("drumstick", "orange", "Food"),
    "Consumable": Mark("flask-conical", "pink", "Consumable"),
    "Material": Mark("box", "brown", "Material"),
    "Essential": Mark("key-round", "yellow", "Key item"),
    "Glider": Mark("wind", "teal", "Glider"),
    "Sphere": Mark("circle-dot", "teal", "Sphere¦item"),
    "Ammo": Mark("crosshair", "gray", "Ammo"),
    "Schematic": Mark("scroll-text", "blue", "Schematic"),
    "Sphere Modifier": Mark("circle-dot", "indigo", "Sphere modifier"),
}
OTHER_ITEM = Mark("package", "gray", "Item")
# Common, uncommon, rare, epic, legendary, as in the game.
RARITY = ("gray", "green", "blue", "purple", "orange")
FEMALE, MALE = Mark("venus", "pink", "Female"), Mark("mars", "blue", "Male")
ALPHA, LUCKY = Mark("crown", "red", "Alpha"), Mark("sparkles", "yellow", "Lucky")
ODD = Mark("circle-alert", "orange", "Unusual")
AWAKE, ILL = Mark("sun", "orange", "Awakened"), Mark("heart", "red", "Not healthy")


def elements(lstElements: list[str]) -> list[Mark]:
    """The marks of a Pal's elements. A Pal nobody knows is neutral."""
    return [ELEMENTS.get(strOne, NEUTRAL) for strOne in lstElements[:2]] or [NEUTRAL]


def rarity(intRarity: int) -> str:
    """The color for how rare an item is."""
    return RARITY[intRarity] if 0 <= intRarity < len(RARITY) else RARITY[-1]


def ground(recSpot: QRectF, lstMarks: list[Mark]) -> QLinearGradient:
    """A gradient from the first element to the second. With only one it gets a little darker."""
    brsFill = QLinearGradient(recSpot.topLeft(), recSpot.bottomRight())
    clrFirst = theme.color(lstMarks[0].strShade)
    clrLast = theme.color(lstMarks[-1].strShade) if len(lstMarks) > 1 else clrFirst.darker(128)
    brsFill.setColorAt(0, clrFirst.darker(104))
    brsFill.setColorAt(1, clrLast.darker(112))
    return brsFill


def orb(pntCanvas: QPainter, recSpot: QRectF, lstMarks: list[Mark]) -> None:
    """A round badge in the colors of the elements, with the icon of the first one."""
    pntCanvas.save()
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    pntCanvas.setPen(QPen(QColor(255, 255, 255, 46), 1))
    pntCanvas.setBrush(ground(recSpot, lstMarks))
    pntCanvas.drawEllipse(recSpot.adjusted(0.5, 0.5, -0.5, -0.5))
    glyph(pntCanvas, recSpot.center(), lstMarks[0].strIcon, "#FFFFFF", round(recSpot.width() * 0.5))
    pntCanvas.restore()


def glyph(pntCanvas: QPainter, posMiddle: QPointF, strIcon: str, strShade: str, intSize: int) -> None:
    """An icon around a point, always on whole pixels so it stays sharp."""
    pixIcon = theme.icon(strIcon, strShade, intSize, pntCanvas.device().devicePixelRatioF())
    pntCanvas.drawPixmap(round(posMiddle.x() - intSize / 2), round(posMiddle.y() - intSize / 2), pixIcon)


def star(pntCanvas: QPainter, posMiddle: QPointF, dblSize: float, strShade: str) -> None:
    """A small filled star."""
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(theme.color(strShade))
    pntCanvas.drawPolygon(
        [QPointF(posMiddle.x() + dblX * dblSize / 2, posMiddle.y() + dblY * dblSize / 2) for dblX, dblY in _STAR]
    )


# The ten corners of a star, from the top and with the clock.
_STAR = (
    *((0.0, -1.0), (0.29, -0.4), (0.95, -0.31), (0.48, 0.15), (0.59, 0.81)),
    *((0.0, 0.5), (-0.59, 0.81), (-0.48, 0.15), (-0.95, -0.31), (-0.29, -0.4)),
)
