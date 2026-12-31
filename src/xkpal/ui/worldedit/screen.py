"""The save editor: the players and bases of a world, and everything that can be changed about them.

Changes are collected and shown at once, but the world itself is only touched by Save. That stops the server for a
moment, backs the world up, and makes the changes on the world as it is then.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from PySide6.QtCore import QEvent, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from ...core import text
from ...core.files import write_json
from ...core.language import Name, shown
from ...core.worlds import palfile, recall, sources
from ...core.worlds.beings import Details
from ...core.worlds.edit import Being, Change
from ...core.worlds.editing import Place, Session
from ...core.worlds.game import objGame
from ...core.worlds.goods import item_of
from ...core.worlds.savefile import SaveError
from .. import faces, theme
from ..faces import Face
from ..forms import Choice, Number
from ..look.controls import Glyph
from ..widgets import Ask, Bar, Empty, Index, Line, Page, Search, Switch, Tabs, Tile, button, corner, label
from ..worldsteps import Tool, WorldStep
from . import pickers
from .palsheet import PalSheet
from .panes import GuildPane, ItemPane, PalPane, PlayerPane, bags_of, number_of, stacks
from .pickers import Pick, PickItem
from .tiles import BOLD, Things, written

if TYPE_CHECKING:
    from ...core.tasks import Task
    from ...core.worlds.check import Copy
    from ..window import Window

# With less width than this the list becomes a drop-down.
_WIDE, _SIDE = 760, 236
# What Qt takes for no limit.
_ENDLESS = 16_777_215
_PALS, _ITEMS, _PLAYER = range(3)
# What can come back out of an older copy, and what that means.
_RECALLED = {
    recall.CHARACTER: ("Character", "Level, points, technology, everything done so far, and the place."),
    recall.PALS: ("Pals", "Those that are gone come back. Pals in a base belong to the guild and stay as they are."),
    recall.ITEMS: ("Items", "The bags become what they were. What is in them now is gone."),
}


class Somebody(NamedTuple):
    """A line in the list at the left: a player, or a base."""

    strId: str
    strName: str
    strText: str
    lstPlaces: list[Place]
    blnBase: bool = False


class _Line(QStyledItemDelegate):
    """Paints one line of the list at the left."""

    HEIGHT = 52

    def sizeHint(self, _objHow: QStyleOptionViewItem, _objIndex: Index) -> QSize:
        """Every line is as high as the others."""
        return QSize(120, self.HEIGHT)

    def paint(self, pntCanvas: QPainter, objHow: QStyleOptionViewItem, objIndex: Index) -> None:
        """Paints the face, the name, and the level with the number of Pals."""
        objOne: Somebody = objIndex.model().lstItems[objIndex.row()]
        recLine = QRectF(objHow.rect).adjusted(1, 1, -1, -1)
        pntCanvas.save()
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        blnChosen = bool(objHow.state & QStyle.StateFlag.State_Selected)
        if blnChosen or objHow.state & QStyle.StateFlag.State_MouseOver:
            pntCanvas.setPen(Qt.PenStyle.NoPen)
            pntCanvas.setBrush(theme.color("accent", 44) if blnChosen else theme.color("hover", 110))
            dblCorner = min(corner(round(recLine.height())), 12)
            pntCanvas.drawRoundedRect(recLine, dblCorner, dblCorner)
        recFace = QRectF(recLine.left() + 9, recLine.center().y() - 16, 32, 32)
        if objOne.blnBase:
            theme.draw_tile(pntCanvas, recFace, "house", "brown")
        else:
            faces.paint(pntCanvas, recFace, objOne.strName, objOne.strId)
        dblLeft = recFace.right() + 11
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.setFont(theme.body_font(14, BOLD))
        written(pntCanvas, QRectF(dblLeft, recLine.top() + 7, recLine.right() - 8 - dblLeft, 19), objOne.strName)
        pntCanvas.setPen(theme.color("soft"))
        pntCanvas.setFont(theme.body_font(12))
        written(pntCanvas, QRectF(dblLeft, recLine.top() + 26, recLine.right() - 8 - dblLeft, 17), objOne.strText)
        pntCanvas.restore()


class People(QWidget):
    """Everybody in the world and every base, with a search field when there are many."""

    sigPicked = Signal(str)

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__()
        self._lstAll: list[Somebody] = []
        self.txtFind = Search("Search")
        self.txtFind.textChanged.connect(lambda _strText: self._show())
        self.cboSmall = Choice()
        self.cboSmall.setAccessibleName(shown("Players and bases"))
        self.cboSmall.activated.connect(lambda intAt: self.sigPicked.emit(self.cboSmall.itemData(intAt)))
        self.lstView = QListView()
        self.objModel = Things(self, lambda objOne: f"{objOne.strName}, {objOne.strText}")
        self.lstView.setModel(self.objModel)
        self.lstView.setItemDelegate(_Line(self.lstView))
        self.lstView.setAccessibleName(shown("Players and bases"))
        self.lstView.setFrameShape(QFrame.Shape.NoFrame)
        self.lstView.setMouseTracking(True)
        self.lstView.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lstView.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lstView.setStyleSheet("QListView { background: transparent; border: none; }")
        self.lstView.selectionModel().currentChanged.connect(self._picked)
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        layMain.addWidget(self.txtFind)
        layMain.addWidget(self.cboSmall)
        layMain.addWidget(self.lstView)
        layMain.addStretch(1)
        self._blnSmall = False
        self._strChosen = ""

    def fill(self, lstAll: Sequence[Somebody], strChosen: str) -> None:
        """Shows everybody, with one of them chosen."""
        self._lstAll, self._strChosen = list(lstAll), strChosen
        with QSignalBlocker(self.cboSmall):
            self.cboSmall.clear()
            for objOne in self._lstAll:
                self.cboSmall.addItem(objOne.strName, objOne.strId)
        self._show()

    def _show(self) -> None:
        """Shows those whose name fits what was typed."""
        strTyped = self.txtFind.text().casefold()
        lstFound = [objOne for objOne in self._lstAll if strTyped in objOne.strName.casefold()]
        with QSignalBlocker(self.lstView.selectionModel()):
            self.objModel.replace(lstFound)
            for intRow, objOne in enumerate(lstFound):
                if objOne.strId == self._strChosen:
                    self.lstView.setCurrentIndex(self.objModel.index(intRow))
        self.lstView.setFixedHeight(_Line.HEIGHT * len(lstFound))
        self.cboSmall.setCurrentIndex(max(0, self.cboSmall.findData(self._strChosen)))
        self.make_small(self._blnSmall)

    def _picked(self, objIndex: Index, _objOld: Index) -> None:
        """Somebody was chosen."""
        if objIndex.isValid():
            self._strChosen = self.objModel.lstItems[objIndex.row()].strId
            self.sigPicked.emit(self._strChosen)

    def make_small(self, blnSmall: bool) -> None:
        """A drop-down in a narrow window, the whole list in a wide one."""
        self._blnSmall = blnSmall
        self.cboSmall.setVisible(blnSmall)
        self.lstView.setVisible(not blnSmall)
        self.txtFind.setVisible(not blnSmall and len(self._lstAll) > 8)


class EditBar(Bar):
    """What can be done with the chosen Pals or items, and the changes that wait to be saved."""

    def __init__(self, frmPage: Page, objEditor: SaveEditor) -> None:
        """Puts all buttons in a row. Which ones show depends on what is chosen."""
        super().__init__(frmPage)
        self.lblWords, self.lblMore = label("", "name", blnWrap=False), label("", "soft", blnWrap=False)
        self.layMain.addWidget(self.lblWords)
        self.layMain.addWidget(self.lblMore)
        self.layMain.addSpacing(4)
        self.btnEdit = button("Edit", objEditor.edit_pals)
        self.btnHeal = button("Heal", objEditor.heal)
        self.btnCopy = button("Copy", objEditor.copy_pal)
        self.btnMove = button("Move", objEditor.move_pals)
        self.btnFile = button("Save as a file", objEditor.keep_pals)
        self.btnCount = button("Number", objEditor.count_item)
        self.btnRemove = button("Remove", objEditor.remove, "danger")
        self.lstPals = [self.btnEdit, self.btnHeal, self.btnCopy, self.btnMove, self.btnFile]
        for btnOne in (*self.lstPals, self.btnCount, self.btnRemove):
            self.layMain.addWidget(btnOne)
        self.btnNothing = Glyph("x", "Choose nothing", objEditor.let_go)
        self.layMain.addWidget(self.btnNothing)
        self.layMain.addStretch(1)
        self.btnBack = Glyph("undo-2", "Take the last change back", objEditor.take_back)
        self.btnSave = button("", objEditor.save, "primary")
        self.layMain.addWidget(self.btnBack)
        self.layMain.addWidget(self.btnSave)

    def show_state(self, intPals: int, intItems: int, blnStacks: bool, intChanges: int, strNote: str) -> None:
        """Shows the buttons that make sense now."""
        blnChosen = bool(intPals or intItems)
        strWhat = text.count(intPals, "Pal") if intPals else text.count(intItems, "item")
        self.lblWords.setText(shown(strWhat if blnChosen else text.count(intChanges, "change")))
        self.lblMore.setText("" if blnChosen else shown(strNote))
        self.lblMore.setVisible(not blnChosen and self.width() > 560)
        for btnOne in self.lstPals:
            btnOne.setVisible(bool(intPals))
        self.btnCopy.setVisible(intPals == 1)
        self.btnCount.setVisible(blnStacks)
        self.btnRemove.setVisible(blnChosen)
        self.btnNothing.setVisible(blnChosen)
        blnSave = intChanges > 0 and (not blnChosen or self._frmPage.width() > 720)
        self.btnBack.setVisible(blnSave)
        self.btnSave.setVisible(blnSave)
        self.btnSave.setText(shown(f"Save {text.count(intChanges, 'change')}" if blnChosen else "Save"))
        self.show_when(blnChosen or intChanges > 0)


class SaveEditor(Tool):
    """The tool on the page. It opens the server's own world by itself."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the parts and starts to read the world."""
        super().__init__(frmWindow)
        self.objEditing = self.objEngine.objEditing
        self.objSession: Session | None = None
        self.barMain: EditBar | None = None
        self._dicPeople: dict[str, Somebody] = {}
        self._strChosen = ""
        self._blnReading = False
        self.wgtWait = Empty("paw-print", "Reading the world.")
        self.add(self.wgtWait)
        self.wgtWorlds: WorldStep | None = None
        self.wgtMain = QWidget()
        self.add(self.wgtMain)
        self.wgtMain.hide()
        self._build()
        self._begin()

    def _build(self) -> None:
        """The world's name, the list at the left, and three panes at the right."""
        self.lblWorld = label("", "soft")
        self.btnOther = button("Another world", self.choose_world)
        layTop = QHBoxLayout()
        layTop.addWidget(self.lblWorld, 1)
        layTop.addWidget(self.btnOther)
        self.wgtPeople = People()
        self.wgtPeople.sigPicked.connect(self.open_somebody)
        self.wgtFace, self.wgtHouse = Face(intSize=46), Tile("house", "brown", 46)
        self.lblName, self.lblAbout = label("", "title"), label("", "soft")
        layWords = QVBoxLayout()
        layWords.setSpacing(0)
        layWords.addWidget(self.lblName)
        layWords.addWidget(self.lblAbout)
        self.wgtParts = Tabs(["Pals", "Items", "Player"])
        self.wgtParts.sigChosen.connect(self._show_part)
        layHead = QHBoxLayout()
        layHead.setSpacing(14)
        layHead.addWidget(self.wgtFace)
        layHead.addWidget(self.wgtHouse)
        layHead.addLayout(layWords, 1)
        layHead.addWidget(self.wgtParts, 0, Qt.AlignmentFlag.AlignVCenter)
        self.wgtPals, self.wgtItems = PalPane(self), ItemPane(self)
        self.wgtPlayer, self.wgtGuild = PlayerPane(self), GuildPane(self)
        layRight = QVBoxLayout()
        layRight.setSpacing(18)
        layRight.addLayout(layHead)
        for wgtPane in (self.wgtPals, self.wgtItems, self.wgtPlayer, self.wgtGuild):
            layRight.addWidget(wgtPane)
        layRight.addStretch(1)
        self.layColumns = QHBoxLayout()
        self.layColumns.setSpacing(22)
        self.layColumns.addWidget(self.wgtPeople)
        self.layColumns.addLayout(layRight, 1)
        layMain = QVBoxLayout(self.wgtMain)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(14)
        layMain.addLayout(layTop)
        layMain.addLayout(self.layColumns)

    # Opening

    def _begin(self) -> None:
        """Goes on with a world that is open already, or opens the server's own."""
        if self.objEditing.objSession is not None:
            self.show_session(self.objEditing.objSession)
        else:
            self._read(self.objEditing.join)

    def _read(self, fncOpen: Any) -> None:
        """Reads a world in the background."""
        self._blnReading = True
        self.wgtMain.hide()
        if self.wgtWorlds is not None:
            self.wgtWorlds.hide()
        self.wgtWait.setText("Reading the world.")
        self.wgtWait.show()

        def work() -> Session | str:
            """A world that cannot be opened is no mistake of the app, so its reason goes where the world would be."""
            try:
                return fncOpen()
            except (SaveError, OSError) as excWhy:
                return str(excWhy)

        def ended() -> None:
            """Another one can be opened now."""
            self._blnReading = False

        self.objBridge.run(work, self._read_done, fncEnded=ended)

    def _read_done(self, varResult: Session | str) -> None:
        """Shows the world, or why there is none, with the worlds to choose from."""
        if isinstance(varResult, str):
            self.choose_world()
            self.wgtWait.setText(varResult)
            self.wgtWait.show()
        else:
            self.show_session(varResult)

    def choose_world(self) -> None:
        """Shows every world on this computer."""
        if self.objSession is not None and self.objSession.intChanges:
            strText = f"{text.count(self.objSession.intChanges, 'change')} would be lost."
            if not Ask.sure(self, "Open another world?", strText, "Open another world", blnDanger=True):
                return
        if self.wgtWorlds is None:
            setPlaces = {sources.Place.SERVER, sources.Place.STEAM, sources.Place.FOLDER}
            self.wgtWorlds = WorldStep(self, "Choose the world", "", setPlaces, "No worlds on this computer.")
            self.wgtWorlds.fncUse = self._use_world
            self.add(self.wgtWorlds)
        self.wgtWorlds.show()
        self.wgtWait.hide()
        self.wgtMain.hide()
        self._bar_away()

    def _use_world(self) -> None:
        """Opens the chosen world."""
        if self.wgtWorlds is not None and (objFound := self.wgtWorlds.tblWorlds.current) is not None:
            self._read(lambda: self.objEditing.open(objFound))

    def show_session(self, objSession: Session) -> None:
        """Shows a world that was read."""
        self.objSession = objSession
        self.wgtWait.hide()
        if self.wgtWorlds is not None:
            self.wgtWorlds.hide()
        self.wgtMain.show()
        self.show_now()

    # Showing

    def show_now(self) -> None:
        """Shows the world as it is with all changes."""
        objSession = self.objSession
        if objSession is None:
            return
        objInfo = objSession.objEdit.objInfo
        lstFacts = [Name(objSession.objFound.strShown), f"day {objInfo.intDay}" if objInfo.intDay else ""]
        self.lblWorld.setText(shown(", ".join(filter(None, lstFacts))))
        lstPlaces = objSession.places()
        lstPeople = []
        for objFolk in objSession.players():
            lstOwn = [objPlace for objPlace in lstPlaces if objPlace.strPlayer == objFolk.strId]
            strText = shown(f"Level {objSession.objEdit.body(objFolk.strId).dicShown['level']}, {number_of(lstOwn)}")
            lstPeople.append(Somebody(objFolk.strId, objSession.name_of(objFolk.strId), strText, lstOwn))
        for objPlace in lstPlaces:
            if objPlace.strKind == "base":
                strText = shown(number_of([objPlace]))
                lstPeople.append(Somebody(objPlace.strId, shown(objPlace.strName), strText, [objPlace], blnBase=True))
        self._dicPeople = {objOne.strId: objOne for objOne in lstPeople}
        if self._strChosen not in self._dicPeople:
            self._strChosen = next(iter(self._dicPeople), "")
        self.wgtPeople.fill(lstPeople, self._strChosen)
        if self._strChosen:
            self._show_somebody()
        else:
            self.wgtWait.setText("Nobody has played in this world yet.")
            self.wgtWait.show()
            self.wgtMain.hide()
            self._bar_away()

    def open_somebody(self, strId: str) -> None:
        """Shows another player or base."""
        if strId != self._strChosen:
            self.let_go()
            self._strChosen = strId
            self._show_somebody()

    def _show_somebody(self) -> None:
        """The name at the top, and the open pane."""
        objOne = self._dicPeople[self._strChosen]
        self.lblName.setText(objOne.strName)
        self.lblAbout.setText(objOne.strText)
        self.wgtFace.setVisible(not objOne.blnBase)
        self.wgtHouse.setVisible(objOne.blnBase)
        self.wgtFace.show_player(objOne.strName, objOne.strId)
        self.wgtParts.rename(_PLAYER, "Guild" if objOne.blnBase else "Player")
        self._show_part(self.wgtParts.intChosen)

    def _show_part(self, intPart: int) -> None:
        """Opens the Pals, the items, or the player with the guild. A base has only a guild there."""
        objOne, objSession = self._dicPeople.get(self._strChosen), self.objSession
        if objOne is None or objSession is None:
            return
        self.wgtPals.setVisible(intPart == _PALS)
        self.wgtItems.setVisible(intPart == _ITEMS)
        self.wgtPlayer.setVisible(intPart == _PLAYER and not objOne.blnBase)
        self.wgtGuild.hide()
        if intPart == _PALS:
            self.wgtPals.show_places(objOne.lstPlaces)
        elif intPart == _ITEMS:
            self.wgtItems.show_stores(
                objSession.chests(objOne.strId) if objOne.blnBase else bags_of(objSession, objOne.strId)
            )
        else:
            if not objOne.blnBase:
                self.wgtPlayer.show_player(objOne.strId)
            self.wgtGuild.show_guild(objSession.guild_of(objOne.strId))
        self.follow()

    @property
    def _pals(self) -> list[Being]:
        """The chosen Pals, while they are on the screen."""
        return [] if self.wgtPals.isHidden() else self.wgtPals.chosen()

    @property
    def _items(self) -> list[tuple[str, int, Any]]:
        """The chosen items, while they are on the screen."""
        return [] if self.wgtItems.isHidden() else self.wgtItems.chosen()

    def _page(self) -> Page | None:
        """The page this tool is on."""
        wgtAbove = self.parentWidget()
        while wgtAbove is not None and not isinstance(wgtAbove, Page):
            wgtAbove = wgtAbove.parentWidget()
        return wgtAbove

    def follow(self) -> None:
        """Keeps the bar at the bottom in step with what is chosen and changed."""
        frmPage = self._page()
        if frmPage is None or self.objSession is None or self.wgtMain.isHidden():
            return
        if self.barMain is None:
            self.barMain = EditBar(frmPage, self)
        lstItems = self._items
        blnStacks = len(lstItems) == 1 and stacks(lstItems[0][2].strItem)
        blnStops = self.frmWindow.objLatest.running and self.objSession.objFound.blnActive
        strNote = "The server restarts when you save." if blnStops else ""
        self.barMain.show_state(len(self._pals), len(lstItems), blnStacks, self.objSession.intChanges, strNote)
        self.barMain.setEnabled(self._objTask is None)
        self.barMain.btnSave.setEnabled(not self.busy)
        frmPage.blnUnsaved = not self.barMain.isHidden()

    def _bar_away(self) -> None:
        """Takes the bar away while there is no world."""
        if self.barMain is not None:
            self.barMain.show_when(False)
        if frmPage := self._page():
            frmPage.blnUnsaved = False

    def closed(self) -> None:
        """The tool is closed. The world stays open with its changes until the app closes."""
        self._bar_away()
        if self.barMain is not None:
            self.barMain.deleteLater()
            self.barMain = None

    def let_go(self) -> None:
        """Chooses nothing."""
        self.wgtPals.let_go()
        self.wgtItems.let_go()

    # Changing

    def do(self, dicChange: Change, strSaid: str = "") -> bool:
        """Makes a change and shows it, or says why it is not possible."""
        if self.objSession is None:
            return False
        try:
            self.objSession.change(dicChange)
        except SaveError as excWhy:
            self.frmWindow.say(str(excWhy), "bad")
            self.show_now()
            return False
        self.show_now()
        if strSaid:
            self.frmWindow.say(strSaid, "good")
        return True

    def take_back(self) -> None:
        """Takes the last change back."""
        if self.objSession is not None:
            self.objSession.take_back()
            self.show_now()

    def recall(self, strPlayer: str) -> None:
        """Looks for older copies this player is in, asks which one and what of it, and brings that back."""

        def ask(lstCopies: list[Copy]) -> None:
            """Asks, as soon as all copies were looked at."""
            objSession = self.objSession
            if objSession is None:
                return
            if not lstCopies:
                self.frmWindow.say("This player is in no older copy of the world.", "bad")
                return
            objAsk = Ask(self, f"Bring back {Name(objSession.name_of(strPlayer))}", "", "Bring back")
            cboCopy = Choice()
            for objCopy in lstCopies:
                cboCopy.addItem(shown(text.when(objCopy.dblMadeAt)), objCopy)
            objAsk.layFields.addWidget(Line("The copy from", "", cboCopy))
            dicParts = {strPart: Switch(strTitle, blnOn=True) for strPart, (strTitle, _strHelp) in _RECALLED.items()}
            for strPart, (strTitle, strHelp) in _RECALLED.items():
                objAsk.layFields.addWidget(Line(strTitle, strHelp, dicParts[strPart]))
                dicParts[strPart].toggled.connect(
                    lambda _blnOn: objAsk.btnGo.setEnabled(any(chkOne.isChecked() for chkOne in dicParts.values()))
                )
            if objAsk.exec() == QDialog.DialogCode.Accepted:
                setParts = {strPart for strPart, chkOne in dicParts.items() if chkOne.isChecked()}
                objCopy = cboCopy.currentData()
                self.objBridge.run(lambda: self.objEditing.recall(objCopy, strPlayer, setParts), done)

        def done(strSaid: str) -> None:
            """Shows the player as they are now."""
            self.show_now()
            self.frmWindow.say(strSaid, "good")

        self.objBridge.run(lambda: self.objEditing.copies_of(strPlayer), ask)

    def _ids(self) -> list[str]:
        """The IDs of the chosen Pals."""
        return [objPal.strId for objPal in self._pals]

    def edit_pals(self) -> None:
        """Opens the sheet for the chosen Pals."""
        if (lstPals := self._pals) and (dicSet := PalSheet(self, lstPals).ask()):
            self.do({"do": "pal", "ids": [objPal.strId for objPal in lstPals], "set": dicSet})

    def heal(self) -> None:
        """Makes the chosen Pals healthy, fed and calm."""
        if lstIds := self._ids():
            self.do({"do": "pal", "ids": lstIds, "set": {"heal": True}}, "Healed")

    def add_pal(self, strBox: str) -> None:
        """Asks which Pal, then how it should be."""
        strKind = Pick(self, "Add a Pal", "Next", pickers.pals(), "Search Pals").ask()
        if not strKind:
            return
        objSheet = PalSheet(self, [Being("", False, newborn(strKind))], "Add", blnNew=True)
        objSheet.dicSet |= {"moves": newborn(strKind)["moves"]}
        if dicSet := objSheet.ask():
            self.do({"do": "add", "to": strBox, "set": dicSet})

    def copy_pal(self) -> None:
        """Asks how many copies and where they go."""
        if self.objSession is None or len(lstPals := self._pals) != 1:
            return
        lstPlaces = pickers.places(self.objSession.places())
        if not lstPlaces:
            self.frmWindow.say("There is no room left.", "bad")
            return
        objAsk = Ask(self, "Copy a Pal", "", "Copy")
        numTimes, cboPlace = Number(), Choice()
        numTimes.setRange(1, 100)
        for objPlace in lstPlaces:
            cboPlace.addItem(f"{objPlace.strName}, {objPlace.strSide}", objPlace.strId)
        cboPlace.setCurrentIndex(max(0, cboPlace.findData(lstPals[0].strBox)))
        for strTitle, wgtField in (("Copies", numTimes), ("Where", cboPlace)):
            objAsk.layFields.addWidget(Line(strTitle, "", wgtField))
        objAsk.accepted.connect(
            lambda: self.do({"do": "clone", "id": lstPals[0].strId, "times": numTimes.value(), "to": cboPlace.currentData()})
        )
        objAsk.exec()

    def keep_pals(self) -> None:
        """Writes the chosen Pals into a file. The world stays as it is."""
        if not (lstPals := self._pals):
            return
        strName = lstPals[0].dicShown["species"] if len(lstPals) == 1 else "Pals"
        strFile, _strKind = QFileDialog.getSaveFileName(
            self.window(), shown("Save as a file"), f"{strName}.json", "JSON (*.json)"
        )
        if strFile:
            pthFile = Path(strFile)
            dicFile = palfile.content(objPal.dicShown for objPal in lstPals)
            if self.objBridge.attempt(lambda: write_json(pthFile, dicFile)):
                self.frmWindow.say("Saved", "good")

    def bring_pals(self, strBox: str) -> None:
        """Adds the Pals of a file. They are new ones, so the file can be used as often as somebody likes."""
        strFile, _strKind = QFileDialog.getOpenFileName(self.window(), shown("From a file"), "", "JSON (*.json)")
        if not strFile:
            return
        try:
            lstPals = palfile.read(Path(strFile))
        except (SaveError, OSError) as excWhy:
            self.frmWindow.say(str(excWhy), "bad")
            return
        self.do({"do": "bring", "to": strBox, "pals": lstPals})

    def move_pals(self) -> None:
        """Asks where the chosen Pals go."""
        if self.objSession is None or not (lstPals := self._pals):
            return
        setFrom = {objPal.strBox for objPal in lstPals}
        lstPlaces = [objPlace for objPlace in self.objSession.places() if {objPlace.strId} != setFrom]
        if strTo := Pick(self, "Where to?", "Move", pickers.places(lstPlaces), "Search").ask():
            self.do({"do": "move", "ids": [objPal.strId for objPal in lstPals], "to": strTo})

    def add_item(self, strStore: str) -> None:
        """Asks which item and how many."""
        strItem, intCount = PickItem(self).ask_item()
        if strItem:
            self.do({"do": "item", "in": strStore, "item": strItem, "count": intCount})

    def count_item(self) -> None:
        """Asks for another number of the chosen item."""
        if len(lstItems := self._items) != 1 or not stacks(lstItems[0][2].strItem):
            return
        strStore, intPlace, objStack = lstItems[0]
        objAsk = Ask(self, item_of(objStack.strItem)["name"], "", "Done")
        numCount = Number()
        numCount.setRange(1, 999_999)
        numCount.setGroupSeparatorShown(True)
        numCount.setValue(objStack.intCount)
        objAsk.layFields.addWidget(Line("Number", "", numCount))
        numCount.selectAll()
        if objAsk.exec() == QDialog.DialogCode.Accepted and numCount.value() != objStack.intCount:
            self.do({"do": "item", "in": strStore, "place": intPlace, "count": numCount.value()})

    def remove(self) -> None:
        """Removes the chosen Pals or items. It can be taken back, so nobody is asked."""
        if lstIds := self._ids():
            self.do({"do": "remove", "ids": lstIds})
        elif lstItems := self._items:
            for strStore, intPlace, _objStack in lstItems:
                self.do({"do": "item", "in": strStore, "place": intPlace, "count": 0})

    # Saving

    def save(self) -> None:
        """Starts the job, after a question when players would be thrown out."""
        if self.objSession is None:
            return
        intHere = self.frmWindow.objLatest.here
        if intHere and self.objSession.objFound.blnActive:
            strText = "They are warned, and can come back when it has started again."
            strTitle = f"{text.count(intHere, 'player')} {'is' if intHere == 1 else 'are'} online"
            if not Ask.sure(self, strTitle, strText, "Restart and save"):
                return
        self._press()

    def go(self) -> Task:
        """Writes the changes into the world."""
        return self.objEditing.save()

    def done(self) -> None:
        """Says what came of it, and shows the world as it is now."""
        objOutcome = self.objEngine.objWorlds.objOutcome
        self.frmWindow.say(" ".join(shown(strOne) for strOne in objOutcome.lstText), "good")
        objFound = self.objSession.objFound if self.objSession else None
        self.objSession = None
        self._bar_away()
        self._read(lambda: self.objEditing.open(objFound) if objFound else self.objEditing.open(self.objEditing.own_world()))

    def refresh(self) -> None:
        """Notices the end of a job, and a world that the control panel opened meanwhile."""
        super().refresh()
        objOpen = self.objEditing.objSession
        if self.objSession is not None and self._objTask is None and not self._blnReading:
            if objOpen is None:
                self.objSession = None
                self._begin()
            elif objOpen is not self.objSession:
                self.show_session(objOpen)
            else:
                objOpen.touch()
        self.wgtMain.setEnabled(self._objTask is None)
        self.follow()

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """The list goes above the rest in a narrow window."""
        super().resizeEvent(evtQt)
        blnSmall = self.width() < _WIDE
        self.wgtPeople.make_small(blnSmall)
        # Only a side list has a width of its own. Above the rest, it follows the window.
        self.wgtPeople.setMinimumWidth(0 if blnSmall else _SIDE)
        self.wgtPeople.setMaximumWidth(_ENDLESS if blnSmall else _SIDE)
        enmWay = QHBoxLayout.Direction.TopToBottom if blnSmall else QHBoxLayout.Direction.LeftToRight
        if self.layColumns.direction() is not enmWay:
            self.layColumns.setDirection(enmWay)
        self.follow()

    def changeEvent(self, evtQt: QEvent) -> None:
        """Paints the tiles again in the colors of another look."""
        super().changeEvent(evtQt)
        if evtQt.type() == QEvent.Type.StyleChange:
            self.update()


def newborn(strKind: str) -> Details:
    """A Pal as it is when it has just hatched, with the attacks it is born with."""
    objKind = objGame.kind(strKind)
    return {
        "kind": objKind.strId,
        "species": objKind.strName,
        "elements": objKind.lstElements,
        "name": "",
        "gender": "Female",
        "level": 1,
        "stars": 0,
        "talents": dict.fromkeys(("health", "attack", "defense"), 0),
        "souls": dict.fromkeys(("health", "attack", "defense", "work"), 0),
        "passives": [],
        "moves": objKind.lstMoves[:1],
        "trust_rank": 0,
        "alpha": False,
        "lucky": False,
        "awake": False,
        "work": {},
    }
