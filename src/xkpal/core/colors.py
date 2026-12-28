"""The colors of the app and of its site, and the arithmetic that keeps words readable on them.

Nothing here needs a window, so the site and the theme files use the same colors as the app does.
"""

from __future__ import annotations

import colorsys
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .themefile import ThemeFile

# The word for an accent that is the theme's own, instead of one from the list below.
THEME = "theme"
# How well text has to stand out from what is behind it. This is what the rules for accessible pages ask for.
TEXT = 4.5
# Links and other colored words are thin, so they get a little more.
INK = 5.0
# For what is only a hint, such as the words of a button that cannot be used now.
HINT = 2.2


@dataclass(frozen=True, slots=True)
class Palette:
    """Every color of one look, light or dark."""

    dark: bool
    # What everything lies on, and the list of pages with the line beside it.
    window: str
    side: str
    edge: str
    # Cards, and on them the boxes to type in, the buttons, and a button under the pointer.
    panel: str
    field: str
    raised: str
    hover: str
    # The line around a box, and the thinner one between two rows.
    line: str
    hair: str
    # Words: normal ones, explanations, and what cannot be used now.
    text: str
    soft: str
    faint: str
    # Whatever is chosen, the same under the pointer, the words on it, and the same color as words on a card.
    accent: str
    accent_hover: str
    on_accent: str
    ink: str
    # What went well, what needs a look and what went wrong. The last two are for buttons that delete.
    good: str
    warn: str
    bad: str
    danger: str
    danger_hover: str
    # Words that can have a color of their own: titles, and those on buttons, in boxes and in the list of pages.
    title: str
    button_text: str
    field_text: str
    side_text: str
    # The chosen page in the list, the words on it, and a switch that is on.
    chosen: str
    chosen_text: str
    switch: str
    # Other colors for the small pictures in front of a name, under the names in SYSTEM.
    pictures: dict[str, str] = field(default_factory=dict, hash=False)


DARK = Palette(
    dark=True,
    window="#18181A",
    side="#242427",
    edge="#3A3A3E",
    panel="#262629",
    field="#343438",
    raised="#414146",
    hover="#4D4D53",
    line="#56565C",
    hair="#38383C",
    text="#F5F5F7",
    soft="#ACACB2",
    faint="#77777D",
    accent="#0A6FE0",
    accent_hover="#2283F0",
    on_accent="#FFFFFF",
    ink="#5CB0FF",
    good="#30D158",
    warn="#FFB340",
    bad="#FF7A70",
    danger="#D9291F",
    danger_hover="#EA3D33",
    title="#F5F5F7",
    button_text="#F5F5F7",
    field_text="#F5F5F7",
    side_text="#F5F5F7",
    chosen="#1D395A",
    chosen_text="#7BBFFF",
    switch="#0A6FE0",
)

LIGHT = Palette(
    dark=False,
    window="#F0F0F4",
    side="#FBFBFD",
    edge="#DCDCE1",
    panel="#FFFFFF",
    field="#F4F4F7",
    raised="#E4E4E9",
    hover="#D8D8DE",
    line="#C9C9CF",
    hair="#E8E8EC",
    text="#1D1D1F",
    soft="#66666B",
    faint="#A0A0A6",
    accent="#0071E3",
    accent_hover="#0062C4",
    on_accent="#FFFFFF",
    ink="#0064CC",
    good="#187733",
    warn="#965A00",
    bad="#C9251B",
    danger="#D9291F",
    danger_hover="#B81F16",
    title="#1D1D1F",
    button_text="#1D1D1F",
    field_text="#1D1D1F",
    side_text="#1D1D1F",
    chosen="#DCEBFB",
    chosen_text="#005FC2",
    switch="#0071E3",
)

# The names a theme file can give a color. Only "window" and "text" have to be there.
NAMES = tuple(strName for strName in asdict(DARK) if strName not in ("dark", "pictures"))
NEEDED = ("window", "text")
# Colors that are made from another one, unless they were chosen too.
FOLLOW = {
    "panel": ("edge",),
    "raised": ("hover",),
    "line": ("hair",),
    "text": ("title", "button_text", "field_text", "side_text", "soft", "faint"),
    "accent": ("accent_hover", "on_accent", "ink", "switch", "chosen", "chosen_text"),
    "chosen": ("chosen_text",),
}

