"""Choosing how the app looks, by picture instead of by name."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QWidget

from ...core import colors
from ...core.colors import DARK, LIGHT, THEME, Palette
from ...core.language import shown
from .. import scenery, theme
from ..flow import Flow
from ..focus import framed

if TYPE_CHECKING:
    from ...core.themefile import ThemeFile

Paint = Callable[[QPainter, QRectF, str], None]
OWN = "own"


class Choice(QAbstractButton):
    """One of several, of which exactly one is chosen."""

    def __init__(self, strKey: str, strName: str) -> None:
        """One choice that is shown as a picture."""
        super().__init__()
        self.strKey = strKey
        self.setText(shown(strName))
        self.setAccessibleName(shown(strName))
        self.setToolTip(shown(strName))
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class Choices(QWidget):
    """A row of pictures of which one is chosen."""

    def __init__(
        self, strName: str, lstItems: Sequence[Choice], strCurrent: str, fncPicked: Callable[[str], None], intGap: int
    ) -> None:
        """Puts the choices in a row and marks the current one."""
        super().__init__()
        self.setAccessibleName(shown(strName))
        self._dicItems = {cboItem.strKey: cboItem for cboItem in lstItems}
        self._wgtGroup = QButtonGroup(self)
        layRow = Flow(self, intGap)
        layRow.setContentsMargins(0, 2, 0, 2)
        for cboItem in lstItems:
            self._wgtGroup.addButton(cboItem)
            cboItem.clicked.connect(lambda _blnOn=False, strKey=cboItem.strKey: fncPicked(strKey))
            layRow.addWidget(cboItem)
        self.choose(strCurrent)

    def choose(self, strKey: str) -> None:
        """Marks a choice without passing it on."""
        self._dicItems.get(strKey, next(iter(self._dicItems.values()))).setChecked(True)


class Thumb(Choice):
    """A small picture with a name under it."""

    WIDE, HIGH = 124, 74

    def __init__(self, strKey: str, strName: str, objPaint: Paint) -> None:
        """Remembers how to paint the picture."""
        super().__init__(strKey, strName)
        self._fncPaint = objPaint

    def sizeHint(self) -> QSize:
        """Room for the picture and the name."""
        return QSize(self.WIDE + 8, self.HIGH + 32)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the picture, the name and a ring around the chosen one."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(4, 4, self.WIDE, self.HIGH)
        shpOutline = QPainterPath()
        shpOutline.addRoundedRect(recBox, 9, 9)
        pntCanvas.save()
        pntCanvas.setClipPath(shpOutline)
        self._fncPaint(pntCanvas, recBox, self.strKey)
        pntCanvas.restore()
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        pntCanvas.setPen(QPen(theme.color("line"), 1))
        pntCanvas.drawRoundedRect(recBox, 9, 9)
        blnChosen = self.isChecked()
        if blnChosen or framed(self):
            pntCanvas.setPen(QPen(theme.color("ink" if blnChosen else "soft"), 3 if blnChosen else 2))
            pntCanvas.drawRoundedRect(recBox.adjusted(-2.5, -2.5, 2.5, 2.5), 11.5, 11.5)
        pntCanvas.setFont(theme.body_font(13, theme.QFont.Weight.DemiBold if blnChosen else theme.QFont.Weight.Normal))
        pntCanvas.setPen(theme.color("text" if blnChosen else "soft"))
        pntCanvas.drawText(QRectF(0, self.HIGH + 11, self.width(), 20), Qt.AlignmentFlag.AlignCenter, self.text())


class Gallery(Choices):
    """Small pictures of each choice."""

    def __init__(
        self, strName: str, lstOptions: Sequence[tuple[str, str, Paint]], strCurrent: str, fncPicked: Callable[[str], None]
    ) -> None:
        """Starts a row of pictures."""
        super().__init__(strName, [Thumb(*tupOption) for tupOption in lstOptions], strCurrent, fncPicked, 8)


class Swatch(Choice):
    """One color as a round button."""

    def __init__(self, strKey: str, strName: str, strShade: str) -> None:
        """Remembers the color. No color means the user's own."""
        super().__init__(strKey, strName)
        self.strShade = strShade

    def sizeHint(self) -> QSize:
        """Room for one round button."""
        return QSize(34, 34)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the color and a ring around the chosen one."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        posMiddle = QPointF(17, 17)
        pntCanvas.setPen(QPen(theme.color("line"), 1))
        if self.strShade:
            pntCanvas.setBrush(QColor(self.strShade))
        else:
            brsWheel = QConicalGradient(posMiddle, 90)
            for intStep in range(7):
                brsWheel.setColorAt(intStep / 6, QColor.fromHsvF((intStep % 6) / 6, 0.72, 0.95))
            pntCanvas.setBrush(brsWheel)
        pntCanvas.drawEllipse(posMiddle, 11, 11)
        if self.isChecked() or framed(self):
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("text" if self.isChecked() else "soft"), 2))
            pntCanvas.drawEllipse(posMiddle, 15, 15)
        if self.isChecked():
            strMark = colors.words_on(self.strShade or "#8944AB")
            pntCanvas.drawPixmap(10, 10, theme.icon("check", strMark, 14, self.devicePixelRatioF()))


