"""Breeding: which parents a Pal needs, the shortest way to it from the Pals somebody has, and what two Pals can have."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from ..core import text
from ..core.language import Name, shown
from ..core.worlds.breeding import Pair, objBreeding
from ..core.worlds.editing import Session
from ..core.worlds.game import objGame
from ..core.worlds.savefile import SaveError
from .forms import Choice
from .widgets import Group, Line, Search, Section, Tabs, button, label
from .worldedit import marks, pickers
from .worldedit.pickers import Offer, OfferList, Pick
from .worldsteps import Tool

if TYPE_CHECKING:
    from .window import Window

_NONE, _ALL = "", "*"


class Breeding(Tool):
    """The tool on the page. It only reads, so nothing is stopped and nothing is saved."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows the two questions, and reads the server's own world in the background."""
        super().__init__(frmWindow)
        self.strWanted = self.strOne = self.strOther = ""
        self._dicOwned: dict[str, set[str]] = {}
        self.wgtParts = Tabs(["One Pal", "Two parents"])
        self.wgtParts.sigChosen.connect(lambda _intPart: self._show())
        self.add(self.wgtParts)
        self.wgtTo = self._build_to()
        self.wgtFrom = self._build_from()
        for lstView in (self.lstWay, self.lstParents, self.lstChild):
            lstView.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._show()
        self._read()

    def _build_to(self) -> QWidget:
        """Which Pal it should be, from whose Pals, the way there, and every pair it comes from."""
        wgtTo = Section()
        wgtTo.layOuter.setSpacing(22)
        self.btnWanted = button("Choose", lambda: self._choose("strWanted"))
        self.cboWhose = Choice()
        self.cboWhose.currentIndexChanged.connect(lambda _intAt: self._show())
        pnlAsked = Group()
        pnlAsked.add(Line("The Pal", "", self.btnWanted))
        self.wgtWhose = Line("Whose Pals", "", self.cboWhose)
        pnlAsked.add(self.wgtWhose)
        wgtTo.add(pnlAsked)
        self.lblWay, self.lstWay = label("", "soft"), OfferList("Shortest way")
        self.wgtWay = Section("Shortest way")
        self.wgtWay.add(self.lblWay)
        self.wgtWay.add(self.lstWay)
        wgtTo.add(self.wgtWay)
        self.txtFind, self.lstParents = Search("Search Pals"), OfferList("Parents")
        self.txtFind.textChanged.connect(lambda _strTyped: self._find())
        self.wgtParents = Section("Parents")
        self.wgtParents.add(self.txtFind)
        self.wgtParents.add(self.lstParents)
        wgtTo.add(self.wgtParents)
        self.add(wgtTo)
        return wgtTo

    def _build_from(self) -> QWidget:
        """Two parents, and what they can have."""
        wgtFrom = Section()
        wgtFrom.layOuter.setSpacing(22)
        self.btnOne = button("Choose", lambda: self._choose("strOne"))
        self.btnOther = button("Choose", lambda: self._choose("strOther"))
        pnlAsked = Group()
        pnlAsked.add(Line("First parent", "", self.btnOne))
        pnlAsked.add(Line("Second parent", "", self.btnOther))
        wgtFrom.add(pnlAsked)
        self.lstChild = OfferList("What hatches")
        self.wgtChild = Section("What hatches")
        self.wgtChild.add(self.lstChild)
        wgtFrom.add(self.wgtChild)
        self.add(wgtFrom)
        return wgtFrom

    # Whose Pals

    def _read(self) -> None:
        """Reads the world, for the Pals somebody has. Without a world the rest works all the same."""

        def work() -> Session | None:
            """Goes on with a world the save editor has open."""
            try:
                return self.objEngine.objEditing.join()
            except (SaveError, OSError):
                return None

        self.objBridge.run(work, self._read_done)

    def _read_done(self, objSession: Session | None) -> None:
        """Offers everybody who has Pals. A base counts for all of them together only."""
        if objSession is None:
            return
        self._dicOwned = {_ALL: set()}
        dicNames = {_ALL: shown("Everybody")}
        for objPlace in objSession.places():
            setKinds = {objPal.dicShown["kind"].lower() for objPal in objSession.objEdit.pals_in(objPlace.strId)}
            self._dicOwned[_ALL] |= setKinds
            if objPlace.strPlayer:
                self._dicOwned.setdefault(objPlace.strPlayer, set()).update(setKinds)
                dicNames[objPlace.strPlayer] = objPlace.strName
        if self._dicOwned[_ALL]:
            for strId, strName in dicNames.items():
                self.cboWhose.addItem(strName, strId)
        self._show()

    @property
    def owned(self) -> set[str]:
        """The kinds of Pals that count, in small letters. An Alpha is the same Pal."""
        setKinds = self._dicOwned.get(self.cboWhose.currentData() or _NONE, set())
        return {objGame.kind(strKind).strId.lower() for strKind in setKinds}

    # Showing

    def _choose(self, strField: str) -> None:
        """Asks for a Pal, and keeps the answer in one of the three fields."""
        lstOffers = [objOffer for objOffer in pickers.pals() if objOffer.strId.lower() in objBreeding.dicKnown]
        if strKind := Pick(self, "Choose a Pal", "Choose", lstOffers, "Search Pals").ask():
            setattr(self, strField, strKind)
            self.txtFind.clear()
            self._show()

    def show_pal(self, strKind: str) -> None:
        """Shows the way to a Pal. What was typed belongs to the last one."""
        self.strWanted = strKind
        self.txtFind.clear()
        self._show()

    def _show(self) -> None:
        """Shows what was asked."""
        blnTo = self.wgtParts.intChosen == 0
        self.wgtTo.setVisible(blnTo)
        self.wgtFrom.setVisible(not blnTo)
        for btnOne, strKind in (
            (self.btnWanted, self.strWanted),
            (self.btnOne, self.strOne),
            (self.btnOther, self.strOther),
        ):
            btnOne.setText(objGame.kind(strKind).strName if strKind else shown("Choose"))
        setOwned = self.owned
        self.wgtWhose.setVisible(bool(self._dicOwned.get(_ALL)))
        self.wgtWay.setVisible(bool(self.strWanted and setOwned))
        self.wgtParents.setVisible(bool(self.strWanted))
        if self.strWanted:
            self._show_way(setOwned)
            lstPairs = objBreeding.parents(self.strWanted)
            # What somebody can do right now comes first, then what lacks one of the two.
            lstPairs.sort(key=lambda objPair: -_there(objPair, setOwned))
            self.lstParents.objModel.fill([_pair(objPair, setOwned) for objPair in lstPairs])
            self.txtFind.setVisible(len(lstPairs) > 8)
            self._find()
        self.wgtChild.setVisible(bool(self.strOne and self.strOther))
        if self.strOne and self.strOther:
            _fill(self.lstChild, [_child(objPair) for objPair in objBreeding.children(self.strOne, self.strOther)])

    def _show_way(self, setOwned: set[str]) -> None:
        """The eggs one after the other, or why there are none."""
        lstWay = objBreeding.way(setOwned, self.strWanted) if setOwned else None
        if lstWay is None:
            self.lblWay.setText(shown("These Pals do not lead there."))
        elif not lstWay:
            self.lblWay.setText(shown("That Pal is already there."))
        else:
            self.lblWay.setText(shown(text.count(len(lstWay), "egg")))
        _fill(self.lstWay, [_step(objPair) for objPair in lstWay or []])

    def _find(self) -> None:
        """Shows the pairs that fit what was typed."""
        self.lstParents.objModel.find(self.txtFind.text())
        _size(self.lstParents)


