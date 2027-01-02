"""Adds a server of another game: which one, where it goes, and what its maker or Steam wants first."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QMenu, QWidget

from ..core.games import catalog, fetch
from ..core.games.finding import Place
from ..core.games.server import RULES, RULES_PAGE
from ..core.language import shown
from . import owngame
from .links import go
from .widgets import Ask, Group, Line, Search, Switch, Table, button

if TYPE_CHECKING:
    from ..core.parts.games import Games
    from .window import Window


def how(objGame: catalog.Game) -> str:
    """How its server gets here."""
    if not objGame.installs:
        return "Manual"
    return "Steam, with your account" if objGame.needs_account else "Automatic"


class AddGame(Ask):
    """Asks for a game and a folder."""

    def __init__(self, frmWindow: Window, objPart: Games) -> None:
        """Lists every game that has a server for this system."""
        super().__init__(frmWindow, "Add server", "", "Add")
        self.setMinimumWidth(740)
        self.frmWindow, self.objPart, self.strFolder = frmWindow, objPart, ""
        self.txtSearch = Search("Search games")
        self.layFields.addWidget(self.txtSearch)
        self.tblGames = Table(
            (
                ("Game", lambda objGame: objGame.strName, lambda objGame: objGame.strName.casefold()),
                ("Download", lambda objGame: shown(how(objGame)), None),
            ),
            "No game matches that.",
            strIcon="gamepad-2",
            intHeight=330,
            strName="Games",
        )
        self.txtSearch.textChanged.connect(self.tblGames.objSorted.setFilterFixedString)
        self.tblGames.fill([objGame for objGame in catalog.all_games() if objGame.program])
        self.layFields.addWidget(self.tblGames)
        self.layFields.addSpacing(6)
        self.pnlMore = Group("")
        self.txtName = QLineEdit()
        self.txtName.setMaxLength(60)
        self.txtName.setFixedWidth(380)
        self.pnlMore.add(Line("Name", "", self.txtName))
        self.wgtAbout = Line("About", " ", None)
        self.pnlMore.add(self.wgtAbout)
        self.wgtNeeds = Line("Players need", " ", None)
        self.pnlMore.add(self.wgtNeeds)
        self.wgtHave = Line("You need", " ", None)
        self.pnlMore.add(self.wgtHave)
        strGet = "Get the newest version there and unpack it. Then choose its folder here."
        self.wgtGet = Line("Download", strGet, button("Open page", lambda: self.objGame and go(self.objGame.page)))
        self.pnlMore.add(self.wgtGet)
        self.wgtFolder = Line("Folder", "", button("Choose", self._folder))
        self.pnlMore.add(self.wgtFolder)
        self.txtAccount = QLineEdit()
        self.txtAccount.setMaxLength(64)
        self.txtAccount.setFixedWidth(270)
        self.wgtAccount = Line("Steam account", "Steam gives this server only to people who own the game.", self.txtAccount)
        self.pnlMore.add(self.wgtAccount)
        self.chkRules = Switch("I agree to the rules of Minecraft", False)
        self.chkRules.toggled.connect(lambda _blnOn: self._show())
        wgtRules = QWidget()
        layRules = QHBoxLayout(wgtRules)
        layRules.setContentsMargins(0, 0, 0, 0)
        layRules.setSpacing(12)
        btnRead = button("Read them", lambda: go(RULES_PAGE))
        btnRead.setAutoDefault(False)
        layRules.addWidget(btnRead)
        layRules.addWidget(self.chkRules, 0, Qt.AlignmentFlag.AlignVCenter)
        self.wgtRules = Line("I agree to the rules of Minecraft", "Its server does not start without that.", wgtRules)
        self.pnlMore.add(self.wgtRules)
        self.layFields.addWidget(self.pnlMore)
        btnFind = button("Find on this computer", self._find)
        btnFind.setAutoDefault(False)
        self.layButtons.insertWidget(0, btnFind)
        # A game that the app does not know, and what its host says about it.
        self.dicOwn: dict[str, str] = {}
        btnOwn = button("Another game", self._other)
        btnOwn.setAutoDefault(False)
        self.layButtons.insertWidget(1, btnOwn)
        self.tblGames.sigPicked.connect(self._picked)
        self._picked()
        self.txtSearch.setFocus()

    @property
    def objGame(self) -> catalog.Game | None:
        """The chosen game."""
        return self.tblGames.current

    def _picked(self) -> None:
        """Another game: another name, and maybe more to say."""
        if self.objGame is not None:
            self.txtName.setText(self.objPart.name_for(self.objGame.strName))
            self.txtName.setCursorPosition(0)
            self.strFolder = ""
        self._show()

    def _show(self) -> None:
        """Shows only what this game needs."""
        objGame = self.objGame
        self.pnlMore.setVisible(objGame is not None)
        if objGame is not None:
            blnBring = not objGame.installs
            tupSays = ((self.wgtAbout, objGame.about), (self.wgtNeeds, objGame.needs), (self.wgtHave, objGame.have))
            for wgtOne, strSays in tupSays:
                wgtOne.lblHelp.setText(shown(strSays))
                wgtOne.setVisible(bool(strSays))
            self.wgtGet.setVisible(blnBring and bool(objGame.page))
            strFolder = self.strFolder or ("Choose the one with its server." if blnBring else "The app makes one.")
            self.wgtFolder.lblHelp.setText(strFolder if self.strFolder else shown(strFolder))
            self.wgtFolder.lblHelp.setVisible(True)
            self.wgtAccount.setVisible(objGame.needs_account and objGame.installs)
            blnRules = objGame.strId in RULES and not (
                self.strFolder and fetch.agreed(Path(self.strFolder) / objGame.text("in"))
            )
            self.wgtRules.setVisible(blnRules)
            self.btnGo.setEnabled((not blnBring or bool(self.strFolder)) and (not blnRules or self.chkRules.isChecked()))
        else:
            self.btnGo.setEnabled(False)
        self.fit()

    def _other(self) -> None:
        """Takes a game that is not on the list."""
        if dicOwn := owngame.ask(self.frmWindow, self.dicOwn):
            self.dicOwn = dicOwn
            self.accept()

    def _find(self) -> None:
        """Looks for servers that are here already, and lets somebody pick one."""
        btnFind = self.layButtons.itemAt(0).widget()
        btnFind.setEnabled(False)
        btnFind.setText(shown("Searching"))

        def done(lstFound: list[Place]) -> None:
            """Offers what was found."""
            if not lstFound:
                self.frmWindow.say("No other server was found.", "")
                return
            mnuFound = QMenu(btnFind)
            for objPlace in lstFound[:40]:
                mnuFound.addAction(
                    f"{objPlace.objGame.strName} · {objPlace.pthFolder}", lambda objPlace=objPlace: self._take(objPlace)
                )
            mnuFound.popup(btnFind.mapToGlobal(btnFind.rect().topLeft()))

        def ended() -> None:
            """The button can be pressed again."""
            btnFind.setEnabled(True)
            btnFind.setText(shown("Find on this computer"))

        self.frmWindow.objBridge.run(self.objPart.find, done, fncEnded=ended)

    def _take(self, objPlace: Place) -> None:
        """Fills in a server that was found."""
        self.txtSearch.setText(objPlace.objGame.strName)
        objRows = self.tblGames.objModel.lstItems
        objAt = self.tblGames.objModel.index(objRows.index(objPlace.objGame), 0)
        self.tblGames.tblView.selectRow(self.tblGames.objSorted.mapFromSource(objAt).row())
        self.strFolder = str(objPlace.pthFolder)
        self._show()

    def _folder(self) -> None:
        """Takes another folder: an empty one, or one with a server in it."""
        if strFolder := QFileDialog.getExistingDirectory(self, shown("Folder"), self.strFolder):
            self.strFolder = strFolder
            self._show()


def ask(frmWindow: Window, objPart: Games) -> bool:
    """Asks for a new server and puts it on the list. It is fetched at its first start, and that begins now."""
    frmAsk = AddGame(frmWindow, objPart)
    if not frmAsk.exec() or (frmAsk.objGame is None and not frmAsk.dicOwn):
        return False
    objGame, strName, strFolder = frmAsk.objGame, frmAsk.txtName.text(), frmAsk.strFolder
    if dicOwn := frmAsk.dicOwn:
        objGame, strName, strFolder = catalog.own(dicOwn), objPart.name_for(dicOwn["name"]), dicOwn.get("folder", "")
    strAccount, blnAgreed = frmAsk.txtAccount.text().strip(), frmAsk.chkRules.isChecked()

    def add() -> None:
        """Adds it. One that is new gets its files right away."""
        objServer = objPart.add(objGame, strName, strFolder, blnAgreed=blnAgreed, strAccount=strAccount, dicOwn=dicOwn)
        if not objServer.there:
            objServer.update()

    return frmWindow.objBridge.attempt(add)
