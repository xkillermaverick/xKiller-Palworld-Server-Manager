"""The world tools that move a world: to this server, from it into a game, and between Steam and the Xbox app."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLineEdit

from ..core import catalog
from ..core.language import shown
from ..core.worlds.people import HOST_ID
from ..core.worlds.sources import Place
from ..core.worlds.tools import Target
from .forms import Number
from .widgets import Group, Line, Section, Switch, label
from .worldsteps import AccountField, Hint, PeopleTable, TargetStep, Tool, WorldStep

if TYPE_CHECKING:
    from ..core.tasks import Task
    from .window import Window

ELSEWHERE = {Place.STEAM, Place.XBOX, Place.FOLDER, Place.ZIP}
GUILDS = "bAutoResetGuildNoOnlinePlayers"


class BringIn(Tool):
    """Brings a co-op world to this server."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the steps."""
        super().__init__(frmWindow)
        self.wgtWorld = WorldStep(
            self,
            self.title("Choose the world"),
            "It is copied, so your game keeps its own.",
            ELSEWHERE,
            "No worlds on this computer. Choose a folder or a zip from another one.",
        )
        self.add(self.wgtWorld)
        self.pnlHost = Group(
            self.title("Say who hosted it"),
            "A co-op world does not save its host by account. The server needs to know the account, or the host would "
            "start as a new player.",
        )
        self.wgtAccount = AccountField(self, "Account of the host")
        self.wgtHost = Line("Account of the host", "", self.wgtAccount, blnStacked=True)
        self.pnlHost.add(self.wgtHost)
        self.add(self.pnlHost)

        self.pnlRules = Group(self.title("Set up the server"), "Everything else is in World settings.")
        self.chkRules = Switch("Use the world's own rules", True)
        self.wgtRules = Line(
            "Use the world's own rules", "Difficulty, rates and the rest, as they were in the game.", self.chkRules
        )
        self.pnlRules.add(self.wgtRules)
        self.chkGuilds = Switch("Keep guilds whose players are away", True)
        self.wgtGuilds = Line(
            "Keep guilds whose players are away",
            "This world removes them after some days. Friends who have not joined the server yet would lose their base.",
            self.chkGuilds,
        )
        self.pnlRules.add(self.wgtGuilds)
        self.txtName, self.txtPassword, self.numPlayers = QLineEdit(), QLineEdit(), Number()
        for txtItem in (self.txtName, self.txtPassword):
            txtItem.setFixedWidth(270)
            txtItem.setMaxLength(100)
        self.txtPassword.setPlaceholderText(shown("None, anybody can join"))
        self.numPlayers.setRange(1, 128)
        self.numPlayers.setFixedWidth(172)
        self.pnlRules.add(Line("Name of the server", "", self.txtName))
        self.pnlRules.add(Line("Password to join", "", self.txtPassword))
        self.pnlRules.add(Line("Most players at once", "", self.numPlayers))
        self.add(self.pnlRules)

        self.pnlGo = Section()
        self.pnlGo.add_row(self.btnGo, 1)
        self.pnlGo.add(
            label(
                "The server restarts for this. Its world from before is backed up and stays in the list of worlds. What "
                "each player has uncovered of the map is saved on their own computer, so the map starts dark.",
                "soft",
            )
        )
        self.add(self.pnlGo)
        self.btnGo.setText(shown("Move the world to this server"))
        self.chkRules.toggled.connect(lambda _blnOn: self._opened())
        self.wgtAccount.sigChanged.connect(self.refresh)
        self.wgtWorld.sigOpened.connect(self._fill)
        self._fill()

    def _fill(self) -> None:
        """Shows the next steps with what is known about the world."""
        objOpened = self.wgtWorld.objOpened
        if objOpened is not None:
            objHost = objOpened.objWorld.objHost
            if objHost is not None:
                self.wgtHost.lblName.setText(shown(f"Account of {objHost.strShown}"))
                self.wgtHost.lblHelp.setText(shown(f"Level {objHost.intLevel}, with {objHost.intPals} Pals."))
                self.wgtHost.lblHelp.show()
            self.wgtAccount.offer([])
            if objOpened.objFound.enmPlace is Place.STEAM:
                self.wgtAccount.prefill(objOpened.objFound.strAccount)
            dicNow = self.objEngine.objWorld.raw() if self.objEngine.objWorld else {}
            for strKey, wgtField in (("ServerName", self.txtName), ("ServerPassword", self.txtPassword)):
                wgtField.setText(shown(str(catalog.to_python(catalog.BY_KEY[strKey], dicNow.get(strKey, '""')))))
            objMost = catalog.BY_KEY["ServerPlayerMaxNum"]
            self.numPlayers.setValue(int(str(catalog.to_python(objMost, dicNow.get(objMost.strKey, "32")))))
        self._opened()

    def _opened(self) -> None:
        """Shows only the steps that make sense for this world."""
        objOpened = self.wgtWorld.objOpened
        self.pnlHost.setVisible(objOpened is not None and objOpened.objWorld.objHost is not None)
        self.pnlRules.setVisible(objOpened is not None)
        self.pnlGo.setVisible(objOpened is not None)
        dicRules = objOpened.objOptions.dicWorld if objOpened and objOpened.objOptions else {}
        self.wgtRules.setVisible(bool(dicRules))
        self.wgtGuilds.setVisible(self.chkRules.isChecked() and dicRules.get(GUILDS) == "True")
        self.refresh()

    def reset(self) -> None:
        """Starts again."""
        self.wgtWorld.look()

    def ready(self) -> bool:
        """A co-op world needs the host's account."""
        objOpened = self.wgtWorld.objOpened
        return objOpened is not None and (objOpened.objWorld.objHost is None or bool(self.wgtAccount.strId))

    def go(self) -> Task:
        """Moves the world."""
        objOpened = self.wgtWorld.objOpened
        assert objOpened is not None
        dicMore = {
            strKey: catalog.to_raw(catalog.BY_KEY[strKey], varValue)
            for strKey, varValue in (
                ("ServerName", self.txtName.text().strip()),
                ("ServerPassword", self.txtPassword.text().strip()),
                ("ServerPlayerMaxNum", self.numPlayers.value()),
            )
        }
        if self.wgtGuilds.isVisibleTo(self) and self.chkGuilds.isChecked():
            dicMore[GUILDS] = "False"
        return self.objEngine.objWorlds.move(
            objOpened.objFound,
            Target(Place.SERVER),
            self.wgtAccount.strId if objOpened.objWorld.objHost else "",
            blnRules=self.chkRules.isChecked(),
            dicMore=dicMore,
        )