def _fill(lstView: OfferList, lstOffers: Sequence[Offer]) -> None:
    """Shows lines, all of them at once."""
    lstView.objModel.fill(lstOffers)
    _size(lstView)


def _size(lstView: OfferList) -> None:
    """As high as its lines, because the page scrolls and not the list."""
    intLines = len(lstView.objModel.lstShown)
    lstView.setVisible(intLines > 0)
    lstView.setFixedHeight(max(0, lstView.sizeHintForRow(0)) * intLines + 2)


def _there(objPair: Pair, setOwned: set[str]) -> int:
    """How many of the two somebody has."""
    return (objPair.strOne.lower() in setOwned) + (objPair.strOther.lower() in setOwned)


def _both(objPair: Pair) -> str:
    """The names of the parents."""
    return f"{objGame.kind(objPair.strOne).strName} + {objGame.kind(objPair.strOther).strName}"


def _female(objPair: Pair) -> str:
    """Says which one has to be female, where it counts."""
    return shown(f"Female: {Name(objGame.kind(objPair.strOne).strName)}") if objPair.blnFemaleOne else ""


def _pair(objPair: Pair, setOwned: set[str]) -> Offer:
    """A line for two parents."""
    strSide = shown("Both there") if _there(objPair, setOwned) == 2 else ""
    return Offer("", _both(objPair), _female(objPair), strSide, _marks(objPair.strOne))


def _child(objPair: Pair) -> Offer:
    """A line for what hatches."""
    return Offer("", objGame.kind(objPair.strChild).strName, _female(objPair), "", _marks(objPair.strChild))


def _step(objPair: Pair) -> Offer:
    """A line for one egg on the way: the child, and its parents under it."""
    strText = ", ".join(filter(None, (_both(objPair), _female(objPair))))
    return Offer("", objGame.kind(objPair.strChild).strName, strText, "", _marks(objPair.strChild))


def _marks(strKind: str) -> list[marks.Mark]:
    """The colors of a Pal."""
    return marks.elements(objGame.kind(strKind).lstElements)
