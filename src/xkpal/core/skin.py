"""How the app and its site look apart from their colors: corners, letters, see-through parts and what is behind it all.

Every choice stands once in PARTS, with what it may be. Theme files, the editor in the app and the style sheet of the
site all go by that list, so a new choice is one line here. Nothing in this file needs a window.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import colors

if TYPE_CHECKING:
    from .colors import Palette
    from .settings.app import InterfaceSettings
    from .themefile import ThemeFile

# A corner this large makes a capsule of anything.
CAPSULE = 99
AUTO = "auto"
# The landscape that is not one of ours but what the theme file brings.
FROM_THEME = "theme"
OWN = "own"
SCENES = {
    "hills": "Grassland",
    "snow": "Frozen peaks",
    "desert": "Desert",
    "volcano": "Volcano",
    "sea": "Sea",
    "aurora": "Northern lights",
    "space": "Space",
    "glow": "Glow",
}
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
MOVING = (".gif", ".webp")
FILMS = (".mp4", ".webm", ".mov")


@dataclass(frozen=True, slots=True)
class Skin:
    """Everything about the look that is not a color."""

    strStyle: str = "mac"
    # How round the corners are, in dots.
    intCards: int = 14
    intButtons: int = CAPSULE
    intBoxes: int = 8
    intRows: int = 8
    # How the chosen page is marked, and if the small pictures stand on colored tiles.
    strChosen: str = "soft"
    strIcons: str = "colored"
    strFont: str = "system"
    strSpace: str = "normal"
    # How much of what is behind it a part lets through, in percent.
    intSeeCards: int = 0
    intSeeSide: int = 0
    intSeeBoxes: int = 0
    intSeeButtons: int = 0
    # What is behind everything: a landscape of ours, or a picture or a video.
    strKind: str = "scene"
    strScene: str = "hills"
    pthFile: Path | None = None
    strPlace: str = "window"
    intDim: int = 0
    intBlur: int = 0
    blnMotion: bool = True
    blnDepth: bool = True

    @property
    def tint(self) -> str:
        """The landscape that colors everything, or nothing when a picture of your own is behind it."""
        return self.strScene if self.strKind == "scene" else ""

    @property
    def film(self) -> bool:
        """Says if a video is behind it."""
        return self.strKind == "file" and self.pthFile is not None and self.pthFile.suffix.lower() in FILMS

    @property
    def whole(self) -> bool:
        """Says if it is behind the whole window, and not only at the top of the dashboard."""
        return self.strPlace == "window"


@dataclass(frozen=True, slots=True)
class Part:
    """One thing that can be changed: its place in a theme file, its name on the screen, and what it may be."""

    strKey: str
    strField: str
    strName: str
    intLeast: int = 0
    intMost: int = 0
    # Each choice with its name on the screen. Empty for a number, and for yes or no.
    tupChoices: tuple[tuple[str, str], ...] = ()

    @property
    def group(self) -> str:
        """The group it stands in, such as shape."""
        return self.strKey.partition(".")[0]

    def allows(self, varValue: Any) -> bool:
        """Says if this can be used as it is."""
        if self.tupChoices:
            return isinstance(varValue, str) and any(varValue == strOne for strOne, _strName in self.tupChoices)
        if self.intMost:
            return type(varValue) is int and self.intLeast <= varValue <= self.intMost
        return type(varValue) is bool

    @property
    def wanted(self) -> str:
        """What it may be, in words for somebody who wrote something else."""
        if self.tupChoices:
            return ", ".join(strOne for strOne, _strName in self.tupChoices)
        return f"{self.intLeast} to {self.intMost}" if self.intMost else "true, false"


SHAPE, SEE, BACK = "shape", "see_through", "background"
PARTS = (
    Part(
        "shape.style",
        "strStyle",
        "Style",
        tupChoices=(
            (AUTO, "Automatic"),
            ("mac", "Mac"),
            ("windows", "Windows"),
            ("gnome", "GNOME"),
            ("ios", "iPhone"),
            ("android", "Android"),
        ),
    ),
    Part("shape.cards", "intCards", "Cards", 0, 32),
    Part("shape.buttons", "intButtons", "Buttons", 0, CAPSULE),
    Part("shape.boxes", "intBoxes", "Boxes", 0, 20),
    Part("shape.rows", "intRows", "List of pages", 0, 24),
    Part(
        "shape.chosen",
        "strChosen",
        "Chosen page",
        tupChoices=(("soft", "Tinted"), ("fill", "Filled"), ("bar", "Bar"), ("gray", "Gray")),
    ),
    Part("shape.icons", "strIcons", "Icons", tupChoices=(("plain", "Plain"), ("colored", "Colored"))),
    Part(
        "shape.font",
        "strFont",
        "Font",
        tupChoices=(("system", "System"), ("inter", "Inter"), ("serif", "Serif"), ("mono", "Monospace")),
    ),
    Part(
        "shape.space",
        "strSpace",
        "Spacing",
        tupChoices=(("compact", "Compact"), ("normal", "Normal"), ("roomy", "Roomy")),
    ),
    Part("see_through.cards", "intSeeCards", "Cards", 0, 90),
    Part("see_through.side", "intSeeSide", "List of pages", 0, 90),
    Part("see_through.boxes", "intSeeBoxes", "Boxes", 0, 90),
    Part("see_through.buttons", "intSeeButtons", "Buttons", 0, 90),
    Part("background.kind", "strKind", "Background", tupChoices=(("scene", "Landscape"), ("file", "File"))),
    Part("background.scene", "strScene", "Landscape", tupChoices=tuple(SCENES.items())),
    Part("background.place", "strPlace", "Place", tupChoices=(("header", "Dashboard"), ("window", "Whole window"))),
    Part("background.dim", "intDim", "Dim", 0, 90),
    Part("background.blur", "intBlur", "Blur", 0, 40),
    Part("background.motion", "blnMotion", "Movement"),
    Part("background.depth", "blnDepth", "Depth"),
)
BY_KEY = {objPart.strKey: objPart for objPart in PARTS}

# What each system is known for. A theme file and the user's own choices come on top of it.
STYLES: dict[str, dict[str, Any]] = {
    "mac": {},
    "windows": {"intCards": 8, "intButtons": 5, "intBoxes": 5, "intRows": 5, "strChosen": "bar"},
    "gnome": {"intCards": 14, "intButtons": 9, "intBoxes": 9, "intRows": 9, "strChosen": "gray"},
    "ios": {"intCards": 22, "intButtons": CAPSULE, "intBoxes": 12, "intRows": 12},
    "android": {"intCards": 20, "intButtons": CAPSULE, "intBoxes": 14, "intRows": 24},
}
# What a part lets through when something is behind the whole window and nobody chose a number.
GLASS = {"intSeeCards": 26, "intSeeSide": 38, "intSeeBoxes": 20, "intSeeButtons": 20}


def here() -> str:
    """The style of the system this computer runs."""
    return {"darwin": "mac", "win32": "windows"}.get(sys.platform, "gnome")


def checked(dicGiven: Mapping[str, Any]) -> dict[str, Any]:
    """Only the choices that are known and may be what they are. For the user's own ones, which come from the settings."""
    return {
        strKey: varValue
        for strKey, varValue in dicGiven.items()
        if (objPart := BY_KEY.get(strKey)) is not None and objPart.allows(varValue)
    }


