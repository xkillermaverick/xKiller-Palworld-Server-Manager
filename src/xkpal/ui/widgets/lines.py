"""One row of a card: words on the left, something to use on the right."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import (
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QBoxLayout,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ...core.language import shown
from .. import theme
from ..focus import framed
from .basics import EDGE, Icon, Tile, label


class Line(QWidget):
    """A setting: its name and explanation on the left, its control on the right, or below when it gets too narrow."""

    # With less room than this beside the control, a name would be cut into single letters.
    _ROOM = 130

    def __init__(
        self,
        strTitle: str,
        strText: str = "",
        wgtControl: QWidget | None = None,
        *,
        blnStacked: bool = False,
        wgtLead: QWidget | None = None,
    ) -> None:
        """Puts a name, an explanation and a control on one line. ``wgtLead`` is a picture in front of them."""
        super().__init__()
        self.wgtControl, self._blnStacked = wgtControl, blnStacked
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblName = label(strTitle, "name")
        layWords.addWidget(self.lblName)
        self.lblHelp = label(strText, "soft")
        self.lblHelp.setVisible(bool(strText))
        layWords.addWidget(self.lblHelp)
        layFront = QHBoxLayout()
        layFront.setSpacing(12)
        if wgtLead is not None:
            layFront.addWidget(wgtLead, 0, Qt.AlignmentFlag.AlignVCenter)
        layFront.addLayout(layWords, 1)
        if blnStacked:
            layOuter: QHBoxLayout | QVBoxLayout = QVBoxLayout(self)
            layOuter.setSpacing(7)
            layOuter.addLayout(layFront)
            if wgtControl is not None:
                layOuter.addWidget(wgtControl)
        else:
            layOuter = QHBoxLayout(self)
            layOuter.setSpacing(24)
            layOuter.addLayout(layFront, 1)
            if wgtControl is not None:
                layOuter.addWidget(wgtControl, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layOuter.setContentsMargins(*EDGE)
        if wgtControl is not None:
            self.lblName.setBuddy(wgtControl)
            if not wgtControl.accessibleName():
                wgtControl.setAccessibleName(shown(strTitle))
            if strText:
                wgtControl.setAccessibleDescription(shown(strText))

    def resizeEvent(self, _evtQt: QResizeEvent) -> None:
        """Puts the control under the words, or back beside them."""
        if self._blnStacked or self.wgtControl is None:
            return
        intControl = max(self.wgtControl.minimumWidth(), self.wgtControl.sizeHint().width())
        intControl = min(intControl, self.wgtControl.maximumWidth())
        blnBelow = self.width() - EDGE[0] - EDGE[2] - 24 - intControl < self._ROOM
        enmWay = QBoxLayout.Direction.TopToBottom if blnBelow else QBoxLayout.Direction.LeftToRight
        if self.layout().direction() is not enmWay:
            self.layout().setDirection(enmWay)
            self.layout().setSpacing(7 if blnBelow else 24)


class Door(QAbstractButton):
    """A line that opens something: its picture, its name and explanation, and an arrow."""

    def __init__(self, strIcon: str, strShade: str, strTitle: str, strText: str, fncOpen: Callable[[], object]) -> None:
        """Puts the parts on one line. The whole line can be pressed."""
        super().__init__()
        self.setAccessibleName(shown(strTitle))
        self.setAccessibleDescription(shown(strText))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblName, self.lblHelp = label(strTitle, "name"), label(strText, "soft")
        layWords.addWidget(self.lblName)
        layWords.addWidget(self.lblHelp)
        layOuter = QHBoxLayout(self)
        layOuter.setSpacing(14)
        layOuter.setContentsMargins(EDGE[0] - 2, EDGE[1] + 2, EDGE[2], EDGE[3] + 2)
        layOuter.addWidget(Tile(strIcon, strShade, 34), 0, Qt.AlignmentFlag.AlignVCenter)
        layOuter.addLayout(layWords, 1)
        layOuter.addWidget(Icon("chevron-right", "faint", 18), 0, Qt.AlignmentFlag.AlignVCenter)
        for wgtPart in self.findChildren(QWidget):
            wgtPart.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        objRule = self.sizePolicy()
        objRule.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
        # A button is never made lower than its hint, which is made for a very narrow one. Its page would be too long.
        objRule.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        objRule.setHeightForWidth(True)
        self.setSizePolicy(objRule)
        self.clicked.connect(lambda: fncOpen())

    def tell(self, strText: str) -> None:
        """Changes the explanation, for example to say how something is now."""
        self.lblHelp.setText(shown(strText))
        self.setAccessibleDescription(shown(strText))

    def sizeHint(self) -> QSize:
        """As large as what is in it."""
        return self.layout().sizeHint()

    def hasHeightForWidth(self) -> bool:
        """The explanation wraps, so the height depends on the width."""
        return True

    def heightForWidth(self, intWidth: int) -> int:
        """The height at a width."""
        return self.layout().heightForWidth(intWidth)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Shows where the mouse or the keyboard is."""
        if not (self.underMouse() or framed(self) or self.isDown()):
            return
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setBrush(theme.color("raised"))
        pntCanvas.setPen(QPen(theme.color("accent"), 2) if framed(self) else Qt.PenStyle.NoPen)
        pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(5, 2, -5, -2), 9, 9)
