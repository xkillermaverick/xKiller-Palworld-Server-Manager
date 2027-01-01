"""The question what a player gets: items, Pals, experience and points. PalDefender gives it in the server."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..core import giving
from ..core.language import Name, shown
from ..core.worlds.game import MOST_LEVEL, objGame
from .forms import Number
from .widgets import Ask, Line, button, clear, row
from .worldedit import pickers

if TYPE_CHECKING:
    from .window import Window


def amount(intMost: int, intValue: int = 0, intLeast: int = 0) -> Number:
    """A field for so many of something."""
    numMany = Number()
    numMany.setRange(intLeast, intMost)
    numMany.setValue(intValue)
    numMany.setGroupSeparatorShown(True)
    return numMany


class Goods(Ask):
    """A window in which somebody puts items, Pals, experience and points together."""

    def __init__(self, frmWindow: Window, strTitle: str, strAction: str) -> None:
        """Starts with nothing chosen."""
        super().__init__(frmWindow, strTitle, "", strAction)
        self.frmWindow = frmWindow
        self.lstItems: list[tuple[str, Number]] = []
        self.lstPals: list[tuple[str, Number]] = []
        self.layChosen = QVBoxLayout()
        self.layChosen.setSpacing(4)
        self.layFields.addLayout(self.layChosen)
        self.layFields.addLayout(row(button("Add an item", self._add_item), button("Add a Pal", self._add_pal), 1))
        self.layFields.addSpacing(8)
        self.numExp = amount(giving.MOST_EXP)
        self.numPoints, self.numAncient = amount(giving.MOST_POINTS), amount(giving.MOST_POINTS)
        for strWords, numMany in (
            ("Experience", self.numExp),
            ("Technology points", self.numPoints),
            ("Ancient technology points", self.numAncient),
        ):
            self.layFields.addWidget(Line(strWords, "", numMany))

    def add_item(self, strItem: str, intCount: int) -> None:
        """Puts an item on the list."""
        self.lstItems.append((strItem, amount(giving.MOST_COUNT, intCount, 1)))
        self._draw()

    def add_pal(self, strPal: str, intLevel: int = 1) -> None:
        """Puts a Pal on the list."""
        self.lstPals.append((strPal, amount(MOST_LEVEL, intLevel, 1)))
        self._draw()

    def _add_item(self) -> None:
        """Asks which item, and how many."""
        strItem, intCount = pickers.PickItem(self).ask_item()
        if strItem:
            self.add_item(strItem, min(intCount, giving.MOST_COUNT))

    def _add_pal(self) -> None:
        """Asks which Pal."""
        if strPal := pickers.Pick(self, "Add a Pal", "Add", pickers.pals(), "Search Pals").ask():
            self.add_pal(strPal)

    def _draw(self) -> None:
        """Shows what was chosen, with a number for each and a way to take it out again."""
        for _strId, numMany in (*self.lstItems, *self.lstPals):
            numMany.setParent(self)
        clear(self.layChosen)
        for lstWhat, strHelp in ((self.lstItems, ""), (self.lstPals, "Level")):
            for tupOne in lstWhat:
                strId, numMany = tupOne
                strName = objGame.kind(strId).strName if strHelp else objGame.item(strId)["name"]

                def remove(lstWhat: list[tuple[str, Number]] = lstWhat, tupOne: tuple[str, Number] = tupOne) -> None:
                    """Takes it out again."""
                    lstWhat.remove(tupOne)
                    self._draw()

                wgtBoth = QWidget()
                layBoth = row(numMany, button("Remove", remove))
                layBoth.setContentsMargins(0, 0, 0, 0)
                wgtBoth.setLayout(layBoth)
                self.layChosen.addWidget(Line(Name(strName), strHelp, wgtBoth))
                numMany.show()
        self.fit()

    @property
    def gift(self) -> giving.Gift:
        """What was chosen."""
        return giving.Gift(
            {strId: numMany.value() for strId, numMany in self.lstItems},
            [(strId, numMany.value()) for strId, numMany in self.lstPals],
            self.numExp.value(),
            self.numPoints.value(),
            self.numAncient.value(),
        )

    def problem(self, strWords: str) -> None:
        """Says what is wrong, right here."""
        self.lblProblem.setText(shown(strWords))
        self.lblProblem.show()
        self.fit()


class Give(Goods):
    """Everything somebody gets, in one window."""

    def __init__(self, frmWindow: Window, lstWho: Sequence[tuple[str, str]]) -> None:
        """``lstWho`` holds the ID and the name of each player."""
        strName = lstWho[0][1]
        super().__init__(frmWindow, f"Give {strName} something" if len(lstWho) == 1 else "Give everybody something", "Give")
        self.lstWho = list(lstWho)

    def accept(self) -> None:
        """Gives it. What cannot be given is said right here."""
        objGift, objEngine = self.gift, self.frmWindow.objEngine
        try:
            objGift.check()
        except ValueError as excError:
            self.problem(str(excError))
            return
        self.setEnabled(False)

        def done(strSaid: object) -> None:
            """It worked."""
            self.frmWindow.say(str(strSaid), "good")
            Ask.accept(self)

        self.frmWindow.objBridge.run(
            lambda: giving.give(objEngine, self.lstWho, objGift), done, fncEnded=lambda: self.setEnabled(True)
        )

    def reject(self) -> None:
        """Nobody leaves while it is being given, so that what was chosen is still there when it is refused."""
        if self.isEnabled():
            super().reject()


def ask(frmWindow: Window, lstWho: Sequence[tuple[str, str]]) -> None:
    """Opens it, or leads to the page where PalDefender is set up."""
    if giving.ready(frmWindow.objEngine):
        Give(frmWindow, lstWho).exec()
    elif Ask.sure(frmWindow, "Not ready yet", giving.NEEDED, "Open PalDefender"):
        frmWindow.open("paldefender")
