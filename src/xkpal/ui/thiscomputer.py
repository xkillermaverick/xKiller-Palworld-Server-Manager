"""The tab with the settings that suit this computer, each with its reason and a button of its own."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core import sizing, text
from ..core.language import shown
from ..core.sizing import Advice, Fit, gigabytes
from .forms import Form
from .widgets import EDGE, Ask, Empty, Group, Line, Pane, Panel, Tile, button, label

if TYPE_CHECKING:
    from .window import Window

_LOOKS = {
    "plenty": ("circle-check", "green", "This computer has room for {}"),
    "enough": ("circle-check", "yellow", "This computer has just enough for {}"),
    "short": ("circle-alert", "orange", "This computer is too small for {}"),
}


class Answer(QWidget):
    """How well this computer fits, in one line, with the button that uses everything below it."""

    def __init__(self, fncUse: Callable[[], object], fncUndo: Callable[[], object]) -> None:
        """Starts without an answer."""
        super().__init__()
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(*EDGE)
        layAcross.setSpacing(14)
        self.wgtTile = Tile("gauge", "gray", 36)
        layAcross.addWidget(self.wgtTile)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblTitle, self.lblHelp = label("Looking at this computer", "name"), label("", "soft")
        layWords.addWidget(self.lblTitle)
        layWords.addWidget(self.lblHelp)
        layAcross.addLayout(layWords, 1)
        self.btnUndo = button("Undo", fncUndo)
        self.btnUse = button("Use all", fncUse, "primary")
        layAcross.addWidget(self.btnUndo)
        layAcross.addWidget(self.btnUse)
        self.btnUndo.hide()
        self.btnUse.hide()

    def show_for(self, objFit: Fit, intPeople: int) -> None:
        """Shows how much memory there is and how much is needed."""
        strIcon, strShade, strWords = _LOOKS[objFit.state]
        self.wgtTile.show_as(strIcon, strShade)
        self.lblTitle.setText(shown(strWords.format(text.count(intPeople, "person", "people"))))
        strMore = (
            f" At most {text.count(objFit.intPeople, 'person', 'people')} would fit."
            if objFit.state == "short"
            else f" About {text.count(objFit.intPeople, 'person', 'people')} would fit."
            if objFit.intPeople > intPeople
            else ""
        )
        self.lblHelp.setText(
            shown(
                f"The server needs about {gigabytes(objFit.dblNeed)} of memory and up to {gigabytes(objFit.dblBusy)} at busy "
                f"moments. There are about {gigabytes(objFit.dblRoom)} for it.{strMore}"
            )
        )
        # A single recommendation has its own button already.
        self.btnUse.setVisible(sum(not objItem.strCare for objItem in objFit.lstAdvice) > 1)


class ThisComputer(Pane):
    """What the server has to carry, and what to change for that."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tab."""
        super().__init__()
        self.layColumn.setSpacing(26)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._objFit: Fit | None = None
        self._objBefore: Advice | None = None
        self._tupSeen: tuple[object, ...] = ()
        if self.objEngine.distant:
            self.layColumn.addWidget(
                Empty("cpu", "This server runs on another computer. Open the app there to see what suits it.")
            )
            return

        objSize = self.objEngine.settings.objSize
        pnlWish = Form(self.objBridge, "What it has to carry")
        numPeople = pnlWish.number("People at once", "The most who play together on a busy evening.", objSize, "intPeople")
        chkPlays = pnlWish.switch(
            "I play on this computer too", "Keeps 8 GB of memory for your own game.", objSize, "blnPlaysHere"
        )
        numServers = pnlWish.number(
            "Servers on this computer", "They share its memory.", objSize, "intServers", strZero="Counted by the app"
        )
        numPeople.valueChanged.connect(lambda _varNew: self.look())
        numServers.valueChanged.connect(lambda _varNew: self.look())
        chkPlays.toggled.connect(lambda _blnOn: self.look())
        self.layColumn.addWidget(pnlWish)

        self.pnlBest = Group("Recommended for this computer")
        self.wgtAnswer = Answer(self._use_all, self._undo)
        self.pnlBest.add(self.wgtAnswer)
        self.pnlLines = Panel(blnPlain=True)
        self.pnlBest.add(self.pnlLines, blnJoined=True)
        self.lblFrom = label("", "soft")
        self.pnlBest.layOuter.addSpacing(6)
        self.pnlBest.layOuter.addWidget(self.lblFrom)
        self.layColumn.addWidget(self.pnlBest)

    def look(self) -> None:
        """Works it out again beside the window."""
        if not self.objEngine.distant:
            self.objBridge.run(lambda: sizing.size_up(self.objEngine), self._show)

    def show_news(self) -> None:
        """A new state of the server arrived. Only a change that matters is worth another look."""
        objNow = self.frmWindow.objLatest
        tupSeen = (
            objNow.running,
            objNow.intSettingsWaiting,
            objNow.objMetrics.intBases if objNow.objMetrics else 0,
            sum(objRow.intReadings for objRow in self.objEngine.objNeeds.rows()) // 20,
        )
        if tupSeen != self._tupSeen:
            self._tupSeen = tupSeen
            self.look()

    def _show(self, objFit: Fit) -> None:
        """Shows the answer and one line for each recommendation."""
        self._objFit = objFit
        self.wgtAnswer.show_for(objFit, self.objEngine.settings.objSize.intPeople)
        self.wgtAnswer.btnUndo.setVisible(self._objBefore is not None)
        self.pnlLines.empty()
        for objItem in objFit.lstAdvice:
            self.pnlLines.add(self._line(objItem))
        for strTitle, strWords in objFit.lstNotes:
            self.pnlLines.add(Line(strTitle, strWords))
        if not (objFit.lstAdvice or objFit.lstNotes):
            self.pnlLines.add(Line("Your settings suit this computer", "There is nothing to change."))
        self.lblFrom.setText(
            shown(
                "The memory is worked out from what your own server used while people played."
                if objFit.blnMeasured
                else "These are rules of thumb from other people's servers. After ten minutes of play, your own server's numbers "
                "take their place."
            )
        )

    def _line(self, objItem: Advice) -> Line:
        """One recommendation with its reason and its button."""
        strDo = "Turn on" if objItem.strBest == "On" else f"Change to {objItem.strBest}"
        btnUse = button(strDo, lambda: self._use([objItem]))
        btnUse.setAccessibleName(shown(f"{strDo}: {objItem.strTitle}"))
        strWords = f"Now {objItem.strNow[:1].lower() + objItem.strNow[1:]}. {objItem.strWhy}"
        return Line(objItem.strTitle, f"{strWords} {objItem.strCare}".strip(), btnUse)

    def _use_all(self) -> None:
        """Uses everything that cannot lose anything."""
        if self._objFit is not None:
            self._use([objItem for objItem in self._objFit.lstAdvice if not objItem.strCare])

    def _use(self, lstAdvice: Sequence[Advice]) -> None:
        """Changes the settings, after a question if something can be lost."""
        strCare = " ".join(objItem.strCare for objItem in lstAdvice if objItem.strCare)
        if strCare and not Ask.sure(self.frmWindow, "Are the extra Pals in the Palbox?", strCare, "Change it"):
            return

        def done(tupAnswer: tuple[bool, Advice]) -> None:
            """Keeps the way back and says when it takes effect."""
            blnNow, self._objBefore = tupAnswer
            self._changed(blnNow, "Changed.")

        self.objBridge.run(lambda: sizing.use(self.objEngine, lstAdvice), done)

    def _undo(self) -> None:
        """Puts back what was there before the last change."""
        objBefore = self._objBefore
        if objBefore is None:
            return

        def done(tupAnswer: tuple[bool, Advice]) -> None:
            """Forgets the way back, because it was used."""
            self._objBefore = None
            self._changed(tupAnswer[0], "Everything is back to how it was.")

        self.objBridge.run(lambda: sizing.use(self.objEngine, [objBefore]), done)

    def _changed(self, blnNow: bool, strWords: str) -> None:
        """Says it, and lets the other pages read the new values."""
        self.frmWindow.say(strWords if blnNow else f"{strWords} Part of it waits for the next restart.", "good")
        self.frmWindow.forget_pages("tuneup")
        self.look()
