"""The parts the world tools are put together from: choosing a world, an account and a place, and showing the result."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QLineEdit, QVBoxLayout, QWidget

from ..core import mending, saves, text
from ..core.language import shown
from ..core.worlds.links import known_accounts
from ..core.worlds.people import Someone
from ..core.worlds.sources import DamagedZip, Found, Place, from_path
from ..core.worlds.steamid import player_id, steam_id
from ..core.worlds.tools import Opened, Outcome, Target, targets
from .forms import Choice
from .links import show_place
from .widgets import Ask, Banner, Card, Group, Option, Picked, Section, Table, button, label

if TYPE_CHECKING:
    from ..core.tasks import Task
    from .window import Window

PLACES = {
    Place.SERVER: "This server",
    Place.STEAM: "Steam",
    Place.XBOX: "Xbox app",
    Place.FOLDER: "Folder",
    Place.ZIP: "Zip",
}


class Tool(QWidget):
    """One world tool: steps that appear one after the other, a button that does the job, and what came of it."""

    def __init__(self, frmWindow: Window) -> None:
        """Starts without steps."""
        super().__init__()
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.wgtSteps = QWidget()
        self.laySteps = QVBoxLayout(self.wgtSteps)
        self.laySteps.setContentsMargins(0, 0, 0, 0)
        self.laySteps.setSpacing(26)
        self._objTask: Task | None = None
        self._intSteps = 0
        self.wgtResult = Done(self._again)
        layColumn = QVBoxLayout(self)
        layColumn.setContentsMargins(0, 0, 0, 0)
        layColumn.addWidget(self.wgtResult)
        layColumn.addWidget(self.wgtSteps)
        self.btnGo = button("", self._press, "primary")

    def title(self, strText: str) -> str:
        """The heading of the next step, with its number."""
        self._intSteps += 1
        return f"{self._intSteps}. {strText}"

    def add(self, wgtPart: QWidget) -> None:
        """Adds a step."""
        self.laySteps.addWidget(wgtPart)

    def closed(self) -> None:
        """The page goes back to the list. A tool with parts outside of itself puts them away here."""

    # The job

    def go(self) -> Task:
        """Starts the job. Every tool has its own."""
        raise NotImplementedError

    def reset(self) -> None:
        """Shows the first step again after a job. What was looked at is old now."""

    def _press(self) -> None:
        """Starts the job, and shows the reason when it cannot start."""

        def start() -> None:
            """Keeps the job, to know when it ends."""
            self._objTask = self.go()

        if self.objBridge.attempt(start):
            self.refresh()

    def _again(self) -> None:
        """Puts the result away and shows the steps again."""
        self.wgtResult.hide()
        self.wgtSteps.show()
        self.reset()

    @property
    def busy(self) -> bool:
        """Says if the app is doing something, so no other job can start."""
        return self.frmWindow.objLatest.objTask is not None or self._objTask is not None

    def refresh(self) -> None:
        """Notices when the job has ended."""
        if self._objTask is not None and self._objTask.objFinished.is_set():
            strProblem, self._objTask = self._objTask.strProblem, None
            if not strProblem:
                self.done()
        self.btnGo.setEnabled(not self.busy and self.ready())

    def ready(self) -> bool:
        """Says if everything is chosen."""
        return True

    def done(self) -> None:
        """Shows what the job did, in the place of the steps."""
        self.wgtSteps.hide()
        self.wgtResult.show_outcome(self.objEngine.objWorlds.objOutcome)


class Done(Card):
    """What a job did, in sentences, with a way to the folder."""

    def __init__(self, fncAgain: Callable[[], None]) -> None:
        """Starts hidden."""
        super().__init__()
        self.lblTitle, self.lblText = label("", "good"), label()
        self.add(self.lblTitle)
        self.add(self.lblText)
        self._pthPlace: Path | None = None
        self.btnFolder = button("Open folder", self._open)
        self.add_row(button("Do another one", fncAgain), self.btnFolder, 1)
        self.hide()

    def _open(self) -> None:
        """Opens the folder in the file manager."""
        if self._pthPlace is not None:
            pthFolder = self._pthPlace if self._pthPlace.is_dir() else self._pthPlace.parent
            show_place(pthFolder)

    def show_outcome(self, objOutcome: Outcome) -> None:
        """Shows the result of a job."""
        self.lblTitle.setText(shown(objOutcome.strTitle))
        self.lblText.setText(shown("\n".join(objOutcome.lstText)))
        self._pthPlace = objOutcome.pthWorld
        self.btnFolder.setVisible(self._pthPlace is not None)
        self.show()


class WorldStep(Section):
    """Choosing a world: every world on this computer, or one from a folder or a zip."""

    sigOpened = Signal()

    def __init__(self, wgtTool: Tool, strTitle: str, strText: str, setPlaces: set[Place], strEmpty: str) -> None:
        """Starts with an empty list, which fills itself."""
        super().__init__(strTitle, strText)
        self._wgtTool, self._setPlaces = wgtTool, setPlaces
        self._lstPicked: list[Found] = []
        self.objOpened: Opened | None = None
        self._blnOpening = False
        self.tblWorlds = Table(
            [
                ("World", lambda objOne: objOne.strShown, lambda objOne: objOne.strShown.lower()),
                ("Where", self._where, self._where),
                ("Size", lambda objOne: text.size(objOne.intSize), lambda objOne: objOne.intSize),
                ("Last saved", lambda objOne: text.when(objOne.dblSavedAt), lambda objOne: objOne.dblSavedAt),
            ],
            strEmpty,
            strIcon="globe",
            intHeight=260,
            strName="Worlds",
        )
        self.layOuter.addSpacing(6)
        self.add(self.tblWorlds)
        # What the button does with the chosen world. A tool can put its own work here.
        self.fncUse: Callable[[], None] = self._open
        self.btnOpen = button("Use this world", lambda: self.fncUse(), "primary")
        lstOther = []
        if Place.FOLDER in setPlaces:
            lstOther = [button("Another folder", self._folder), button("A zip", self._zip)]
        self.layOuter.addSpacing(6)
        self.add(Picked(self.tblWorlds, "Choose a world.", self.btnOpen, lstAlways=lstOther))
        self.lblSummary = label("", "good")
        self.lblSummary.hide()
        self.add(self.lblSummary)
        self.tblWorlds.sigPicked.connect(self._picked)
        self.look()

    @staticmethod
    def _where(objFound: Found) -> str:
        """Where a world is, in a few words."""
        strPlace = PLACES[objFound.enmPlace]
        if objFound.blnActive:
            return f"{strPlace}, in use"
        return f"{strPlace} {objFound.strAccount[:17]}".strip() if objFound.enmPlace is Place.STEAM else strPlace

    def look(self) -> None:
        """Reads the list again."""
        self.objOpened = None
        self.lblSummary.hide()
        self.sigOpened.emit()
        self._wgtTool.objBridge.run(self._wgtTool.objEngine.objWorlds.find, self._fill)

    def _fill(self, lstFound: list[Found]) -> None:
        """Shows the worlds that were found, with the ones that were picked by hand first."""
        self.tblWorlds.fill(self._lstPicked + [objOne for objOne in lstFound if objOne.enmPlace in self._setPlaces])

    def _picked(self) -> None:
        """Another world was chosen, so what was read of the last one no longer counts."""
        if self.objOpened is not None and self.tblWorlds.current is not self.objOpened.objFound:
            self.objOpened = None
            self.lblSummary.hide()
            self.sigOpened.emit()

    def _folder(self) -> None:
        """Lets the user choose a folder."""
        if strPath := QFileDialog.getExistingDirectory(self.window(), shown("Choose the folder with Level.sav in it")):
            self.use(Path(strPath))

    def _zip(self) -> None:
        """Lets the user choose a zip."""
        strPath, _ = QFileDialog.getOpenFileName(self.window(), shown("Choose a zip with a world in it"), "", "Zip (*.zip)")
        if strPath:
            self.use(Path(strPath))

    def use(self, pthPicked: Path) -> None:
        """Adds a folder or a zip to the list and looks into it."""

        def read() -> Found | None:
            """Looks at it. Nothing when it is a damaged zip."""
            try:
                return from_path(pthPicked)
            except DamagedZip:
                return None

        def add(objFound: Found | None) -> None:
            """Puts it at the top."""
            if objFound is None:
                self._offer_rest(pthPicked)
                return
            self._lstPicked.insert(0, objFound)
            self.tblWorlds.fill([objFound, *self.tblWorlds.objModel.lstItems])
            self.tblWorlds.tblView.selectRow(0)
            self.fncUse()

        self._wgtTool.objBridge.run(read, add)

    def _offer_rest(self, pthDamaged: Path) -> None:
        """Offers to save what can still be read of a damaged zip, and goes on with that."""

        def saved(tupMade: tuple[Path, list[str], bool]) -> None:
            """Says what is lost, and puts the new zip into the list."""
            pthNew, lstLost, blnCut = tupMade
            strLost = mending.lost_words(lstLost, blnCut)
            self._wgtTool.objBridge.sigNotice.emit(strLost, "warn" if lstLost or blnCut else "good")
            self.use(pthNew)

        if Ask.sure(
            self.window(),
            "This zip is damaged",
            "What can still be read is saved as a new zip beside it. The damaged one stays as it is.",
            "Save the rest",
        ):
            self._wgtTool.objBridge.run(lambda: mending.rescue(pthDamaged), saved)

    def _open(self) -> None:
        """Looks into the chosen world."""
        objFound = self.tblWorlds.current
        if objFound is None or self._blnOpening:
            return
        self._blnOpening = True
        self.btnOpen.setEnabled(False)
        self.btnOpen.setText(shown("Reading it"))

        def ended() -> None:
            """The button works again."""
            self._blnOpening = False
            self.btnOpen.setEnabled(True)
            self.btnOpen.setText(shown("Use this world"))

        self._wgtTool.objBridge.run(lambda: self._wgtTool.objEngine.objWorlds.open(objFound), self._opened, fncEnded=ended)

    def _opened(self, objOpened: Opened) -> None:
        """Says who is in the world, and lets the next step begin."""
        self.objOpened = objOpened
        objWorld = objOpened.objWorld
        lstFacts = [objOpened.objFound.strShown, f"day {objWorld.intDay}" if objWorld.intDay else ""]
        lstFacts += [text.count(len(objWorld.lstPeople), "player"), text.count(objWorld.intPals, "Pal")]
        self.lblSummary.setText(shown(", ".join(filter(None, lstFacts))))
        self.lblSummary.show()
        self.sigOpened.emit()


class PeopleTable(Table):
    """The players in a world."""

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__(
            [
                ("Player", self._name, lambda objOne: objOne.strShown.lower()),
                ("Level", lambda objOne: objOne.intLevel, lambda objOne: objOne.intLevel),
                ("Pals", lambda objOne: objOne.intPals, lambda objOne: objOne.intPals),
                ("Guild", lambda objOne: objOne.strGuild or "None", lambda objOne: objOne.strGuild.lower()),
                ("ID", lambda objOne: objOne.strId[:8], lambda objOne: objOne.strId),
            ],
            "Nobody has played in this world yet.",
            strIcon="users",
            intHeight=320,
            strName="Players in this world",
        )

    @staticmethod
    def _name(objOne: Someone) -> str:
        """The name, with a word when the player hosts the world or has lost the file."""
        return f"{objOne.strShown} (host)" if objOne.blnHost else objOne.strShown


class AccountField(QWidget):
    """Says whose account it is: a Steam ID, a link to a profile, or somebody who joined this server before."""

    sigChanged = Signal()

    def __init__(self, wgtTool: Tool, strName: str) -> None:
        """Starts empty. The list holds the players who joined while the app watched."""
        super().__init__()
        self.txtId = QLineEdit()
        self.txtId.setPlaceholderText(shown("Steam ID, or a link to the Steam profile"))
        self.txtId.setAccessibleName(shown(strName))
        self.txtId.setMaxLength(200)
        self.cboKnown = Choice()
        self.cboKnown.setAccessibleName(shown(f"{strName}, from the players who joined before"))
        self._wgtTool = wgtTool
        self.lblSaid = label("", "soft")
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(7)
        for wgtPart in (self.txtId, self.cboKnown, self.lblSaid):
            layMain.addWidget(wgtPart)
        self.offer([])
        self.txtId.textChanged.connect(self._typed)
        self.cboKnown.currentIndexChanged.connect(self._chosen)
        self._typed()

    def offer(self, lstFirst: Sequence[tuple[str, str]]) -> None:
        """Fills the list: some accounts of its own first, then everybody who joined before."""
        dicShown = {strId: strShown for strShown, strId in lstFirst}
        for objOne in known_accounts(self._wgtTool.objEngine):
            dicShown.setdefault(objOne.strId, f"{objOne.strName}, joined this server before")
        self.cboKnown.blockSignals(True)
        self.cboKnown.clear()
        self.cboKnown.addItem(shown("Or choose a player you know"), "")
        for strId, strShown in dicShown.items():
            self.cboKnown.addItem(shown(strShown), strId)
        self.cboKnown.blockSignals(False)
        self.cboKnown.setVisible(bool(dicShown))

    def _chosen(self) -> None:
        """A player from the list was chosen, so what was typed no longer counts."""
        if self.cboKnown.currentData():
            self.txtId.blockSignals(True)
            self.txtId.clear()
            self.txtId.blockSignals(False)
        self._tell()

    def _typed(self) -> None:
        """Something was typed, so the list no longer counts."""
        self.cboKnown.blockSignals(True)
        self.cboKnown.setCurrentIndex(0)
        self.cboKnown.blockSignals(False)
        self._tell()

    def _tell(self) -> None:
        """Says what was understood."""
        strTyped = self.txtId.text().strip()
        if self.strId:
            self.lblSaid.setText(shown(f"The player's file is {self.strId[:8]}."))
        elif strTyped:
            self.lblSaid.setText(shown("This is not a Steam ID. It has 17 digits and starts with 7656119."))
        else:
            self.lblSaid.setText(shown("Players from Xbox or PlayStation join the server once, then they are in the list."))
        self.sigChanged.emit()

    def prefill(self, strSteamId: str) -> None:
        """Fills in the account a world belongs to."""
        self.txtId.setText(strSteamId)

    @property
    def strId(self) -> str:
        """The player's ID on every server, or nothing when it is not clear."""
        strTyped = self.txtId.text().strip()
        if strSteam := steam_id(strTyped):
            return player_id(strSteam)
        strPlain = strTyped.replace("-", "").upper()
        if saves.valid_id(strPlain):
            return strPlain
        return "" if strTyped else str(self.cboKnown.currentData() or "")


