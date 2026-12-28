"""The world tools that look after a world: check and repair, other owners for characters, and saves as text."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QWidget

from ..core import addons, saves
from ..core.language import Name, shown
from ..core.text import size, when
from ..core.worlds import check
from ..core.worlds.links import Account, LinkedPlayer
from ..core.worlds.people import Someone
from ..core.worlds.sources import Found, Place
from .widgets import Ask, Group, Line, Picked, Section, Switch, Table, button, label, row
from .worldsteps import AccountField, Hint, PeopleTable, Tool, WorldStep

if TYPE_CHECKING:
    from ..core.tasks import Task
    from ..core.worlds.tools import Older
    from .window import Window

HERE = {Place.SERVER, Place.STEAM, Place.FOLDER}
_WORDS = {
    check.Health.GOOD: ("Good", "good"),
    check.Health.NOTE: ("Worth knowing", "soft"),
    check.Health.BAD: ("Damaged", "bad"),
}
# Some findings are no damage, although something has to be done about them.
_OTHER_WORDS = {
    check.Fix.CUT: ("Something was added", "warn"),
    check.Fix.HOLD: ("Does not belong here", "warn"),
    check.Fix.ASIDE: ("In the way", "warn"),
}


def _maker(objOlder: Older) -> str:
    """Who made an older copy."""
    return "The game" if objOlder.objCopy.pthFrom.is_dir() else "This app"


class Repair(Tool):
    """Checks every file of a world, repairs what is broken, and goes back to an older copy when that is better."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the steps."""
        super().__init__(frmWindow)
        self.wgtWorld = WorldStep(
            self, self.title("Choose the world"), "A check only reads.", HERE, "No worlds yet. You can also choose a folder."
        )
        self.wgtWorld.btnOpen.setText(shown("Check it"))
        self.wgtWorld.fncUse = self._check
        self.wgtWorld.tblWorlds.sigPicked.connect(self._forget)
        self.add(self.wgtWorld)
        self.pnlFound = Group(self.title("See what was found"))
        self.add(self.pnlFound)
        self.pnlGo = Section()
        self.pnlGo.add_row(self.btnGo, 1)
        self.pnlGo.add(
            label(
                "What is lost comes from the newest good copy. The world as it is now is kept.",
                "soft",
            )
        )
        self.add(self.pnlGo)
        self.btnGo.setText(shown("Repair this world"))
        self._copies()
        self.objResult: check.Result | None = None
        self._objChecked: Found | None = None
        # The copy to go back to, while the job starts. Without one the world is repaired.
        self._objCopy: check.Copy | None = None
        self._forget()

    def _copies(self) -> None:
        """The older copies of the world, to go back to one of them whole."""
        self.pnlOlder = Section(
            self.title("Go back to an older copy"),
            "For when a repair is not enough.",
        )
        self.tblOlder = Table(
            [
                ("Made", lambda objOne: when(objOne.objCopy.dblMadeAt), lambda objOne: -objOne.objCopy.dblMadeAt),
                ("From", _maker, _maker),
                ("Players", lambda objOne: objOne.intPlayers, lambda objOne: objOne.intPlayers),
                ("Size", lambda objOne: size(objOne.intSize), lambda objOne: objOne.intSize),
            ],
            "There is no older copy of this world yet.",
            strIcon="archive",
            intHeight=260,
            strName="Older copies",
        )
        self.btnReplace = button("Replace with this copy", self._replace)
        self.pnlOlder.layOuter.addSpacing(6)
        self.pnlOlder.add(self.tblOlder)
        self.pnlOlder.layOuter.addSpacing(6)
        self.pnlOlder.add(Picked(self.tblOlder, "Choose a copy.", self.btnReplace))
        self.add(self.pnlOlder)

    def _forget(self) -> None:
        """Another world was chosen, so the last check no longer counts."""
        if self.wgtWorld.tblWorlds.current is not self._objChecked or self._objChecked is None:
            self.objResult = self._objChecked = None
            for pnlOne in (self.pnlFound, self.pnlGo, self.pnlOlder):
                pnlOne.hide()

    def _check(self) -> None:
        """Checks the chosen world."""
        objFound = self.wgtWorld.tblWorlds.current
        if objFound is None:
            return
        btnCheck = self.wgtWorld.btnOpen
        btnCheck.setEnabled(False)
        btnCheck.setText(shown("Checking"))

        def ended() -> None:
            """The button works again."""
            btnCheck.setEnabled(True)
            btnCheck.setText(shown("Check it"))

        def show(objResult: check.Result) -> None:
            """Lists what was found."""
            self.objResult, self._objChecked = objResult, objFound
            self.pnlFound.empty()
            if not objResult.lstFindings:
                self.pnlFound.add(label("Every file opens, and everything in them fits together.", "good"))
            for objOne in objResult.lstFindings:
                strWord, strRole = _OTHER_WORDS.get(objOne.enmFix, _WORDS[objOne.enmHealth])
                self.pnlFound.add(Line(objOne.strFile, objOne.strText, label(strWord, strRole, blnWrap=False)))
            self.pnlFound.show()
            self.pnlGo.setVisible(objResult.blnFixable)
            self.objBridge.run(lambda: self.objEngine.objWorlds.older(objFound), lambda lstOlder: list_copies(lstOlder))
            self.refresh()

        def list_copies(lstOlder: list[Older]) -> None:
            """Offers the older copies, unless another world was chosen meanwhile."""
            if self._objChecked is objFound:
                self.tblOlder.fill(lstOlder)
                self.pnlOlder.show()

        self.objBridge.run(lambda: self.objEngine.objWorlds.check(objFound), show, fncEnded=ended)

    def reset(self) -> None:
        """Starts again."""
        self._objChecked = None
        self._forget()
        self.wgtWorld.look()

    def ready(self) -> bool:
        """There is something to repair."""
        return self.objResult is not None and self.objResult.blnFixable

    def refresh(self) -> None:
        """Notices when the job has ended. Going back to a copy also needs a free moment."""
        super().refresh()
        self.btnReplace.setEnabled(not self.busy)

    def _replace(self) -> None:
        """Goes back to the chosen copy, after asking."""
        objOlder = self.tblOlder.current
        if objOlder is None:
            return
        strText = f"The world is as it was {when(objOlder.objCopy.dblMadeAt, blnInside=True)}, for everybody. What was built and caught after that is not in it."
        if Ask.sure(self.frmWindow, "Replace the world?", strText, "Replace it", blnDanger=True):
            self._objCopy = objOlder.objCopy
            self._press()

    def go(self) -> Task:
        """Repairs the world, or replaces it with the chosen copy."""
        assert self._objChecked is not None
        objCopy, self._objCopy = self._objCopy, None
        return self.objEngine.objWorlds.repair(self._objChecked, objCopy)


