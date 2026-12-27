"""Colors, fonts and the style sheet.

The layout follows Apple's guidelines for the Mac: gray canvas, grouped cards one step
lighter, one accent for whatever is chosen, and system colors only where they mean something.
"""

from __future__ import annotations

import re
import sys
from dataclasses import asdict
from functools import lru_cache
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from ..core import colors, language
from ..core.colors import DARK, Palette
from ..core.paths import asset

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..core.themefile import ThemeFile

# Apple's own font may only be used on Apple's systems, where it is the system font.
MAC = sys.platform == "darwin"
BODY = ".AppleSystemUIFont" if MAC else "Inter"
DISPLAY = ".AppleSystemUIFont" if MAC else "Inter Display"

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
# Larger buttons and rows, for fingers.
blnTouch = False

# A capsule is as high as its words, plus 12 for the edges. Its corner is half of that.
SIZES = {"pill": 18, "round": 15, "spin": 20, "tick": 16, "tick_row": 26, "menu": 6}

SHEET = """
* { outline: none; }
QWidget { color: %(text)s; font-family: %(body)s; font-size: 14px; }
QDialogButtonBox { dialogbuttonbox-buttons-have-icons: 0; }
QMainWindow, QDialog, QWidget#page, QWidget#content, QScrollArea, QStackedWidget { background: %(window)s; border: none; }
QToolTip { background: %(raised)s; color: %(text)s; border: 1px solid %(line)s; padding: 5px 8px; font-size: 13px; }

QLabel { background: transparent; }
QLabel[role="title"] { font-family: %(display)s; font-size: 28px; font-weight: 700; }
QLabel[role="section"] { font-family: %(display)s; font-size: 18px; font-weight: 700; }
QLabel[role="fold"] { font-size: 15px; font-weight: 600; }
QLabel[role="reading"] { font-family: %(display)s; font-size: 24px; font-weight: 600; }
QLabel[role="name"] { font-weight: 500; }
QLabel[role="changed"] { font-weight: 600; color: %(ink)s; }
QLabel[role="soft"] { color: %(soft)s; font-size: 13px; }
QLabel[role="busy"] { color: %(ink)s; }
QLabel[role="good"] { color: %(good)s; }
QLabel[role="warn"] { color: %(warn)s; }
QLabel[role="bad"] { color: %(bad)s; }

/* Capsules: the corner is exactly half of the height, because Qt draws a square when it is more. */
QPushButton, QToolButton {
  background: %(raised)s; border: 2px solid transparent; border-radius: %(round)spx;
  padding: 4px 15px; min-height: %(pill)spx; max-height: %(pill)spx; font-weight: 500;
}
QPushButton:hover, QToolButton:hover { background: %(hover)s; }
QPushButton:focus, QToolButton:focus { border-color: %(ink)s; }
QPushButton:pressed, QToolButton:pressed { background: %(field)s; }
QPushButton:disabled, QToolButton:disabled { color: %(faint)s; background: %(field)s; }
QPushButton[kind="primary"] { background: %(accent)s; color: %(on_accent)s; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: %(accent_hover)s; }
QPushButton[kind="primary"]:focus { border-color: %(text)s; }
QPushButton[kind="primary"]:disabled { background: %(field)s; color: %(faint)s; }
QPushButton[kind="danger"] { background: transparent; border-color: %(raised)s; color: %(bad)s; font-weight: 600; }
QPushButton[kind="danger"]:disabled { border-color: %(field)s; color: %(faint)s; }
QPushButton[kind="danger"]:hover:enabled { background: %(danger)s; border-color: %(danger)s; color: #FFFFFF; }
QPushButton[kind="danger"]:focus { border-color: %(bad)s; }
QPushButton[kind="destroy"] { background: %(danger)s; color: #FFFFFF; font-weight: 600; }
QPushButton[kind="destroy"]:hover { background: %(danger_hover)s; }
QPushButton[kind="destroy"]:focus { border-color: %(text)s; }
QPushButton[kind="link"] { background: transparent; color: %(ink)s; padding: 4px 6px; text-align: left; }
QPushButton[kind="link"]:hover { text-decoration: underline; }
QPushButton[kind="sky"] { background: rgba(14, 18, 30, 120); color: #FFFFFF; font-weight: 600; }
QPushButton[kind="sky"]:hover { background: rgba(14, 18, 30, 170); }
QPushButton[kind="sky"]:pressed { background: rgba(14, 18, 30, 205); }
QPushButton[kind="sky"]:focus { border-color: #FFFFFF; }
QPushButton[kind="sky"]:disabled { background: rgba(14, 18, 30, 70); color: rgba(255, 255, 255, 130); }
QPushButton[kind="sun"] { background: #FFFFFF; color: #10131A; font-weight: 600; padding: 4px 20px; }
QPushButton[kind="sun"]:hover { background: #E6ECF5; }
QPushButton[kind="sun"]:focus { border-color: %(accent)s; }
QPushButton[kind="sun"]:disabled { background: rgba(255, 255, 255, 60); color: rgba(255, 255, 255, 170); }
QPushButton::menu-indicator { width: 0; image: none; }

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTimeEdit {
  background: %(field)s; border: 1px solid %(line)s; border-radius: 8px; padding: 5px 9px;
  selection-background-color: %(accent)s; selection-color: %(on_accent)s;
}
/* Not for the tall boxes: a height here wins over the one a page asks for. */
QLineEdit, QComboBox { min-height: %(pill)spx; }
QSpinBox, QDoubleSpinBox, QTimeEdit { min-height: %(spin)spx; padding: 4px 9px; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTimeEdit:focus {
  border: 2px solid %(ink)s; padding: 4px 8px;
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: %(faint)s; border-color: %(hair)s; }
QLineEdit#find { border-radius: 9px; border-color: transparent; background: %(field)s; }
QLineEdit#find:focus { border-color: %(ink)s; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button {
  width: 22px; border: none; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow { image: url("%(up)s"); width: 10px; height: 6px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow {
  image: url("%(down)s"); width: 10px; height: 6px;
}
QComboBox { background: %(raised)s; border-color: transparent; }
QComboBox:hover { background: %(hover)s; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("%(both)s"); width: 10px; height: 14px; }
QComboBox QAbstractItemView {
  background: %(panel)s; border: 1px solid %(line)s; selection-background-color: %(accent)s;
  selection-color: %(on_accent)s; padding: 4px;
}
QPlainTextEdit { background: %(panel)s; border-color: %(hair)s; border-radius: 12px; padding: 8px 10px; }
QPlainTextEdit:focus { padding: 7px 9px; }
QPlainTextEdit#log { font-family: "SF Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", %(others)s, monospace; font-size: 13px; }

QCheckBox { spacing: 9px; min-height: %(tick_row)spx; }
QCheckBox::indicator { width: %(tick)spx; height: %(tick)spx; border: 1px solid %(line)s; border-radius: 5px; background: %(field)s; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url("%(check)s"); }
QCheckBox::indicator:focus { border: 2px solid %(ink)s; }

QMenu { background: %(panel)s; border: 1px solid %(line)s; padding: 5px; }
QMenu::item { padding: %(menu)spx 26px %(menu)spx 12px; border-radius: 6px; }
QMenu::item:selected { background: %(accent)s; color: %(on_accent)s; }
QMenu::item:disabled { color: %(faint)s; }
QMenu::separator { height: 1px; background: %(hair)s; margin: 5px 10px; }

QTableView {
  background: %(panel)s; border: none; border-radius: 12px; gridline-color: transparent;
  selection-background-color: %(accent)s; selection-color: %(on_accent)s; alternate-background-color: %(panel)s;
}
QTableView::item { padding: 6px 10px; border-bottom: 1px solid %(hair)s; }
QTableView::item:selected { background: %(accent)s; color: %(on_accent)s; border-bottom-color: %(accent)s; }
QHeaderView { background: transparent; border: none; }
QHeaderView::section {
  background: transparent; color: %(soft)s; border: none; border-bottom: 1px solid %(hair)s;
  font-size: 12px; font-weight: 600; padding: 9px 10px 7px 13px;
}

QProgressBar { background: %(raised)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QProgressBar#sky { background: rgba(255, 255, 255, 60); }
QProgressBar#sky::chunk { background: #FFFFFF; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: %(raised)s; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: %(faint)s; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: %(raised)s; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
  background: none; border: none; width: 0; height: 0;
}
"""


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
    fntText = QFont(families(DISPLAY))
    fntText.setPixelSize(round(dblPixels))
    fntText.setWeight(objWeight)
    # Large Latin letters look better a little closer together. Characters that fill a square must not touch.
    if language.current() not in SCRIPTS:
        fntText.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98.5)
    return fntText


