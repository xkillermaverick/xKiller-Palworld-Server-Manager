"""Colors, fonts and the style sheet.

The palette comes from the clan artwork: a storm-navy sky, the pale blue of the energy
sword for anything selected, and blood red only for the crest and destructive actions.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from ..core.paths import asset

BODY = "Barlow"
DISPLAY = "Barlow Condensed"


@dataclass(frozen=True, slots=True)
class Palette:
    dark: bool
    window: str
    side: str
    panel: str
    field: str
    raised: str
    line: str
    text: str
    soft: str
    ice: str
    ice_hover: str
    on_ice: str
    band: str
    good: str
    warn: str
    bad: str
    blood: str
    blood_hover: str


DARK = Palette(
    dark=True,
    window="#0F2B3D",
    side="#0A2030",
    panel="#133348",
    field="#1A3B50",
    raised="#24495F",
    line="#5F7F93",
    text="#EDF4F8",
    soft="#AFC5D3",
    ice="#BFE6FA",
    ice_hover="#DDF3FD",
    on_ice="#0A2030",
    band="#6FB4D6",
    good="#7ED6A7",
    warn="#F2BC66",
    bad="#FF8E8E",
    blood="#A51420",
    blood_hover="#C21D2B",
)

LIGHT = Palette(
    dark=False,
    window="#EEF3F6",
    side="#DBE5EB",
    panel="#F8FAFC",
    field="#FFFFFF",
    raised="#CFDCE4",
    line="#7C95A4",
    text="#0B2536",
    soft="#435C6B",
    ice="#1B5C82",
    ice_hover="#124766",
    on_ice="#FFFFFF",
    band="#5C9CBF",
    good="#1B7048",
    warn="#875200",
    bad="#A51420",
    blood="#A51420",
    blood_hover="#840202",
)

ACCENTS = {"ice": "#BFE6FA", "blue": "#3B8ED0", "green": "#2CC985"}

current: Palette = DARK

SHEET = """
* { outline: none; }
QWidget { color: %(text)s; font-family: "Barlow", "Segoe UI"; font-size: 15px; }
QDialogButtonBox { dialogbuttonbox-buttons-have-icons: 0; }
QMainWindow, QDialog, QWidget#page, QWidget#content, QScrollArea, QStackedWidget { background: %(window)s; border: none; }
QWidget#side { background: %(side)s; }
QWidget#topbar { background: %(window)s; border-bottom: 1px solid %(raised)s; }
QWidget#strip { background: %(field)s; border-radius: 6px; }
QWidget#footer { background: %(side)s; }
QToolTip { background: %(raised)s; color: %(text)s; border: 1px solid %(line)s; padding: 6px 8px; font-size: 14px; }

QLabel { background: transparent; }
QLabel[role="title"] { font-family: "Barlow Condensed"; font-size: 32px; font-weight: 600; }
QLabel[role="section"] { font-family: "Barlow Condensed"; font-size: 23px; font-weight: 600; }
QLabel[role="fold"] { font-family: "Barlow Condensed"; font-size: 21px; font-weight: 600; }
QLabel[role="reading"] { font-family: "Barlow Condensed"; font-size: 26px; font-weight: 500; }
QLabel[role="name"] { font-weight: 600; }
QLabel[role="changed"] { font-weight: 600; color: %(ice)s; }
QLabel[role="soft"] { color: %(soft)s; }
QLabel[role="good"] { color: %(good)s; }
QLabel[role="warn"] { color: %(warn)s; }
QLabel[role="bad"] { color: %(bad)s; }
QLabel[role="server"] { font-family: "Barlow Condensed"; font-size: 24px; font-weight: 600; }