ACCENTS = {
    "blue": ("Blue", "#0071E3"),
    "purple": ("Purple", "#8944AB"),
    "pink": ("Pink", "#D30F63"),
    "red": ("Clan red", "#C2202B"),
    "orange": ("Orange", "#C04C00"),
    "yellow": ("Yellow", "#F5C400"),
    "green": ("Green", "#248A3D"),
    "ice": ("Ice", "#BFE6FA"),
}
# The color each landscape gives to everything around it. "glow" has none of its own and takes the accent.
TINTS = {
    "hills": "#2E6DB4",
    "snow": "#4F86C6",
    "desert": "#A8743C",
    "volcano": "#A8483A",
    "sea": "#1F86A6",
    "aurora": "#2C937F",
    "space": "#7560C8",
}
# How much of it there is: in grounds, in lines and buttons, and in quiet words.
_TINTED = {
    **dict.fromkeys(("window", "side", "panel"), 0.30),
    **dict.fromkeys(("edge", "field", "raised", "hover", "line", "hair"), 0.24),
    **dict.fromkeys(("soft", "faint"), 0.16),
}
# Apple's system colors: the light one, then the dark one.
SYSTEM = {
    "red": ("#FF3B30", "#FF453A"),
    "orange": ("#FF9500", "#FF9F0A"),
    "yellow": ("#FFCC00", "#FFD60A"),
    "green": ("#34C759", "#30D158"),
    "teal": ("#30B0C7", "#40C8E0"),
    "blue": ("#007AFF", "#0A84FF"),
    "indigo": ("#5856D6", "#5E5CE6"),
    "purple": ("#AF52DE", "#BF5AF2"),
    "pink": ("#FF2D55", "#FF375F"),
    "brown": ("#A2845E", "#AC8E68"),
    "gray": ("#8E8E93", "#8E8E93"),
    "black": ("#3A3A3C", "#48484A"),
}

Parts = tuple[float, float, float]


def parts(strColor: str) -> Parts:
    """The red, green and blue of a color such as #0071E3, each from 0 to 1."""
    return int(strColor[1:3], 16) / 255, int(strColor[3:5], 16) / 255, int(strColor[5:7], 16) / 255


def written(tupParts: Parts) -> str:
    """The other way around: three parts as a color such as #0071E3."""
    return "#" + "".join(f"{round(min(1.0, max(0.0, dblPart)) * 255):02X}" for dblPart in tupParts)


def mixed(strColor: str, strOther: str, dblPart: float) -> str:
    """The first color with a part of the second in it. At 0 it is the first one, at 1 the second."""
    tupColor, tupOther = parts(strColor), parts(strOther)
    dblRed, dblGreen, dblBlue = (
        dblOne * (1 - dblPart) + dblTwo * dblPart for dblOne, dblTwo in zip(tupColor, tupOther, strict=True)
    )
    return written((dblRed, dblGreen, dblBlue))


def strength(strColor: str) -> float:
    """How far a color is from gray, from 0 to 1."""
    return colorsys.rgb_to_hls(*parts(strColor))[2]


def lightness(strColor: str) -> float:
    """How light a color looks to the eye, from 0 to 1."""
    dblRed, dblGreen, dblBlue = (
        dblPart / 12.92 if dblPart <= 0.04045 else ((dblPart + 0.055) / 1.055) ** 2.4 for dblPart in parts(strColor)
    )
    return 0.2126 * dblRed + 0.7152 * dblGreen + 0.0722 * dblBlue


def contrast(strColor: str, strOther: str) -> float:
    """How well two colors can be told apart, from 1 to 21. Text needs at least 4.5."""
    dblLow, dblHigh = sorted((lightness(strColor), lightness(strOther)))
    return (dblHigh + 0.05) / (dblLow + 0.05)


def words_on(strColor: str) -> str:
    """White or nearly black, whichever is easier to read on this color."""
    return max(("#FFFFFF", "#1D1D1F"), key=lambda strOne: contrast(strOne, strColor))


def readable(strColor: str, strBehind: str, dblEnough: float = TEXT) -> str:
    """The same color, made lighter or darker only as far as it takes to read it on what is behind it."""
    blnLighter = lightness(strBehind) < 0.18
    dblHue, dblLight, dblStrength = colorsys.rgb_to_hls(*parts(strColor))
    dblEnd = 1.0 if blnLighter else 0.0
    while contrast(strColor, strBehind) < dblEnough and dblLight != dblEnd:
        dblLight = min(1.0, max(0.0, dblLight + (0.02 if blnLighter else -0.02)))
        strColor = written(colorsys.hls_to_rgb(dblHue, dblLight, dblStrength))
    return strColor