class HandOver(Tool):
    """Gives a character with everything it owns to another account."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the steps."""
        super().__init__(frmWindow)
        self.wgtWorld = WorldStep(
            self, self.title("Choose the world"), "", HERE, "No worlds yet. You can also choose a folder."
        )
        self.add(self.wgtWorld)
        self.wgtWho = Section(
            self.title("Choose the character"), "Its level, items, Pals, buildings and place in the guild move with it."
        )
        self.wgtTwice = Hint()
        self.wgtWho.add(self.wgtTwice)
        self.tblPeople = PeopleTable()
        self.wgtWho.layOuter.addSpacing(6)
        self.wgtWho.add(self.tblPeople)
        self.add(self.wgtWho)
        self.pnlTo = Group(self.title("Choose the new owner"))
        self.wgtTo = AccountField(self, "The other account")
        self.pnlTo.add(Line("The other account", "", self.wgtTo, blnStacked=True))
        self.add(self.pnlTo)
        self.pnlGo = Section()
        self.pnlGo.add_row(self.btnGo, 1)
        self.lblGo = label("", "soft")
        self.pnlGo.add(self.lblGo)
        self.add(self.pnlGo)
        self.btnGo.setText(shown("Transfer character"))
        self.wgtWorld.sigOpened.connect(self._opened)
        self.tblPeople.sigPicked.connect(self._picked)
        self.wgtTo.sigChanged.connect(self.refresh)
        self._opened()

    def _opened(self) -> None:
        """Shows the people of the world, and names somebody who is there twice."""
        objOpened = self.wgtWorld.objOpened
        for wgtStep in (self.wgtWho, self.pnlTo, self.pnlGo):
            wgtStep.setVisible(objOpened is not None)
        self.wgtTwice.tell("")
        if objOpened is not None:
            lstPeople = objOpened.objWorld.lstPeople
            self.tblPeople.fill(lstPeople)
            if tupTwice := _twice(lstPeople):
                objOld, objNew = tupTwice
                self.wgtTwice.tell(
                    f"{objOld.strShown} is in this world twice, at level {objOld.intLevel} and level {objNew.intLevel}.",
                    (f"Give back the level {objOld.intLevel} one", lambda: self._suggest(objOld, objNew)),
                )
        self._picked()

    def _suggest(self, objOld: Someone, objNew: Someone) -> None:
        """Fills in the most likely wish."""
        for intRow, objOne in enumerate(self.tblPeople.objModel.lstItems):
            if objOne.strId == objOld.strId:
                self.tblPeople.tblView.selectRow(
                    self.tblPeople.objSorted.mapFromSource(self.tblPeople.objModel.index(intRow, 0)).row()
                )
        self.wgtTo.cboKnown.setCurrentIndex(self.wgtTo.cboKnown.findData(objNew.strId))

    def _picked(self) -> None:
        """Offers everybody else in the world."""
        objOpened, objWho = self.wgtWorld.objOpened, self.tblPeople.current
        if objOpened is not None:
            strKept = self.wgtTo.strId
            self.wgtTo.offer(
                [
                    (f"{objOne.strShown}, level {objOne.intLevel} in this world", objOne.strId)
                    for objOne in objOpened.objWorld.lstPeople
                    if objWho is None or objOne.strId != objWho.strId
                ]
            )
            if strKept and (intAt := self.wgtTo.cboKnown.findData(strKept)) > 0:
                self.wgtTo.cboKnown.setCurrentIndex(intAt)
        self.refresh()

    def refresh(self) -> None:
        """Says exactly what will happen."""
        objOpened, objWho = self.wgtWorld.objOpened, self.tblPeople.current
        if objOpened is not None:
            objOther = objOpened.objWorld.find(self.wgtTo.strId) if self.wgtTo.strId else None
            strText = "The server restarts for this. " if objOpened.objFound.blnActive else "Close Palworld first. "
            if objWho is not None and objOther is not None:
                strText += f"The two accounts trade. {objOther.strShown} gets this character, and the other one goes the other way. "
            self.lblGo.setText(shown(strText + "A backup is made first."))
        super().refresh()

    def reset(self) -> None:
        """Starts again."""
        self.wgtWorld.look()

    def ready(self) -> bool:
        """Two different accounts are needed."""
        objWho = self.tblPeople.current
        return self.wgtWorld.objOpened is not None and objWho is not None and self.wgtTo.strId not in ("", objWho.strId)

    def go(self) -> Task:
        """Hands the character over."""
        objOpened, objWho = self.wgtWorld.objOpened, self.tblPeople.current
        assert objOpened is not None and objWho is not None
        strFrom, strTo = objWho.strId, self.wgtTo.strId
        dicMoves = {strFrom: strTo}
        if objOpened.objWorld.find(strTo) is not None:
            dicMoves[strTo] = strFrom
        return self.objEngine.objWorlds.hand_over(objOpened.objFound, dicMoves)