QPushButton, QToolButton {
  background: %(raised)s; border: 1px solid transparent; border-radius: 5px;
  padding: 7px 16px; min-height: 20px; font-weight: 500;
}
QPushButton:hover, QToolButton:hover { border-color: %(line)s; }
QPushButton:focus, QToolButton:focus { border: 1px solid %(ice)s; }
QPushButton:pressed, QToolButton:pressed { background: %(field)s; }
QPushButton:disabled, QToolButton:disabled { color: %(line)s; background: %(field)s; }
QPushButton[kind="primary"] { background: %(ice)s; color: %(on_ice)s; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: %(ice_hover)s; }
QPushButton[kind="primary"]:focus { border: 2px solid %(text)s; padding: 6px 15px; }
QPushButton[kind="primary"]:disabled { background: %(field)s; color: %(line)s; }
QPushButton[kind="danger"] { background: %(blood)s; color: #FFFFFF; font-weight: 600; }
QPushButton[kind="danger"]:disabled { background: %(field)s; color: %(line)s; }
QPushButton[kind="danger"]:hover:enabled { background: %(blood_hover)s; }
QPushButton[kind="link"] { background: transparent; color: %(ice)s; padding: 4px 2px; text-align: left; }
QPushButton[kind="link"]:hover { border-color: transparent; text-decoration: underline; }
QPushButton[kind="link"]:focus { border: 1px solid %(ice)s; }
QPushButton::menu-indicator { width: 0; }

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTimeEdit {
  background: %(field)s; border: 1px solid %(line)s; border-radius: 5px; padding: 6px 9px;
  selection-background-color: %(ice)s; selection-color: %(on_ice)s;
}
/* Not for the tall boxes: a height here wins over the one a page asks for. */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTimeEdit { min-height: 20px; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTimeEdit:focus {
  border: 1px solid %(ice)s;
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: %(line)s; border-color: %(raised)s; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button {
  width: 22px; border: none; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow { image: url("%(up)s"); width: 10px; height: 6px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow, QComboBox::down-arrow {
  image: url("%(down)s"); width: 10px; height: 6px;
}
QComboBox::drop-down { border: none; width: 26px; }
QComboBox QAbstractItemView {
  background: %(field)s; border: 1px solid %(line)s; selection-background-color: %(ice)s;
  selection-color: %(on_ice)s; padding: 4px;
}
QPlainTextEdit#log { font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
  font-size: 13px; border-color: %(raised)s; }

QCheckBox { spacing: 9px; min-height: 26px; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid %(line)s; border-radius: 4px; background: %(field)s; }
QCheckBox::indicator:checked { background: %(ice)s; border-color: %(ice)s; image: url("%(check)s"); }
QCheckBox::indicator:focus { border: 2px solid %(ice)s; }

QMenu { background: %(field)s; border: 1px solid %(line)s; padding: 5px; }
QMenu::item { padding: 8px 26px 8px 14px; border-radius: 4px; }
QMenu::item:selected { background: %(ice)s; color: %(on_ice)s; }
QMenu::item:disabled { color: %(line)s; }
QMenu::separator { height: 1px; background: %(raised)s; margin: 5px 8px; }

QTableView {
  background: %(window)s; border: 1px solid %(raised)s; border-radius: 6px; gridline-color: transparent;
  selection-background-color: %(ice)s; selection-color: %(on_ice)s; alternate-background-color: %(window)s;
}
QTableView::item { padding: 7px 10px; border-bottom: 1px solid %(field)s; }
QTableView::item:selected { background: %(ice)s; color: %(on_ice)s; }
QTableView:focus { border-color: %(line)s; }
QHeaderView, QHeaderView::section { background: %(field)s; color: %(soft)s; border: none; font-weight: 500; }
QHeaderView::section { padding: 8px 10px; }

QProgressBar { background: %(raised)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(ice)s; border-radius: 3px; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: %(raised)s; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: %(line)s; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: %(raised)s; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
  background: none; border: none; width: 0; height: 0;
}
"""


def load_fonts() -> None:
    for path in sorted(asset("fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))


def display_font(pixels: int, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    font = QFont(DISPLAY)
    font.setPixelSize(pixels)
    font.setWeight(weight)
    return font


def body_font(pixels: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(BODY)
    font.setPixelSize(pixels)
    font.setWeight(weight)
    return font


def color(name: str, alpha: int = 255) -> QColor:
    value = QColor(getattr(current, name))
    value.setAlpha(alpha)
    return value


@lru_cache(maxsize=64)
def _drawn(name: str, shade: str, pixels: int) -> QPixmap:
    drawing = asset("icons", f"{name}.svg").read_bytes().replace(b"currentColor", shade.encode())
    picture = QPixmap(pixels, pixels)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    QSvgRenderer(QByteArray(drawing)).render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    return picture


def icon(name: str, shade: str, size: int, ratio: float = 1.0) -> QPixmap:
    """A Lucide icon in one of the palette's colors, sharp at any screen size."""
    picture = QPixmap(_drawn(name, getattr(current, shade), round(size * ratio)))
    picture.setDevicePixelRatio(ratio)
    return picture


def _contrast(first: QColor, second: QColor) -> float:
    def light(shade: QColor) -> float:
        parts = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in shade.getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    high, low = sorted((light(first), light(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _with_accent(base: Palette, accent: str) -> Palette:
    """Any color works: it is made lighter or darker until it can be read on the background."""
    shade = QColor(ACCENTS.get(accent, accent))
    if accent == "ice" or not shade.isValid():
        return base
    window = QColor(base.window)
    for _ in range(40):
        if _contrast(shade, window) >= 5:
            break
        hue, strength, light, _alpha = shade.getHslF()
        light = light + 0.02 if base.dark else light - 0.02
        shade = QColor.fromHslF(max(0.0, hue), strength, min(1.0, max(0.0, light)))
    ink = max((QColor("#0A2030"), QColor("#FFFFFF")), key=lambda one: _contrast(one, shade))
    return replace(
        base,
        ice=shade.name(),
        ice_hover=(shade.lighter(112) if base.dark else shade.darker(118)).name(),
        on_ice=ink.name(),
        band=shade.name(),
    )


def apply(app: QApplication, choice: str, accent: str = "ice") -> None:
    global current
    if choice == "system":
        choice = "light" if app.styleHints().colorScheme() is Qt.ColorScheme.Light else "dark"
    dark = choice != "light"
    current = _with_accent(DARK if dark else LIGHT, accent)
    shade = "dark" if dark else "light"
    images = {name: asset("images", f"{name}-{shade}.svg").as_posix() for name in ("up", "down", "check")}
    app.setFont(body_font(15))
    palette = QPalette()
    for role, name in (
        (QPalette.ColorRole.Window, "window"),
        (QPalette.ColorRole.Base, "field"),
        (QPalette.ColorRole.Button, "raised"),
        (QPalette.ColorRole.Text, "text"),
        (QPalette.ColorRole.WindowText, "text"),
        (QPalette.ColorRole.ButtonText, "text"),
        (QPalette.ColorRole.Highlight, "ice"),
        (QPalette.ColorRole.HighlightedText, "on_ice"),
        (QPalette.ColorRole.PlaceholderText, "soft"),
        (QPalette.ColorRole.Link, "ice"),
    ):
        palette.setColor(role, color(name))
    app.setPalette(palette)
    app.setStyleSheet(SHEET % (asdict(current) | images))
