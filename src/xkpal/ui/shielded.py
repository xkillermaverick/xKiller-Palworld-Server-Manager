"""What is protected, at a glance: a ring that fills up, and a switch for every part."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core.language import shown
from ..core.watching.areas import AREAS, Area, State
from . import theme
from .folds import BADGE
from .widgets import Card, Line, Mark, Panel, Switch, button, label, set_role

if TYPE_CHECKING:
    from .window import Window


class Ring(QWidget):
    """A shield inside a ring. The ring is as full as the server is protected."""

    SIZE = 76

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__()
        self.setFixedSize(self.SIZE, self.SIZE)
        self._dblShare = 0.0

    def fill(self, dblShare: float) -> None:
        """Shows how much of it is full, from 0 to 1."""
        if dblShare != self._dblShare:
            self._dblShare = dblShare
            self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the groove, the full part and the shield."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recRing = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        pntCanvas.setPen(QPen(theme.color("raised"), 7))
        pntCanvas.drawEllipse(recRing)
        strShade = "good" if self._dblShare >= 1 else "accent"
        if self._dblShare > 0:
            pntCanvas.setPen(QPen(theme.color(strShade), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            # Qt counts in sixteenths of a degree, from three o'clock and against the clock.
            pntCanvas.drawArc(recRing, 90 * 16, -round(self._dblShare * 360 * 16))
        intIcon, intEdge = 32, (self.SIZE - 32) // 2
        strIcon = "shield-check" if self._dblShare >= 1 else "shield"
        shpIcon = theme.icon(strIcon, strShade if self._dblShare else "soft", intIcon, self.devicePixelRatioF())
        pntCanvas.drawPixmap(intEdge, intEdge, shpIcon)


class Part(Line):
    """One part that can be protected: what it is, and its switch or why there is none."""

    def __init__(self, objArea: Area, fncTurned: Callable[[Area, bool], None]) -> None:
        """Puts the picture, the words and the switch on one line."""
        self.objArea = objArea
        self.chkOn = Switch(objArea.strTitle)
        self.lblWhy = label("Not needed here", "soft", blnWrap=False)
        wgtSide = QWidget()
        wgtSide.setFocusProxy(self.chkOn)
        laySide = QHBoxLayout(wgtSide)
        laySide.setContentsMargins(0, 0, 0, 0)
        laySide.addWidget(self.lblWhy)
        laySide.addWidget(self.chkOn)
        self.wgtMark = Mark(objArea.tupBadge[0], intSize=BADGE)
        super().__init__(objArea.strTitle, objArea.strWords, wgtSide, wgtLead=self.wgtMark)
        self.chkOn.toggled.connect(lambda blnOn: fncTurned(objArea, blnOn))

    def show_state(self, enmState: State, strMissing: str) -> None:
        """Shows how this part is doing now."""
        self.chkOn.blockSignals(True)
        self.chkOn.setChecked(enmState is State.ON)
        self.chkOn.dblPlace = float(enmState is State.ON)
        self.chkOn.blockSignals(False)
        self.wgtMark.light(enmState is State.ON)
        self.chkOn.setVisible(enmState is not State.NOT_HERE)
        self.lblWhy.setVisible(enmState is State.NOT_HERE)
        self.lblHelp.setText(shown(strMissing or self.objArea.strWords))


class Overview(QWidget):
    """The ring with one sentence and one button, and under it every part with its switch."""

    def __init__(self, frmWindow: Window, fncChanged: Callable[[], None]) -> None:
        """Builds the card at the top and the list. ``fncChanged`` is told after a part was turned on or off."""
        super().__init__()
        self.objEngine, self._fncChanged = frmWindow.objEngine, fncChanged
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(12)
        self.wgtRing = Ring()
        self.lblState = label("", "reading")
        self.btnAll = button("Turn everything on", self._all_on, "primary")
        layWords = QVBoxLayout()
        layWords.setSpacing(3)
        layWords.addStretch(1)
        layWords.addWidget(self.lblState)
        layWords.addWidget(label("The app tells you when something is odd. It never stops the server.", "soft"))
        layWords.addStretch(1)
        layTop = QHBoxLayout()
        layTop.setSpacing(18)
        layTop.addWidget(self.wgtRing)
        layTop.addLayout(layWords, 1)
        layTop.addWidget(self.btnAll, 0, Qt.AlignmentFlag.AlignVCenter)
        pnlTop = Card()
        pnlTop.layOuter.addLayout(layTop)
        layMain.addWidget(pnlTop)
        pnlParts = Panel()
        self.lstParts = [Part(objArea, self._turned) for objArea in AREAS]
        for wgtPart in self.lstParts:
            pnlParts.add(wgtPart)
        layMain.addWidget(pnlParts)
        self._varShown: object = None

    def refresh(self) -> None:
        """Shows how every part is doing."""
        lstNow = [(objArea.state(self.objEngine), objArea.fncMissing(self.objEngine)) for objArea in AREAS]
        if lstNow == self._varShown:
            return
        self._varShown = lstNow
        for wgtPart, tupState in zip(self.lstParts, lstNow, strict=True):
            wgtPart.show_state(*tupState)
        lstPossible = [enmState for enmState, _strMissing in lstNow if enmState is not State.NOT_HERE]
        intOn, intAll = lstPossible.count(State.ON), len(lstPossible)
        blnAll = intOn == intAll
        self.wgtRing.fill(intOn / intAll if intAll else 1.0)
        self.lblState.setText(shown("Everything is protected" if blnAll else f"{intOn} of {intAll} parts are protected"))
        set_role(self.lblState, "reading")
        self.btnAll.setVisible(not blnAll)

    def _turned(self, objArea: Area, blnOn: bool) -> None:
        """A switch was used."""
        (objArea.turn_on_alone if blnOn else objArea.turn_off)(self.objEngine)
        self._after()

    def _all_on(self) -> None:
        """Turns on everything that is possible here."""
        for objArea in AREAS:
            if objArea.state(self.objEngine) is State.OFF:
                objArea.turn_on(self.objEngine)
        self._after()

    def _after(self) -> None:
        """Shows the new state and has it saved."""
        self.refresh()
        self._fncChanged()
