"""The tab with the rules for players, and what happens to somebody who breaks one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..core.events import Event, Kind
from ..core.parts.rules import ASKED_BY
from .forms import FeatureForm, Lines
from .noticed import Noticed
from .widgets import Pane

if TYPE_CHECKING:
    from .window import Window

FEATURE = "player_rules"
THEN = (("tell", "Only tell me"), ("warn", "Warn the player"), ("kick", "Kick"), ("ban", "Ban for a while"))
# A warning does not change a level or an address.
HARD = tuple(tupOption for tupOption in THEN if tupOption[0] != "warn")


class PlayerRules(Pane):
    """Every rule with its own answer. Nothing is on until the user turns it on."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tab."""
        super().__init__()
        self.layColumn.setSpacing(26)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.pnlForm = FeatureForm(self.objBridge, FEATURE)
        self._words()
        self._conduct()
        self._answers()
        self.layColumn.addWidget(self.pnlForm)
        self.pnlNoticed = Noticed(frmWindow, FEATURE, self._belongs, "No rule was broken.")
        self.layColumn.addWidget(self.pnlNoticed)

    @staticmethod
    def _belongs(objEvent: Event) -> bool:
        """Says if an event is about one of these rules."""
        return objEvent.strKind == Kind.PLAYER_RULE or objEvent.strBy == ASKED_BY

    def _list(self, strName: str, strHint: str, strAdd: str) -> Lines:
        """An editable list for one of the rules."""
        objRules = self.objEngine.settings.objRules

        def keep(lstItems: list[str]) -> None:
            """Keeps the list."""
            setattr(objRules, strName, lstItems)
            self.objBridge.save_soon()

        return Lines(getattr(objRules, strName), strHint, keep, strAdd)

    def _words(self) -> None:
        """The rules about names and messages."""
        objRules, pnlInside = self.objEngine.settings.objRules, self.pnlForm.pnlInside
        pnlInside.choice(
            "Names you do not want",
            "Also found in the middle of a name, with other signs in between or with 3 in place of e.",
            objRules,
            "strNamesThen",
            HARD,
        )
        pnlInside.add_row(self._list("lstNames", "Part of a name", "Add a name"), 1)
        pnlInside.choice(
            "Words you do not want in the chat",
            "Whole words only. A star at the end stands for any ending.",
            objRules,
            "strWordsThen",
            THEN,
        )
        pnlInside.add_row(self._list("lstWords", "Word", "Add a word"), 1)
        pnlInside.choice(
            "Too many messages",
            "Also the same message three times in a row.",
            objRules,
            "strMessagesThen",
            THEN,
        )
        pnlInside.number("Allowed messages", "", objRules, "intMessages", "messages", strZero="Any number")
        pnlInside.number("Within", "", objRules, "intSeconds", "seconds")

    def _conduct(self) -> None:
        """The rules about what players do."""
        objRules, pnlInside = self.objEngine.settings.objRules, self.pnlForm.pnlInside
        pnlInside.switch(
            "Levels and speeds the game does not have",
            "A sign of cheating, or of a mod that changes these. Look before you ban anybody for it.",
            objRules,
            "blnValues",
        )
        pnlInside.choice("When somebody has them", "", objRules, "strValuesThen", HARD)
        pnlInside.number("Highest level", "Raise it when Palworld or a mod does.", objRules, "intTopLevel")
        pnlInside.number(
            "Highest speed", "For several seconds in a row, so fast travel is no problem.", objRules, "intTopSpeed", "m/s"
        )
        pnlInside.number(
            "Players from one internet connection",
            "Families and flats share one. The last who joined answers for it.",
            objRules,
            "intPerAddress",
            "players",
            strZero="Any number",
        )
        pnlInside.choice("When there are more", "", objRules, "strAddressThen", HARD)
        pnlInside.number(
            "Kick who does not move for",
            "They can come back at once.",
            objRules,
            "intAwayMinutes",
            "minutes",
            strZero="Never",
        )
        pnlInside.switch("Only when the server is nearly full", "", objRules, "blnAwayFull")

    def _answers(self) -> None:
        """What is the same for every rule."""
        objRules, pnlInside = self.objEngine.settings.objRules, self.pnlForm.pnlInside
        pnlInside.number(
            "Warnings before a kick",
            "Within an hour. Without PalDefender everybody can read a warning.",
            objRules,
            "intWarnings",
            "warnings",
            strZero="Only warn",
        )
        pnlInside.number("A ban lasts", "", objRules, "dblBanHours", "hours")
        pnlInside.switch(
            "Leave my team alone", "Players with a permission list under Bots and commands.", objRules, "blnSpareTeam"
        )

    def show_news(self) -> None:
        """Shows what was noticed since the last time."""
        self.pnlNoticed.show_news()
