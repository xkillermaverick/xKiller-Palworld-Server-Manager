"""The tab for shapes: how round things are, letters, icons and the room between them."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter

from ...core import skin
from .. import theme
from ..widgets import Line
from .controls import LookForm
from .desk import Desk
from .pictures import Gallery

_CORNERS = ("shape.cards", "shape.buttons", "shape.boxes", "shape.rows")


def paint_style(pntCanvas: QPainter, recBox: QRectF, strKey: str) -> None:
    """A tiny window with the corners and the chosen page of one system, in the colors in use."""
    objSkin = skin.dressed(skin.here(), {"shape.style": strKey})
    pntCanvas.fillRect(recBox, theme.color("window"))
    pntCanvas.setPen(Qt.PenStyle.NoPen)

    def block(dblX: float, dblY: float, dblWide: float, dblHigh: float, strShade: str, dblRound: float) -> None:
        """Paints one block with its corners, about half as large as in the window."""
        dblCorner = min(dblRound / 2, dblHigh / 2)
        pntCanvas.setBrush(theme.color(strShade))
        pntCanvas.drawRoundedRect(QRectF(recBox.left() + dblX, recBox.top() + dblY, dblWide, dblHigh), dblCorner, dblCorner)

    strGround = {"fill": "accent", "gray": "hover"}.get(objSkin.strChosen, "chosen")
    block(7, 10, 32, 12, strGround, objSkin.intRows)
    if objSkin.strChosen == "bar":
        block(7, 12, 2.5, 8, "accent", 4)
    for dblDown in (28, 38, 48):
        block(11, dblDown, 22, 4, "faint", 4)
    block(46, 8, 70, 58, "panel", objSkin.intCards)
    block(54, 17, 34, 5, "text", 4)
    block(54, 27, 50, 4, "faint", 4)
    block(54, 46, 30, 12, "accent", objSkin.intButtons)
    block(88, 46, 22, 12, "raised", objSkin.intButtons)


class Style(LookForm):
    """The style of a system as a start."""

    def __init__(self, objDesk: Desk) -> None:
        """Builds the rows."""
        super().__init__(objDesk)
        lstStyles = [(strKey, strName, paint_style) for strKey, strName in skin.BY_KEY["shape.style"].tupChoices]
        wgtStyles = Gallery("Style", lstStyles, skin.AUTO, self._style)
        self.add(Line("Style", "", wgtStyles, blnStacked=True))
        self.follows(lambda: wgtStyles.choose(objDesk.value("shape.style")))

    def _style(self, strStyle: str) -> None:
        """Takes over the shapes of a system. The corners changed by hand give way, or nothing would happen."""
        dicLook = {
            strKey: varOne
            for strKey, varOne in self.objDesk.options.dicLook.items()
            if strKey not in (*_CORNERS, "shape.chosen")
        }
        self.objDesk.change("shape.style", dicLook={**dicLook, "shape.style": strStyle})


class Corners(LookForm):
    """How round each kind of thing is."""

    def __init__(self, objDesk: Desk) -> None:
        """Builds the sliders."""
        super().__init__(objDesk, "Corners")
        for strKey in _CORNERS:
            self.slide(strKey)


class Details(LookForm):
    """Letters, icons, room, and the size of everything."""

    def __init__(self, objDesk: Desk) -> None:
        """Builds the rows."""
        super().__init__(objDesk)
        self.pick("shape.font")
        self.pick("shape.chosen")
        self.segments("shape.icons")
        self.segments("shape.space")
        self.choice(
            "Touch controls",
            "Larger buttons and rows.",
            objDesk.options,
            "strTouch",
            [("auto", "Automatic"), ("on", "Always"), ("off", "Never")],
            lambda _strValue: objDesk.wear(),
        )
        self.number("Size", "After you reopen the app.", objDesk.options, "intScale", "%")