def _twice(lstPeople: list[Someone]) -> tuple[Someone, Someone] | None:
    """Two characters with one name, the higher one first."""
    dicSeen: dict[str, Someone] = {}
    for objOne in sorted(lstPeople, key=lambda objAny: -objAny.intLevel):
        strName = objOne.strName.strip().lower()
        if strName and strName in dicSeen:
            return dicSeen[strName], objOne
        dicSeen[strName] = objOne
    return None


class OtherEditor(Tool):
    """PalworldSaveTools, a program of its own. The server stays off while it is open."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the only step."""
        super().__init__(frmWindow)
        pnlOpen = Section("", "Change players, Pals, guilds and bases. The server stays off until you close the editor.")
        self.lblWhere = label("", "soft")
        pnlOpen.add(self.lblWhere)
        pnlOpen.add_row(self.btnGo, 1)
        self.add(pnlOpen)
        self.refresh()

    @property
    def there(self) -> bool:
        """Says if the program is installed."""
        return bool(self.objEngine.objAddons.version(addons.SAVE_TOOLS, self.objEngine.objLayout))

    def refresh(self) -> None:
        """Says what the button does now, and which file to choose."""
        super().refresh()
        objLayout, blnThere = self.objEngine.objLayout, self.there
        blnRuns = self.frmWindow.objLatest.running
        strDo = "Stop and edit" if blnRuns else "Open editor"
        self.btnGo.setText(shown(strDo if blnThere else "Install PalworldSaveTools"))
        self.lblWhere.setVisible(blnThere and objLayout is not None)
        if blnThere and objLayout is not None:
            pthLevel = objLayout.worlds / saves.active_world(objLayout) / "Level.sav"
            self.lblWhere.setText(shown(f"When the editor asks for a file, choose {pthLevel}"))

    def ready(self) -> bool:
        """It needs a server."""
        return self.objEngine.objLayout is not None

    def _press(self) -> None:
        """Opens it after a question when somebody could be playing, or the page where it can be installed."""
        if not self.there:
            self.frmWindow.open("mods")
            return
        if self.frmWindow.objLatest.running and not Ask.sure(
            self.frmWindow, "Stop the server to edit its world?", "Players get a 1 minute warning.", "Stop and edit"
        ):
            return
        super()._press()

    def go(self) -> Task:
        """Starts the job."""
        return self.objEngine.edit_world(60 if self.frmWindow.objLatest.running else 0)

    def done(self) -> None:
        """The news says what came of it."""