def dressed(strSystem: str, *lstGiven: Mapping[str, Any]) -> Skin:
    """The look for a system, with each group of choices on top of the one before."""
    dicAll: dict[str, Any] = {}
    for dicGiven in lstGiven:
        dicAll |= dicGiven
    strStyle = dicAll.pop("shape.style", AUTO)
    strStyle = strSystem if strStyle == AUTO else strStyle
    dicFields = {BY_KEY[strKey].strField: varValue for strKey, varValue in dicAll.items()}
    objSkin = Skin(strStyle=strStyle)
    if dicFields.get("strPlace", objSkin.strPlace) == "window":
        objSkin = replace(objSkin, **GLASS)
    return replace(objSkin, **{**STYLES[strStyle], **dicFields})


def worn(objInterface: InterfaceSettings, objFile: ThemeFile | None, strSystem: str = "") -> Skin:
    """The look the user sees: the system's, then the theme file's, then what they changed by hand."""
    dicFile = objFile.dicSkin if objFile is not None else {}
    dicOwn = checked(objInterface.dicLook)
    objSkin = dressed(strSystem or here(), dicFile, dicOwn)
    if objInterface.strLandscape == OWN:
        pthOwn = Path(objInterface.strPicture) if objInterface.strPicture else None
        return replace(objSkin, strKind="file" if pthOwn is not None else "scene", pthFile=pthOwn)
    if objInterface.strLandscape == FROM_THEME:
        pthMedia = objFile.pthMedia if objFile is not None else None
        return replace(objSkin, pthFile=pthMedia, strKind=objSkin.strKind if pthMedia is not None else "scene")
    return replace(objSkin, strKind="scene", strScene=objInterface.strLandscape, pthFile=None)