def washed(strColor: str, strTint: str, dblStrength: float) -> str:
    """A gray with a breath of another color, exactly as light to the eye as before, so words on it read the same."""
    dblHue = colorsys.rgb_to_hls(*parts(strTint))[0]
    dblWanted, dblLow, dblHigh = lightness(strColor), 0.0, 1.0
    for _intStep in range(12):
        dblLight = (dblLow + dblHigh) / 2
        strFound = written(colorsys.hls_to_rgb(dblHue, dblLight, dblStrength))
        dblLow, dblHigh = (dblLight, dblHigh) if lightness(strFound) < dblWanted else (dblLow, dblLight)
    return strFound


def tinted(objBase: Palette, strScene: str, strAccent: str = "") -> Palette:
    """The same look in the light of a landscape: blue in the grassland, warm in the desert."""
    strTint = TINTS.get(strScene) or (ACCENTS[strAccent][1] if strAccent in ACCENTS else strAccent)
    if not is_color(strTint):
        return objBase
    # A bright gray shows a color much more than a dark one does.
    dblLess = 1.0 if objBase.dark else 1.5
    dicNew = {
        strName: strColor if strColor == "#FFFFFF" else washed(strColor, strTint, min(1.0, dblStrength * dblLess))
        for strName, dblStrength in _TINTED.items()
        for strColor in (getattr(objBase, strName),)
    }
    return replace(objBase, **dicNew)


def with_accent(objBase: Palette, strAccent: str) -> Palette:
    """The same look with another accent: a name from the list, any color, or the theme's own."""
    strColor = ACCENTS[strAccent][1] if strAccent in ACCENTS else strAccent
    # Blue is what the standard colors are made with, a little lighter in the dark.
    if not is_color(strColor) or (strAccent == "blue" and objBase.accent in (DARK.accent, LIGHT.accent)):
        return objBase
    strInk = readable(strColor, objBase.panel, INK)
    return replace(
        objBase,
        accent=strColor.upper(),
        accent_hover=mixed(strColor, "#FFFFFF" if objBase.dark else "#000000", 0.12),
        on_accent=words_on(strColor),
        ink=strInk,
        switch=strColor.upper(),
        **_chosen(objBase.side, strColor, strInk, objBase.dark),
    )


def _chosen(strSide: str, strAccent: str, strInk: str, blnDark: bool) -> dict[str, str]:
    """The quiet ground of the chosen page, with a little of the accent in it, and words that can be read on it."""
    strGround = mixed(strSide, strAccent, 0.34 if blnDark else 0.14)
    return {"chosen": strGround, "chosen_text": readable(strInk, strGround, TEXT)}


def look(
    blnDark: bool,
    strAccent: str,
    objFile: ThemeFile | None = None,
    dicMixed: Mapping[str, Any] | None = None,
    strScene: str = "",
) -> Palette:
    """The colors for light or dark, from a theme file or the ones that come with the app, in the light of a landscape.

    The chosen accent comes on top of them, and on top of that `dicMixed`, the colors the user mixed for light and dark.
    """
    if objFile is not None:
        objBase = objFile.look(blnDark)
    else:
        objBase = tinted(DARK if blnDark else LIGHT, strScene, strAccent) if strScene else DARK if blnDark else LIGHT
    objLook = with_accent(objBase, strAccent)
    return repainted(objLook, dicMixed.get("dark" if objLook.dark else "light")) if dicMixed else objLook


def repainted(objLook: Palette, varOwn: Any) -> Palette:
    """The same look with some colors of the user's own. What belongs to one of them follows it."""
    dicGiven = varOwn if isinstance(varOwn, dict) else {}
    dicOwn = {strName: strColor for strName, strColor in dicGiven.items() if strName in NAMES and is_color(strColor)}
    if not dicOwn:
        return objLook
    if not fits(objLook, dicOwn):
        # A light look with a dark window would be another look. The rest of the colors can still be used.
        dicOwn = {strName: strColor for strName, strColor in dicOwn.items() if strName not in NEEDED}
    dicAll = {strName: getattr(objLook, strName) for strName in NAMES}
    for strName, tupFollow in FOLLOW.items():
        if strName in dicOwn:
            for strOther in tupFollow:
                dicAll.pop(strOther)
    return completed(dicAll | dicOwn, objLook.pictures)


