"""How the save editor marks elements, work, kinds of items and how rare something is, in the window and in the browser.

They are Lucide icons in Apple's system colors. No picture of the game is used, because those belong to Pocketpair.
"""

from __future__ import annotations

from typing import NamedTuple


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
# How rare an item is, in words.
RARE = ("Common", "Uncommon", "Rare", "Epic¦rarity", "Legendary")


def elements(lstElements: list[str]) -> list[Mark]:
    """The marks of a Pal's elements. A Pal nobody knows is neutral."""
    return [ELEMENTS.get(strOne, NEUTRAL) for strOne in lstElements[:2]] or [NEUTRAL]


def rarity(intRarity: int) -> str:
    """The color for how rare an item is."""
    return RARITY[intRarity] if 0 <= intRarity < len(RARITY) else RARITY[-1]