class TargetStep(Group):
    """Choosing the game a world goes to."""

    sigChosen = Signal()

    def __init__(self, strTitle: str, strText: str) -> None:
        """Starts empty."""
        super().__init__(strTitle, strText)
        self.objTarget: Target | None = None
        self._lstOptions: list[tuple[Option, Target | None]] = []

    def fill(self, setPlaces: set[Place]) -> None:
        """Offers the games on this computer, and any folder."""
        self.empty()
        self._lstOptions, self.objTarget = [], None
        for objTarget in [objOne for objOne in targets() if objOne.enmPlace in setPlaces]:
            strTitle = "Palworld from Steam" if objTarget.enmPlace is Place.STEAM else "Palworld from the Xbox app"
            strFolder = objTarget.pthFolder.name if objTarget.pthFolder else ""
            strWho = f"Account {strFolder[:17]}. The world is in the game's own list the next time it starts."
            self._offer(strTitle, strWho, objTarget)
        self._offer("A folder", "", None)
        if len(self._lstOptions) > 1:
            self._pick(self._lstOptions[0][1])

    def _offer(self, strTitle: str, strText: str, objTarget: Target | None) -> None:
        """One place."""
        wgtOption = Option(strTitle, strText, lambda: self._pick(objTarget))
        self._lstOptions.append((wgtOption, objTarget))
        self.add(wgtOption)

    def _pick(self, objTarget: Target | None) -> None:
        """Uses this place. For a folder, asks which one."""
        if objTarget is None:
            strPath = QFileDialog.getExistingDirectory(self.window(), shown("Choose where the world goes"))
            if strPath:
                self.objTarget = Target(Place.FOLDER, Path(strPath))
        else:
            self.objTarget = objTarget
        for wgtOption, objOne in self._lstOptions:
            blnFolder = self.objTarget is not None and self.objTarget.enmPlace is Place.FOLDER
            blnHere = blnFolder if objOne is None else objOne == self.objTarget
            wgtOption.chkMark.setChecked(blnHere)
            if objOne is None:
                wgtOption.tell(str(self.objTarget.pthFolder) if blnFolder and self.objTarget else "")
        self.sigChosen.emit()


class Hint(Banner):
    """A sentence that helps, with at most one button."""

    def tell(self, strText: str, *tupAction: tuple[str, Callable[[], object]]) -> None:
        """Shows the sentence, or hides it when there is none."""
        if strText:
            self.show_for(strText, *tupAction)
        else:
            self.hide()