def fits(objLook: Palette, dicOwn: Mapping[str, str]) -> bool:
    """Says if a light look stays light with these colors, and a dark one dark."""
    strWindow, strText = dicOwn.get("window", objLook.window), dicOwn.get("text", objLook.text)
    return (lightness(strWindow) < lightness(strText)) == objLook.dark


def is_color(strText: object) -> bool:
    """Says if this is a color such as #0071E3. Nothing else ever gets into a style sheet."""
    return (
        isinstance(strText, str)
        and len(strText) == 7
        and strText[0] == "#"
        and all(strLetter in "0123456789abcdefABCDEF" for strLetter in strText[1:])
    )


def completed(dicGiven: dict[str, str], dicPictures: dict[str, str] | None = None) -> Palette:
    """A whole look from as little as a window color and a text color.

    What is missing lies between those two. Words that could not be read are made lighter or darker until they can,
    also when they were given, so a theme can look odd but never lock anybody out.
    """
    strWindow, strText = dicGiven["window"], dicGiven["text"]
    blnDark = lightness(strWindow) < lightness(strText)
    objUsual = DARK if blnDark else LIGHT
    strPanel = dicGiven.get("panel") or (mixed(strWindow, strText, 0.06) if blnDark else mixed(strWindow, "#FFFFFF", 0.75))
    # Words lie on cards and on the window, so the harder of the two decides.
    strBehind = min(strWindow, strPanel, key=lambda strOne: contrast(strText, strOne))
    strText = readable(strText, strBehind, TEXT)
    strAccent = dicGiven.get("accent") or objUsual.accent
    dicFilled = {
        "side": mixed(strWindow, strPanel, 0.85),
        "edge": mixed(strPanel, strText, 0.1),
        "field": mixed(strPanel, strText, 0.07 if blnDark else 0.045),
        "raised": mixed(strPanel, strText, 0.13 if blnDark else 0.12),
        "hover": mixed(strPanel, strText, 0.19 if blnDark else 0.17),
        "line": mixed(strPanel, strText, 0.23),
        "hair": mixed(strPanel, strText, 0.09),
        "soft": mixed(strPanel, strText, 0.64),
        "faint": mixed(strPanel, strText, 0.4),
        "accent": strAccent,
        "accent_hover": mixed(strAccent, "#FFFFFF" if blnDark else "#000000", 0.12),
        "on_accent": words_on(strAccent),
        "ink": strAccent,
        "good": objUsual.good,
        "warn": objUsual.warn,
        "bad": objUsual.bad,
        "danger": objUsual.danger,
        "danger_hover": objUsual.danger_hover,
        **dict.fromkeys(("title", "button_text", "field_text", "side_text"), strText),
        "switch": strAccent,
    } | dicGiven
    dicFilled |= {"window": strWindow, "panel": strPanel, "text": strText}
    for strName in ("soft", "good", "warn", "bad"):
        dicFilled[strName] = readable(dicFilled[strName], strBehind, TEXT)
    dicFilled["ink"] = readable(dicFilled["ink"], strBehind, INK)
    dicFilled["faint"] = readable(dicFilled["faint"], strBehind, HINT)
    # The words on a delete button are always white.
    dicFilled["danger"] = readable(dicFilled["danger"], "#FFFFFF", TEXT)
    dicFilled["danger_hover"] = readable(dicFilled["danger_hover"], "#FFFFFF", 3.6)
    if contrast(dicFilled["on_accent"], dicFilled["accent"]) < TEXT:
        dicFilled["on_accent"] = words_on(dicFilled["accent"])
        # A color halfway between light and dark suits neither white nor black words.
        dicFilled["accent"] = readable(dicFilled["accent"], dicFilled["on_accent"], TEXT)
    dicFilled = _chosen(dicFilled["side"], strAccent, dicFilled["ink"], blnDark) | dicFilled
    for strName, strGround in (
        ("title", strBehind),
        ("button_text", dicFilled["raised"]),
        ("field_text", dicFilled["field"]),
        ("side_text", dicFilled["side"]),
        ("chosen_text", dicFilled["chosen"]),
    ):
        dicFilled[strName] = readable(dicFilled[strName], strGround, TEXT)
    return Palette(
        dark=blnDark,
        **{strName: strColor.upper() for strName, strColor in dicFilled.items()},
        pictures={strName: strColor.upper() for strName, strColor in (dicPictures or {}).items()},
    )


def picture_color(objLook: Palette, strName: str) -> str:
    """The color of a small picture, such as "teal": the theme's own, or Apple's."""
    return objLook.pictures.get(strName) or SYSTEM[strName][objLook.dark]