class Linked(Tool):
    """Players who play with two accounts and want one character."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the list and the form."""
        super().__init__(frmWindow)
        self.objLinks = self.objEngine.objLinks
        self.pnlWho = Group("Linked players")
        self.add(self.pnlWho)
        self.pnlHow = Group("How it works")
        self.chkFollow = Switch("Transfer automatically", self.objLinks.blnFollow)
        self.chkFollow.toggled.connect(self.objLinks.follow)
        self.pnlHow.add(
            Line(
                "Transfer automatically",
                "At every restart, to the account that joined last.",
                self.chkFollow,
            )
        )
        self.add(self.pnlHow)
        self.pnlNew = Group("Link accounts")
        self.wgtNow, self.wgtOther = AccountField(self, "Current owner"), AccountField(self, "The other account")
        self.pnlNew.add(Line("Current owner", "", self.wgtNow, blnStacked=True))
        self.pnlNew.add(Line("The other account", "", self.wgtOther, blnStacked=True))
        self.btnGo.setText(shown("Link"))
        self.btnGo.clicked.disconnect()
        self.btnGo.clicked.connect(self._link)
        self.pnlNew.add_row(self.btnGo, 1)
        self.add(self.pnlNew)
        for wgtItem in (self.wgtNow, self.wgtOther):
            wgtItem.sigChanged.connect(self.refresh)
        self._varSeen: object = None
        self.refresh()

    def ready(self) -> bool:
        """Two different accounts are needed."""
        return bool(self.wgtNow.strId and self.wgtOther.strId) and self.wgtNow.strId != self.wgtOther.strId

    def refresh(self) -> None:
        """Shows who is linked, when that changed."""
        super().refresh()
        tupNow = tuple((objOne.strId, objOne.strHolder, objOne.strNext) for objOne in self.objLinks.lstPlayers)
        if tupNow == self._varSeen:
            return
        self._varSeen = tupNow
        self.pnlWho.empty()
        for objPlayer in self.objLinks.lstPlayers:
            self.pnlWho.add(self._line(objPlayer))
        if not tupNow:
            self.pnlWho.add(label("Nobody yet.", "soft"))

    def _line(self, objPlayer: LinkedPlayer) -> Line:
        """One linked player with the buttons that belong to it."""
        objHolder = objPlayer.account(objPlayer.strHolder) or objPlayer.lstAccounts[0]
        objOther = next(objOne for objOne in objPlayer.lstAccounts if objOne.strId != objHolder.strId)
        strText = f"{objHolder.strName} has the character."
        if objPlayer.strNext:
            strText += f" It goes to {objOther.strName} at the next restart."
        strTurn = "Leave it there" if objPlayer.strNext else f"Give it to {objOther.strName}"
        strTo = objHolder.strId if objPlayer.strNext else objOther.strId
        wgtButtons = QWidget()
        layButtons = row(
            button(strTurn, lambda: self._do(lambda: self.objLinks.plan(objPlayer, strTo))),
            button("Unlink", lambda: self._do(lambda: self.objLinks.remove(objPlayer)), "danger"),
        )
        layButtons.setContentsMargins(0, 0, 0, 0)
        wgtButtons.setLayout(layButtons)
        return Line(Name(objPlayer.strName), strText, wgtButtons)

    def _do(self, fncWork: Callable[[], None]) -> None:
        """Changes something and shows it."""
        self.objBridge.attempt(fncWork)
        self.refresh()

    def _link(self) -> None:
        """Links the two accounts, after asking for a name."""
        strName = Ask.words(
            self.frmWindow, "Name this player", "Only you see it, here in the list.", "Link", strHint="Maverick"
        )
        if not strName:
            return
        objNow, objOther = (Account(wgtItem.strId, _shown(wgtItem)) for wgtItem in (self.wgtNow, self.wgtOther))
        if self.objBridge.attempt(lambda: self.objLinks.add(strName, objNow, objOther)):
            self.wgtNow.txtId.clear()
            self.wgtOther.txtId.clear()
            self.refresh()