class TakeOut(Tool):
    """Makes a co-op world from a server's world."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the steps."""
        super().__init__(frmWindow)
        self.wgtWorld = WorldStep(
            self,
            self.title("Choose the world"),
            "The server keeps its own. A running server saves first and keeps running.",
            {Place.SERVER, Place.FOLDER, Place.ZIP},
            "The server has no world yet. You can also choose a folder or a zip.",
        )
        self.add(self.wgtWorld)
        self.wgtWho = Section(
            self.title("Choose who hosts it"),
            "This player opens the world in the game, with the character from the server. Everybody else joins as before.",
        )
        self.tblPeople = PeopleTable()
        self.wgtWho.layOuter.addSpacing(6)
        self.wgtWho.add(self.tblPeople)
        self.add(self.wgtWho)
        self.wgtTarget = TargetStep(self.title("Choose the game"), "")
        self.add(self.wgtTarget)
        self.pnlMore = Group(self.title("Name it"))
        self.txtName = QLineEdit()
        self.txtName.setFixedWidth(270)
        self.txtName.setMaxLength(60)
        self.pnlMore.add(Line("Name in the game's list", "", self.txtName))
        self.chkRules = Switch("Keep the server's rules", True)
        self.pnlMore.add(
            Line(
                "Keep the server's rules",
                "Off, the game asks for the difficulty the way it does for a new world.",
                self.chkRules,
            )
        )
        self.add(self.pnlMore)
        self.pnlGo = Section()
        self.pnlGo.add_row(self.btnGo, 1)
        self.pnlGo.add(label("Close Palworld first. It reads its list of worlds only when it starts.", "soft"))
        self.add(self.pnlGo)
        self.btnGo.setText(shown("Make the co-op world"))
        self.wgtWorld.sigOpened.connect(self._opened)
        self.tblPeople.sigPicked.connect(self.refresh)
        self.wgtTarget.sigChosen.connect(self.refresh)
        self._opened()

    def _opened(self) -> None:
        """Shows the next steps with the people of the world."""
        objOpened = self.wgtWorld.objOpened
        for wgtStep in (self.wgtWho, self.wgtTarget, self.pnlMore, self.pnlGo):
            wgtStep.setVisible(objOpened is not None)
        if objOpened is not None:
            self.tblPeople.fill(objOpened.objWorld.lstPeople)
            if len(objOpened.objWorld.lstPeople) == 1:
                self.tblPeople.tblView.selectRow(0)
            self.wgtTarget.fill({Place.STEAM, Place.XBOX})
            self.txtName.setText(objOpened.objWorld.strName)
        self.refresh()

    def reset(self) -> None:
        """Starts again."""
        self.wgtWorld.look()

    def ready(self) -> bool:
        """The game needs a host and a place."""
        return self.wgtWorld.objOpened is not None and bool(self.tblPeople.current and self.wgtTarget.objTarget)

    def go(self) -> Task:
        """Makes the world."""
        objOpened, objTarget, objWho = self.wgtWorld.objOpened, self.wgtTarget.objTarget, self.tblPeople.current
        assert objOpened is not None and objTarget is not None and objWho is not None
        return self.objEngine.objWorlds.move(
            objOpened.objFound,
            objTarget,
            objWho.strId,
            strName=self.txtName.text().strip(),
            blnRules=self.chkRules.isChecked(),
        )