def veil(objLook: Palette, lstBehind: list[str], intSee: int, intDim: int = 0) -> float:
    """How much of the window's color has to lie over a picture so that words on it can be read, from 0 to 1.

    `lstBehind` has the lightest and the darkest colors of the picture. What the user asked for is the least there is.
    """
    lstGrounds = [(objLook.window, 100), (objLook.panel, intSee)]
    dblVeil = intDim / 100
    while dblVeil < 1.0:
        blnGood = True
        for strOne in lstBehind:
            strShown = colors.mixed(strOne, objLook.window, dblVeil)
            for strGround, intThrough in lstGrounds:
                strUnder = colors.mixed(strGround, strShown, intThrough / 100)
                if min(colors.contrast(objLook.text, strUnder), colors.contrast(objLook.soft, strUnder)) < colors.TEXT:
                    blnGood = False
        if blnGood:
            return dblVeil
        dblVeil += 0.02
    return 1.0


# The site

# Letters that come with each system, for the browser. Inter is sent along, so it is always the last resort.
WEB_FONTS = {
    "mac": '-apple-system, BlinkMacSystemFont, "Inter"',
    "ios": '-apple-system, BlinkMacSystemFont, "Inter"',
    "windows": '"Segoe UI Variable Text", "Segoe UI", "Inter"',
    "gnome": '"Adwaita Sans", "Cantarell", "Inter"',
    "android": 'Roboto, "Inter"',
}
# The same for titles.
WEB_TITLES = {"windows": '"Segoe UI Variable Display", "Segoe UI", "Inter Display"'}
WEB_CHOSEN = {"inter": '"Inter"', "serif": 'ui-serif, Georgia, "Times New Roman"', "mono": "ui-monospace, Consolas"}
SPACES = {"compact": 10, "normal": 14, "roomy": 20}


def _titles(objSkin: Skin) -> str:
    """The letters for large words. Inter has a kind of its own for them."""
    if objSkin.strFont == "inter":
        return '"Inter Display"'
    return WEB_CHOSEN.get(objSkin.strFont) or WEB_TITLES.get(objSkin.strStyle) or WEB_FONTS[objSkin.strStyle]


def _variables(objSkin: Skin) -> str:
    """The look as variables of a style sheet. Every value is one of ours or a number, so nothing else can get in."""
    dicValues = {
        "corner": f"{objSkin.intCards}px",
        "corner-in": f"{max(0, round(min(objSkin.intCards, 24) * 0.6))}px",
        "corner-button": f"{objSkin.intButtons}px",
        "corner-box": f"{objSkin.intBoxes}px",
        "corner-row": f"{objSkin.intRows}px",
        "gap": f"{SPACES[objSkin.strSpace]}px",
        "letters": WEB_CHOSEN.get(objSkin.strFont) or WEB_FONTS[objSkin.strStyle],
        "titles": _titles(objSkin),
        # How the chosen page is marked, and if small pictures stand on colored tiles. The page asks for these two.
        "mark": objSkin.strChosen,
        "icons": objSkin.strIcons,
        "solid-card": f"{100 - objSkin.intSeeCards}%",
        "solid-side": f"{100 - objSkin.intSeeSide}%",
        "solid-box": f"{100 - objSkin.intSeeBoxes}%",
        "solid-button": f"{100 - objSkin.intSeeButtons}%",
        "blur": f"{objSkin.intBlur}px",
    }
    return " ".join(f"--{strName}: {strValue};" for strName, strValue in dicValues.items())


def style_sheet(dicFile: Mapping[str, Any], dicOwn: Mapping[str, Any]) -> str:
    """The variables for the site: one set for each system, or one for all when a style was chosen."""
    objUsual = dressed("windows", dicFile, dicOwn)
    strFixed = (dict(dicFile) | dict(dicOwn)).get("shape.style", AUTO)
    if strFixed != AUTO:
        return f":root {{ {_variables(objUsual)} }}\n"
    strAll = f":root {{ {_variables(objUsual)} }}\n"
    for strStyle in STYLES:
        strAll += f":root[data-os={strStyle}] {{ {_variables(dressed(strStyle, dicFile, dicOwn))} }}\n"
    return strAll