def _shown(wgtItem: AccountField) -> str:
    """What to call an account in the list."""
    if wgtItem.cboKnown.currentData():
        return wgtItem.cboKnown.currentText().partition(",")[0]
    return f"Account {wgtItem.strId[:8]}"


class Convert(Tool):
    """Turns a save into text and back."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds two rows: one for each way."""
        super().__init__(frmWindow)
        pnlWays = Group()
        pnlWays.add(
            Line(
                "A save into text",
                "For people who want to read or change one by hand.",
                button("Choose a save", self._to_text),
            )
        )
        pnlWays.add(
            Line("Text back into a save", "Only text that this app made.", button("Choose a text file", self._to_save))
        )
        self.add(pnlWays)
        self.add(
            label(
                "Change only what you understand, and keep the old save.",
                "soft",
            )
        )
        self._pthFrom = self._pthTo = Path()

    def _to_text(self) -> None:
        """A save becomes text."""
        self._ask("Choose a save", "Palworld saves (*.sav)", ".json", "Text (*.json)")

    def _to_save(self) -> None:
        """Text becomes a save."""
        self._ask("Choose a text file", "Text (*.json)", ".sav", "Palworld saves (*.sav)")

    def _ask(self, strTitle: str, strFrom: str, strEnd: str, strTo: str) -> None:
        """Asks for both files and starts."""
        strPath, _ = QFileDialog.getOpenFileName(self.frmWindow, shown(strTitle), "", strFrom)
        if not strPath:
            return
        strSave, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Save as"), str(Path(strPath).with_suffix(strEnd)), strTo
        )
        if strSave:
            self._pthFrom, self._pthTo = Path(strPath), Path(strSave)
            self._press()

    def go(self) -> Task:
        """Converts the file."""
        return self.objEngine.objWorlds.convert(self._pthFrom, self._pthTo)