class Across(Tool):
    """Moves a world between the game from Steam and the one from the Xbox app."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the steps."""
        super().__init__(frmWindow)
        self.wgtWorld = WorldStep(
            self,
            self.title("Choose the world"),
            "It is copied, so it stays where it is as well.",
            ELSEWHERE,
            "No worlds on this computer. Choose a folder or a zip from another one.",
        )
        self.add(self.wgtWorld)
        self.wgtTarget = TargetStep(self.title("Choose the game it goes to"), "")
        self.add(self.wgtTarget)
        self.lblEmpty = Hint()
        self.add(self.lblEmpty)
        self.pnlGo = Section()
        self.pnlGo.add_row(self.btnGo, 1)
        self.pnlGo.add(
            label(
                "Close Palworld first. The host keeps the character. A friend who also changes from one to the other gets a "
                "new account ID and with it a new character. Give a character to another player helps there.",
                "soft",
            )
        )
        self.add(self.pnlGo)
        self.btnGo.setText(shown("Copy the world there"))
        self.wgtWorld.sigOpened.connect(self._opened)
        self.wgtTarget.sigChosen.connect(self.refresh)
        self._opened()

    def _opened(self) -> None:
        """Shows the next steps."""
        objOpened = self.wgtWorld.objOpened
        for wgtStep in (self.wgtTarget, self.pnlGo):
            wgtStep.setVisible(objOpened is not None)
        self.lblEmpty.tell("")
        if objOpened is not None:
            enmFrom = objOpened.objFound.enmPlace
            self.wgtTarget.fill({Place.STEAM, Place.XBOX} - {enmFrom})
            if objOpened.objWorld.objHost is None:
                self.lblEmpty.tell(
                    "This world is from a server, so nobody hosts it. Use Take the server's world into a game, where you "
                    "choose who hosts."
                )
        self.refresh()

    def reset(self) -> None:
        """Starts again."""
        self.wgtWorld.look()

    def ready(self) -> bool:
        """A world without a host does not open in the game."""
        objOpened = self.wgtWorld.objOpened
        return objOpened is not None and objOpened.objWorld.objHost is not None and self.wgtTarget.objTarget is not None

    def go(self) -> Task:
        """Copies the world."""
        objOpened, objTarget = self.wgtWorld.objOpened, self.wgtTarget.objTarget
        assert objOpened is not None and objTarget is not None
        return self.objEngine.objWorlds.move(objOpened.objFound, objTarget, HOST_ID)
