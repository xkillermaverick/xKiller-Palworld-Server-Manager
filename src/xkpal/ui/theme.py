"""Colors, fonts and shapes of the app.

The layout follows Apple's guidelines for the Mac: gray canvas, grouped cards one step lighter, one accent for whatever
is chosen, and system colors only where they mean something. Corners and letters follow the system the app runs on.
"""

from __future__ import annotations

import gc
import re
import sys
from dataclasses import asdict
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from ..core import colors, language, skin
from ..core.colors import DARK, Palette
from ..core.paths import asset
from ..core.skin import Skin
from .sheet import SHEET

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

    from ..core.settings.app import InterfaceSettings
    from ..core.themefile import ThemeFile

# The letters for text and for titles. The first one that this computer has is used, and Inter comes with the app.
# Apple's own font may only be used on Apple's systems, where it is the system font.
MAC = sys.platform == "darwin"
INTER = ("Inter", "Inter Display")
SYSTEM_FONTS = {
    "darwin": ((".AppleSystemUIFont", ".AppleSystemUIFont"),),
    "win32": (("Segoe UI Variable Text", "Segoe UI Variable Display"), ("Segoe UI", "Segoe UI")),
}
# What the desktops on Linux come with. Another font that somebody chose for the desktop may lack weights or signs.
DESKTOP_FONTS = (
    "Adwaita Sans",
    "Cantarell",
    "Ubuntu Sans",
    "Ubuntu",
    "Noto Sans",
    "Inter",
    "Fira Sans",
    "Open Sans",
    "Roboto",
)
SERIF = ("New York", "Georgia", "Noto Serif", "Liberation Serif", "DejaVu Serif", "Times New Roman")
MONO = ("SF Mono", "Menlo", "Cascadia Mono", "Consolas", "Adwaita Mono", "DejaVu Sans Mono", "Liberation Mono")

# The letters above cover Latin and Cyrillic only. For the other languages each system brings its own, and they have to
# be named: left alone, Qt takes any font that has the character, which gives Japanese the Chinese forms and mixes light
# with bold. First Windows, then the Mac, then Linux.
SCRIPTS = {
    "ja": ("Yu Gothic UI", "Meiryo UI", "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP"),
    "ko": ("Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans CJK KR", "Noto Sans KR"),
    "zh-Hans": ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "Noto Sans SC"),
    "zh-Hant": ("Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC", "Noto Sans TC"),
    "th": ("Leelawadee UI", "Thonburi", "Noto Sans Thai UI", "Noto Sans Thai", "Noto Sans Thai Looped"),
}


objCurrent: Palette = DARK
# The theme file the colors come from. None for the ones of the app.
objFile: ThemeFile | None = None
# Shapes, see-through parts and what is behind it all.
objSkin = Skin()
# Larger buttons and rows, for fingers.
blnTouch = False

# Heights without and with fingers. A button is as high as its words, plus 12 for the edges.
SIZES = {"pill": 18, "spin": 20, "tick": 16, "tick_row": 26, "menu": 6}
SIZES_TOUCH = {"pill": 28, "spin": 30, "tick": 24, "tick_row": 40, "menu": 11}