class Swatches(Choices):
    """The accent colors, and a color wheel for any other."""

    def __init__(self, strCurrent: str, fncPicked: Callable[[str], None]) -> None:
        """Shows the ready colors and the user's own."""
        lstItems = [Swatch(strKey, strName, strShade) for strKey, (strName, strShade) in colors.ACCENTS.items()]
        self._cboTheme = Swatch(THEME, "The color of the theme", "")
        self._cboOwn = Swatch(OWN, "Your own color", "")
        super().__init__("Accent color", [self._cboTheme, *lstItems, self._cboOwn], "blue", fncPicked, 4)
        self.choose(strCurrent)

    def offer_theme(self, strShade: str) -> None:
        """Shows the color a theme file brings as the first one. Without a theme file there is none."""
        self._cboTheme.strShade = strShade
        self._cboTheme.setVisible(bool(strShade))
        self._cboTheme.update()

    def choose(self, strKey: str) -> None:
        """Marks a color, which can also be one the user made."""
        blnOwn = strKey.startswith("#")
        if not blnOwn and (strKey not in self._dicItems or (strKey == THEME and not self._cboTheme.strShade)):
            strKey = "blue"
        self._cboOwn.strShade = strKey if blnOwn else ""
        super().choose(OWN if blnOwn else strKey)
        self._cboOwn.update()


def paint_scene(pntCanvas: QPainter, recBox: QRectF, strKey: str) -> None:
    """A landscape in the evening, drawn large and shown small."""
    pixScene = scenery.picture("evening", 420, 200, 4, 1.0, strKey, theme.objCurrent.accent)
    recPart = QRectF(420 - 200 * recBox.width() / recBox.height(), 0, 200 * recBox.width() / recBox.height(), 200)
    pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    pntCanvas.drawPixmap(recBox, pixScene, recPart)


def paint_theme(pntCanvas: QPainter, recBox: QRectF, strKey: str) -> None:
    """The app itself in light, dark, or half and half, with the colors in use."""
    objLight, objDark = (
        theme.objFile.look(blnDark) if theme.objFile is not None else DARK if blnDark else LIGHT for blnDark in (False, True)
    )
    strAccent = theme.objCurrent.accent
    _window(pntCanvas, recBox, objDark if strKey == "dark" else objLight, strAccent)
    if strKey == "system":
        _other_half(pntCanvas, recBox, objDark, strAccent)


def paint_look(objFile: ThemeFile | None) -> Paint:
    """Paints the colors of a theme file, light on the left and dark on the right. None is the standard."""

    def paint(pntCanvas: QPainter, recBox: QRectF, _strKey: str) -> None:
        """Paints one theme."""
        objLight, objDark = (objFile.look(False), objFile.look(True)) if objFile is not None else (LIGHT, DARK)
        _window(pntCanvas, recBox, objLight, objLight.accent)
        if objLight != objDark:
            _other_half(pntCanvas, recBox, objDark, objDark.accent)

    return paint


def _other_half(pntCanvas: QPainter, recBox: QRectF, objLook: Palette, strAccent: str) -> None:
    """Paints the right half of the tiny window in another look."""
    shpHalf = QPainterPath()
    shpHalf.addRect(QRectF(recBox.center().x(), recBox.top(), recBox.width() / 2, recBox.height()))
    pntCanvas.setClipPath(shpHalf, Qt.ClipOperation.IntersectClip)
    _window(pntCanvas, recBox, objLook, strAccent)


def _window(pntCanvas: QPainter, recBox: QRectF, objLook: Palette, strAccent: str) -> None:
    """Paints a tiny window in one of the looks."""
    pntCanvas.fillRect(recBox, QColor(objLook.window))
    pntCanvas.setPen(Qt.PenStyle.NoPen)

    def block(dblX: float, dblY: float, dblWide: float, dblHigh: float, strShade: str) -> None:
        """Paints one rounded block of the tiny window."""
        pntCanvas.setBrush(QColor(strShade))
        pntCanvas.drawRoundedRect(QRectF(recBox.left() + dblX, recBox.top() + dblY, dblWide, dblHigh), 3.5, 3.5)

    block(6, 6, 28, 62, objLook.side)
    block(9, 11, 22, 7, strAccent)
    for intY in (22, 31, 40):
        block(9, intY, 18, 4, objLook.raised)
    block(39, 6, 79, 24, colors.mixed(strAccent, "#101828", 0.3))
    block(39, 34, 37, 34, objLook.panel)
    block(81, 34, 37, 34, objLook.panel)
    block(43, 40, 20, 4, objLook.faint)
    block(85, 40, 20, 4, objLook.faint)