def body_font(dblPixels: float, objWeight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Letters for text."""
    fntText = QFont(families(BODY))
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


def apply(
    objApp: QApplication,
    strChoice: str,
    strAccent: str = "blue",
    blnLarge: bool = False,
    objChosen: ThemeFile | None = None,
) -> None:
    """Gives the whole app its look, accent color and size. A theme file brings colors of its own."""
    global objCurrent, objFile, blnTouch
    blnTouch, objFile = blnLarge, objChosen
    if objFile is not None:
        strChoice = objFile.only or strChoice
    objHints = objApp.styleHints()
    # Also colors the window's own title bar.
    objScheme = {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light}.get(strChoice, Qt.ColorScheme.Unknown)
    objHints.setColorScheme(objScheme)
    blnDark = (
        objHints.colorScheme() is not Qt.ColorScheme.Light if objScheme is Qt.ColorScheme.Unknown else strChoice == "dark"
    )
    objCurrent = colors.look(blnDark, strAccent, objFile)
    strShade = "dark" if blnDark else "light"
    dicImages = {strName: asset("images", f"{strName}-{strShade}.svg").as_posix() for strName in ("up", "down", "both")}
    dicImages["check"] = asset(
        "images", "check-dark.svg" if objCurrent.on_accent == "#FFFFFF" else "check-light.svg"
    ).as_posix()
    objApp.setFont(body_font(14))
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
    dicSizes = {"pill": 28, "round": 20, "spin": 30, "tick": 24, "tick_row": 40, "menu": 11} if blnLarge else SIZES
    dicFonts = {
        "body": _named(families(BODY)),
        "display": _named(families(DISPLAY)),
        "others": _named(_other_letters(language.current())) or "monospace",
    }
    strSheet = SHEET % (asdict(objCurrent) | dicImages | dicSizes | dicFonts)
    if small_letters():
        strSheet = re.sub(r"(?<=font-size: )1[2-5](?=px)", lambda mchSize: str(int(mchSize[0]) + 1), strSheet)
    objApp.setStyleSheet(strSheet)