def load_fonts() -> None:
    """Loads the letters that come with the app."""
    for pthLocation in sorted(asset("fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(pthLocation))


@lru_cache(maxsize=32)
def _other_letters(strCode: str) -> tuple[str, ...]:
    """The fonts of this computer for the scripts that Inter lacks, those of the language in use first."""
    setHere = set(QFontDatabase.families())
    lstCodes = sorted(SCRIPTS, key=lambda strOther: strOther != strCode)
    lstFound = [next((strName for strName in SCRIPTS[strOther] if strName in setHere), "") for strOther in lstCodes]
    return tuple(filter(None, lstFound))


@lru_cache(maxsize=8)
def _letters(strFont: str, strStyle: str) -> tuple[str, str]:
    """The font for text and the one for titles, by what was chosen and what this computer has."""
    setHere = set(QFontDatabase.families())
    if strFont in ("serif", "mono"):
        strFound = next((strName for strName in (SERIF if strFont == "serif" else MONO) if strName in setHere), "")
        return (strFound, strFound) if strFound else INTER
    # A style of another system keeps the letters that come with the app, as the real ones are not here.
    if strFont == "system" and strStyle == skin.here():
        for tupPair in SYSTEM_FONTS.get(sys.platform, ()):
            if MAC or set(tupPair) <= setHere:
                return tupPair
        strDesktop = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
        if sys.platform.startswith("linux") and strDesktop in DESKTOP_FONTS:
            return strDesktop, strDesktop
    return INTER


def letters() -> tuple[str, str]:
    """The font for text and the one for titles in the look of now."""
    return _letters(objSkin.strFont, objSkin.strStyle)


def small_letters() -> bool:
    """Thai letters are drawn smaller than Latin ones of the same size, so small text gets one pixel more."""
    return language.current() == "th"


def families(strFirst: str) -> list[str]:
    """A font, and behind it the ones for every script it does not have. Players write their names in all of them."""
    return [strFirst, *_other_letters(language.current())]


def _named(lstFamilies: Iterable[str]) -> str:
    """Fonts the way a style sheet wants them."""
    return ", ".join(f'"{strName}"' for strName in lstFamilies)


def display_font(dblPixels: float, objWeight: QFont.Weight = QFont.Weight.Bold) -> QFont:
    """Letters for titles."""
    fntText = QFont(families(letters()[1]))
    fntText.setPixelSize(round(dblPixels))
    fntText.setWeight(objWeight)
    # Large Latin letters look better a little closer together. Characters that fill a square must not touch.
    if language.current() not in SCRIPTS:
        fntText.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98.5)
    return fntText


def body_font(dblPixels: float, objWeight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Letters for text."""
    fntText = QFont(families(letters()[0]))
    fntText.setPixelSize(round(dblPixels) + (small_letters() and dblPixels <= 15))
    fntText.setWeight(objWeight)
    return fntText


def color(strName: str, intAlpha: int = 255) -> QColor:
    """A color of the palette, or one of Apple's system colors."""
    strShade = (
        colors.picture_color(objCurrent, strName)
        if strName in colors.SYSTEM
        else getattr(objCurrent, strName)
        if hasattr(objCurrent, strName)
        else strName
    )
    clrValue = QColor(strShade)
    clrValue.setAlpha(intAlpha)
    return clrValue


def see(strName: str, intSee: int) -> QColor:
    """A color of the palette that lets some of what is behind it through."""
    return color(strName, round(255 * (100 - intSee) / 100))


def _written(clrValue: QColor) -> str:
    """A color the way a style sheet wants it."""
    return f"rgba({clrValue.red()}, {clrValue.green()}, {clrValue.blue()}, {clrValue.alpha()})"


def calm() -> bool:
    """True when the computer is set to show less movement."""
    objHints = QApplication.styleHints()
    try:
        return objHints.accessibility().motionPreference() == Qt.MotionPreference.ReducedMotion
    except AttributeError:
        return False


@lru_cache(maxsize=96)
def _drawn(strName: str, strShade: str, intPixels: int) -> QPixmap:
    """Draws an icon from its file in one color."""
    bytDrawing = asset("icons", f"{strName}.svg").read_bytes().replace(b"currentColor", strShade.encode())
    pixPicture = QPixmap(intPixels, intPixels)
    pixPicture.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(pixPicture)
    QSvgRenderer(QByteArray(bytDrawing)).render(pntCanvas, QRectF(0, 0, intPixels, intPixels))
    pntCanvas.end()
    return pixPicture


def icon(strName: str, strShade: str, intSize: int, dblRatio: float = 1.0) -> QPixmap:
    """A Lucide icon in one of the theme's colors, sharp at any screen size."""
    pixPicture = QPixmap(_drawn(strName, color(strShade).name(), round(intSize * dblRatio)))
    pixPicture.setDevicePixelRatio(dblRatio)
    return pixPicture


def draw_tile(pntCanvas: QPainter, recBox: QRectF, strName: str, strShade: str) -> None:
    """A white icon on a small colored square, as in the Mac's settings."""
    clrBase = color(strShade)
    pntCanvas.save()
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    brsFill = QLinearGradient(recBox.topLeft(), recBox.bottomLeft())
    brsFill.setColorAt(0, clrBase.lighter(112))
    brsFill.setColorAt(1, clrBase.darker(112))
    pntCanvas.setPen(QPen(QColor(255, 255, 255, 38), 1))
    pntCanvas.setBrush(brsFill)
    dblCorner = recBox.width() * 0.27
    pntCanvas.drawRoundedRect(recBox.adjusted(0.5, 0.5, -0.5, -0.5), dblCorner, dblCorner)
    intSize = round(recBox.width() * 0.62)
    pixPicture = icon(strName, "#FFFFFF", intSize, pntCanvas.device().devicePixelRatioF())
    pntCanvas.drawPixmap(recBox.center() - QRectF(0, 0, intSize, intSize).center(), pixPicture)
    pntCanvas.restore()


def _colored(objApp: QApplication) -> None:
    """Tells Qt the colors, for what it paints without the style sheet."""
    objPalette = QPalette()
    for objRole, strName in (
        (QPalette.ColorRole.Window, "window"),
        (QPalette.ColorRole.Base, "field"),
        (QPalette.ColorRole.Button, "raised"),
        (QPalette.ColorRole.Text, "text"),
        (QPalette.ColorRole.WindowText, "text"),
        (QPalette.ColorRole.ButtonText, "text"),
        (QPalette.ColorRole.Highlight, "accent"),
        (QPalette.ColorRole.HighlightedText, "on_accent"),
        (QPalette.ColorRole.PlaceholderText, "soft"),
        (QPalette.ColorRole.Link, "ink"),
    ):
        objPalette.setColor(objRole, color(strName))
    objApp.setPalette(objPalette)


def _values(blnDark: bool) -> dict[str, object]:
    """Everything the style sheet has a gap for."""
    strShade = "dark" if blnDark else "light"
    dicImages = {strName: asset("images", f"{strName}-{strShade}.svg").as_posix() for strName in ("up", "down", "both")}
    strCheck = "check-dark.svg" if objCurrent.on_accent == "#FFFFFF" else "check-light.svg"
    dicImages["check"] = asset("images", strCheck).as_posix()
    dicSizes = SIZES_TOUCH if blnTouch else SIZES
    dicCorners = {
        "round": min(objSkin.intButtons, (dicSizes["pill"] + 12) // 2),
        "box": min(objSkin.intBoxes, (dicSizes["pill"] + 12) // 2),
        "card": min(objSkin.intCards, 18),
        "small": min(objSkin.intBoxes, 6),
    }
    dicSeen = {
        "ground": "transparent" if objSkin.whole else objCurrent.window,
        "see_card": _written(see("panel", objSkin.intSeeCards)),
        "see_box": _written(see("field", objSkin.intSeeBoxes)),
        "see_button": _written(see("raised", objSkin.intSeeButtons)),
    }
    strBody, strDisplay = letters()
    dicFonts = {
        "body": _named(families(strBody)),
        "display": _named(families(strDisplay)),
        "others": _named(_other_letters(language.current())) or "monospace",
    }
    return asdict(objCurrent) | dicImages | dicSizes | dicCorners | dicSeen | dicFonts


def apply(
    objApp: QApplication,
    strChoice: str,
    strAccent: str = "blue",
    blnLarge: bool = False,
    objChosen: ThemeFile | None = None,
    objWorn: Skin | None = None,
    dicMixed: Mapping[str, Any] | None = None,
) -> None:
    """Gives the whole app its look, accent color and size. A theme file brings colors and shapes of its own."""
    global objCurrent, objFile, objSkin, blnTouch
    blnTouch, objFile = blnLarge, objChosen
    objSkin = objWorn or skin.dressed(skin.here(), objFile.dicSkin if objFile is not None else {})
    if objFile is not None:
        strChoice = objFile.only or strChoice
    objHints = objApp.styleHints()
    # Also colors the window's own title bar.
    objScheme = {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light}.get(strChoice, Qt.ColorScheme.Unknown)
    objHints.setColorScheme(objScheme)
    blnDark = (
        objHints.colorScheme() is not Qt.ColorScheme.Light if objScheme is Qt.ColorScheme.Unknown else strChoice == "dark"
    )
    objCurrent = colors.look(blnDark, strAccent, objFile, dicMixed, objSkin.tint)
    strSheet = SHEET % _values(blnDark)
    if small_letters():
        strSheet = re.sub(r"(?<=font-size: )1[2-5](?=px)", lambda mchSize: str(int(mchSize[0]) + 1), strSheet)
    # Qt goes through a list of all widgets here. When Python throws away one of a closed window meanwhile, it crashes.
    blnCleans = gc.isenabled()
    gc.disable()
    try:
        objApp.setFont(body_font(14))
        _colored(objApp)
        objApp.setStyleSheet(strSheet)
    finally:
        if blnCleans:
            gc.enable()


def wear(objApp: QApplication, objInterface: InterfaceSettings, pthThemes: Path, blnFingers: bool = False) -> None:
    """Gives the app the look that stands in the settings."""
    from ..core import themefile

    blnLarge = blnFingers if objInterface.strTouch == "auto" else objInterface.strTouch == "on"
    objChosen = themefile.find(objInterface.strThemeFile, pthThemes)
    objWorn = skin.worn(objInterface, objChosen)
    dicMixed = objInterface.dicColors
    apply(objApp, objInterface.strTheme, objInterface.strAccent, blnLarge, objChosen, objWorn, dicMixed)
