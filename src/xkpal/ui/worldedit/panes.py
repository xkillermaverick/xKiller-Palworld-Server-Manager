"""What the save editor shows about somebody: their Pals, their items, and the player."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ...core import text
from ...core.language import shown
from ...core.worlds import beings, game
from ...core.worlds.edit import Being
from ...core.worlds.editing import Place, Session
from ...core.worlds.goods import Stack, Store, item_of
from .. import theme
from ..forms import Choice, Number
from ..widgets import Group, Line, Search, button, label
from .tiles import ItemPaint, PalPaint, Tiles, say_item, say_pal

if TYPE_CHECKING:
    from .screen import SaveEditor

_BAGS = {"bag": "Bag", "weapons": "Weapons", "armor": "Armor and accessories", "food": "Food bag", "key items": "Key items"}
_KINDS = {"team": "Team", "palbox": "Palbox", "base": "Pals at this base"}
_STATS = {"health": "Health", "stamina": "Stamina", "attack": "Attack", "weight": "Weight", "work": "Work speed"}
_ORDERS = ("As in the game", "Level", "Name", "Talents", "Unusual first")


class _Shelf(QWidget):
    """A name, how full it is, buttons for all of it, and tiles under that."""

    def __init__(self, strTitle: str, wgtTiles: Tiles, *lstButtons: QWidget) -> None:
        """Puts the parts under each other."""
        super().__init__()
        self.wgtTiles = wgtTiles
        self.lblTitle, self.lblFull = label(strTitle, "section", blnWrap=False), label("", "soft", blnWrap=False)
        self.lblNone = label("", "soft")
        layTop = QHBoxLayout()
        layTop.setSpacing(10)
        layTop.addWidget(self.lblTitle)
        layTop.addWidget(self.lblFull)
        layTop.addStretch(1)
        for btnOne in lstButtons:
            layTop.addWidget(btnOne)
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        layMain.addLayout(layTop)
        layMain.addWidget(self.lblNone)
        layMain.addWidget(wgtTiles)

    def tell(self, strFull: str, strNone: str) -> None:
        """Says how full it is, and why there are no tiles."""
        self.lblFull.setText(shown(strFull))
        self.lblNone.setText(shown(strNone))
        self.lblNone.setVisible(bool(strNone))
        self.wgtTiles.setVisible(not strNone)


class _Pane(QWidget):
    """Shelves with tiles, of which only one has something chosen, unless Ctrl or Shift is held."""

    def __init__(self, objEditor: SaveEditor) -> None:
        """Starts empty."""
        super().__init__()
        self.objEditor = objEditor
        self.dicShelves: dict[str, _Shelf] = {}
        self._blnQuiet = False
        self.layMain = QVBoxLayout(self)
        self.layMain.setContentsMargins(0, 0, 0, 0)
        self.layMain.setSpacing(18)
        self.layShelves = QVBoxLayout()
        self.layShelves.setSpacing(22)
        self.layMain.addLayout(self.layShelves)

    def _rebuild(self, lstIds: list[str], fncMake: Callable[[str], _Shelf]) -> None:
        """Makes the shelves again when there are others than before."""
        if list(self.dicShelves) == lstIds:
            return
        for wgtOld in self.dicShelves.values():
            wgtOld.hide()
            self.layShelves.removeWidget(wgtOld)
            wgtOld.deleteLater()
        self.dicShelves = {}
        for strId in lstIds:
            wgtShelf = fncMake(strId)
            wgtShelf.wgtTiles.sigPicked.connect(lambda wgtShelf=wgtShelf: self._picked(wgtShelf))
            self.dicShelves[strId] = wgtShelf
            self.layShelves.addWidget(wgtShelf)

    def _picked(self, wgtFrom: _Shelf) -> None:
        """Lets go of what is chosen on the other shelves, and tells the bar at the bottom."""
        if self._blnQuiet:
            return
        objKeys = QApplication.keyboardModifiers()
        blnMore = bool(objKeys & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        if wgtFrom.wgtTiles.chosen() and not blnMore and not theme.blnTouch:
            self._blnQuiet = True
            for wgtShelf in self.dicShelves.values():
                if wgtShelf is not wgtFrom:
                    wgtShelf.wgtTiles.clearSelection()
            self._blnQuiet = False
        self.objEditor.follow()

    def let_go(self) -> None:
        """Chooses nothing."""
        self._blnQuiet = True
        for wgtShelf in self.dicShelves.values():
            wgtShelf.wgtTiles.clearSelection()
        self._blnQuiet = False
        self.objEditor.follow()


class PalPane(_Pane):
    """All Pals of a player or a base."""

    def __init__(self, objEditor: SaveEditor) -> None:
        """Adds a search field and the order."""
        super().__init__(objEditor)
        self._lstPlaces: list[Place] = []
        self.txtFind = Search("Search by name, element or skill")
        self.txtFind.textChanged.connect(lambda _strText: self.refresh())
        self.cboOrder = Choice()
        self.cboOrder.setAccessibleName(shown("Order"))
        self.cboOrder.addItems([shown(strOne) for strOne in _ORDERS])
        self.cboOrder.currentIndexChanged.connect(lambda _intAt: self.refresh())
        layTop = QHBoxLayout()
        layTop.setSpacing(10)
        layTop.addWidget(self.txtFind, 1)
        layTop.addWidget(self.cboOrder)
        self.layMain.insertLayout(0, layTop)

    def show_places(self, lstPlaces: list[Place]) -> None:
        """Shows the Pals in these boxes."""
        self._lstPlaces = lstPlaces
        self._rebuild([objPlace.strId for objPlace in lstPlaces], self._shelf)
        self.refresh()

    def _shelf(self, strBox: str) -> _Shelf:
        """The shelf of one box."""
        objPlace = next(objOne for objOne in self._lstPlaces if objOne.strId == strBox)
        wgtTiles = Tiles(PalPaint, _KINDS[objPlace.strKind], say_pal)
        wgtTiles.sigOpened.connect(self.objEditor.edit_pals)
        wgtTiles.sigRemove.connect(self.objEditor.remove)
        btnAll = button("Choose all", wgtTiles.selectAll, "link")
        btnAdd = button("Add a Pal", lambda: self.objEditor.add_pal(strBox))
        wgtShelf = _Shelf(_KINDS[objPlace.strKind], wgtTiles, btnAll, btnAdd)
        wgtShelf.btnAll, wgtShelf.btnAdd = btnAll, btnAdd  # type: ignore[attr-defined]
        return wgtShelf

    def refresh(self) -> None:
        """Shows what fits the search, in the chosen order."""
        objSession = self.objEditor.objSession
        if objSession is None:
            return
        self._blnQuiet = True
        lstWords = self.txtFind.text().casefold().split()
        for objPlace in self._lstPlaces:
            lstPals = objSession.objEdit.pals_in(objPlace.strId)
            lstFound = [objPal for objPal in lstPals if not lstWords or _fits(objPal, lstWords)]
            if intOrder := self.cboOrder.currentIndex():
                lstFound.sort(key=_order(intOrder))
            wgtShelf = self.dicShelves[objPlace.strId]
            wgtShelf.wgtTiles.fill(lstFound, lambda objPal: objPal.strId)
            strNone = "" if lstFound else "No Pal fits." if lstPals else "No Pals here."
            wgtShelf.tell(f"{len(lstPals)} of {objPlace.intSize}", strNone)
            wgtShelf.btnAll.setVisible(len(lstFound) > 1)  # type: ignore[attr-defined]
            wgtShelf.btnAdd.setEnabled(len(lstPals) < objPlace.intSize)  # type: ignore[attr-defined]
        self._blnQuiet = False
        self.objEditor.follow()

    def chosen(self) -> list[Being]:
        """The Pals that are chosen."""
        return [objPal for wgtShelf in self.dicShelves.values() for objPal in wgtShelf.wgtTiles.chosen()]


def _fits(objPal: Being, lstWords: list[str]) -> bool:
    """Says if every word is somewhere in what the Pal is called and can do."""
    dicPal = objPal.dicShown
    lstSkills = [game.objGame.passive(strOne) for strOne in dicPal["passives"]]
    lstSkills += [game.objGame.move(strOne) for strOne in dicPal["moves"]]
    strAll = " ".join([say_pal(objPal), *lstSkills]).casefold()
    return all(strWord in strAll for strWord in lstWords)


def _order(intOrder: int) -> Callable[[Being], Any]:
    """What the Pals are sorted by."""
    if intOrder == 1:
        return lambda objPal: -objPal.dicShown["level"]
    if intOrder == 2:
        return lambda objPal: (objPal.dicShown["name"] or objPal.dicShown["species"]).casefold()
    if intOrder == 3:
        return lambda objPal: -sum(objPal.dicShown["talents"].values())
    return lambda objPal: not beings.odd(objPal.dicShown)


class ItemPane(_Pane):
    """What a player carries."""

    def show_player(self, strPlayer: str) -> None:
        """Shows the bags of a player."""
        self._strPlayer = strPlayer
        objSession = self.objEditor.objSession
        if objSession is None:
            return
        self._dicBags = {objStore.strId: (strName, objStore) for strName, objStore in objSession.bags(strPlayer)}
        lstOrder = sorted(self._dicBags, key=lambda strId: list(_BAGS).index(self._dicBags[strId][0]))
        self._rebuild(lstOrder, self._shelf)
        self._blnQuiet = True
        for strId, (_strName, objStore) in self._dicBags.items():
            self._fill(objSession, self.dicShelves[strId], objStore)
        self._blnQuiet = False
        self.objEditor.follow()

    def _shelf(self, strStore: str) -> _Shelf:
        """The shelf of one bag."""
        strName = _BAGS[self._dicBags[strStore][0]]
        wgtTiles = Tiles(ItemPaint, strName, say_item)
        wgtTiles.sigOpened.connect(self.objEditor.count_item)
        wgtTiles.sigRemove.connect(self.objEditor.remove)
        btnRepair = button("Repair all", lambda: self.objEditor.do({"do": "repair", "in": strStore}))
        btnAdd = button("Add an item", lambda: self.objEditor.add_item(strStore))
        wgtShelf = _Shelf(strName, wgtTiles, btnRepair, btnAdd)
        wgtShelf.btnRepair, wgtShelf.btnAdd = btnRepair, btnAdd  # type: ignore[attr-defined]
        return wgtShelf

    def _fill(self, objSession: Session, wgtShelf: _Shelf, objStore: Store) -> None:
        """Shows what is in one bag."""

        def wear(objStack: Stack) -> float | None:
            """How good a thing still is."""
            return objSession.wear(objStack.strThing, objStack.strItem)

        lstStacks = sorted(objStore.dicStacks.items())
        wgtShelf.wgtTiles.objPaint.fncWear = wear
        wgtShelf.wgtTiles.fill(lstStacks, lambda tupPlace: (tupPlace[0], tupPlace[1].strItem))
        wgtShelf.tell(f"{len(lstStacks)} of {objStore.intSize}", "" if lstStacks else "Nothing in it.")
        blnWorn = any((dblGood := wear(objStack)) is not None and dblGood < 1 for _intPlace, objStack in lstStacks)
        wgtShelf.btnRepair.setVisible(blnWorn)  # type: ignore[attr-defined]
        wgtShelf.btnAdd.setEnabled(len(lstStacks) < objStore.intSize)  # type: ignore[attr-defined]

    def chosen(self) -> list[tuple[str, int, Stack]]:
        """The items that are chosen: the bag, the place in it, and what is there."""
        return [
            (strStore, intPlace, objStack)
            for strStore, wgtShelf in self.dicShelves.items()
            for intPlace, objStack in wgtShelf.wgtTiles.chosen()
        ]


class PlayerPane(QWidget):
    """The player: name, level and points. Every field is one change when it is left."""

    def __init__(self, objEditor: SaveEditor) -> None:
        """Builds the fields."""
        super().__init__()
        self.objEditor = objEditor
        self._strPlayer = ""
        self._blnFilling = False
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(22)
        self.txtName = QLineEdit()
        self.txtName.setMaxLength(24)
        self.txtName.editingFinished.connect(self._named)
        self.dicFields: dict[str, Number] = {}
        pnlMain = Group("Character")
        pnlMain.add(Line("Name", "", self.txtName))
        pnlMain.add(self._number("level", "Level", 1, game.MOST_LEVEL))
        pnlMain.add(Line("Health and food", "", button("Heal", self._heal)))
        layMain.addWidget(pnlMain)
        self.pnlStats = Group("Points")
        self.pnlStats.add(self._number("points", "Not used yet", 0, 65_535))
        self.dicLines = {strName: self._number(strName, strShown, 0, 999) for strName, strShown in _STATS.items()}
        for wgtLine in self.dicLines.values():
            self.pnlStats.add(wgtLine)
        layMain.addWidget(self.pnlStats)
        self.pnlTechnology = Group("Technology")
        self.pnlTechnology.add(self._number("technology", "Technology points", 0, 99_999))
        self.pnlTechnology.add(self._number("ancient", "Ancient technology points", 0, 99_999))
        layMain.addWidget(self.pnlTechnology)
        layMain.addStretch(1)

    def _number(self, strName: str, strTitle: str, intLeast: int, intMost: int) -> Line:
        """A line with one number."""
        numField = Number()
        numField.setRange(intLeast, intMost)
        numField.setKeyboardTracking(False)
        numField.setMinimumWidth(120)
        numField.valueChanged.connect(lambda intValue: self._set(strName, intValue))
        self.dicFields[strName] = numField
        return Line(strTitle, "", numField)

    def show_player(self, strPlayer: str) -> None:
        """Shows a player."""
        self._strPlayer = strPlayer
        objSession = self.objEditor.objSession
        if objSession is None:
            return
        dicBody = objSession.objEdit.body(strPlayer).dicShown
        objFolk = objSession.objEdit.objNow.dicFolks[strPlayer]
        self._blnFilling = True
        self.txtName.setText(dicBody["name"])
        for strName, varValue in {
            **dicBody["stats"],
            **objFolk.dicPoints,
            "level": dicBody["level"],
            "points": dicBody["points"],
        }.items():
            if strName in self.dicFields:
                self.dicFields[strName].setValue(varValue)
        for strName, wgtLine in self.dicLines.items():
            wgtLine.setVisible(strName in dicBody["stats"])
        self._blnFilling = False

    def _named(self) -> None:
        """The name was left."""
        strName = self.txtName.text().strip()
        if self._strPlayer and self.objEditor.objSession and strName != self.objEditor.objSession.name_of(self._strPlayer):
            self.objEditor.do({"do": "player", "id": self._strPlayer, "set": {"name": strName}})

    def _set(self, strName: str, intValue: int) -> None:
        """A number was changed."""
        if not self._blnFilling:
            dicSet = {"stats": {strName: intValue}} if strName in _STATS else {strName: intValue}
            self.objEditor.do({"do": "player", "id": self._strPlayer, "set": dicSet})

    def _heal(self) -> None:
        """Makes the player healthy and fed."""
        self.objEditor.do({"do": "player", "id": self._strPlayer, "set": {"heal": True}}, "Healed")


def number_of(lstPlaces: list[Place]) -> str:
    """How many Pals somebody has."""
    return text.count(sum(objPlace.intPals for objPlace in lstPlaces), "Pal")


def stacks(strItem: str) -> bool:
    """Says if there can be more than one of an item in one place."""
    return not item_of(strItem).get("wears")
