"""The maps of a server of Halo: what it plays, in which order, and for how many players."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCompleter, QWidget

from ..core import text
from ..core.games.rounds import Round, Rounds, RoundsError, shown_map
from ..core.games.server import GameServer
from ..core.language import Name, shown
from .forms import Choice, Number
from .gamemods import together
from .widgets import Ask, Group, Icon, Line, Page, button, label

if TYPE_CHECKING:
    from .window import Window


def size(objRound: Round) -> str:
    """For how many players it is, or nothing."""
    if objRound.intLow > 1 and objRound.intHigh:
        return f"{objRound.intLow} to {objRound.intHigh} players"
    if objRound.intLow > 1:
        return f"From {text.count(objRound.intLow, 'player')}"
    return f"Up to {text.count(objRound.intHigh, 'player')}" if objRound.intHigh else ""


class GameMaps(Page):
    """The tab with its games."""

    def __init__(self, frmWindow: Window, objServer: GameServer) -> None:
        """Starts empty."""
        super().__init__("")
        self.frmWindow, self.objServer, self.objRounds = frmWindow, objServer, Rounds(objServer)
        self.pnlGames = Group("")
        self.add(self.pnlGames)
        self.finish()

    def show_maps(self) -> None:
        """Draws the list again."""
        self.pnlGames.empty()
        try:
            lstRounds = self.objRounds.read()
        except RoundsError as excError:
            self.pnlGames.add(label(str(excError), "bad"))
            return
        for intAt, objRound in enumerate(lstRounds):
            self._draw_one(intAt, objRound, lstRounds)
        if not lstRounds:
            self.pnlGames.add(label("No maps chosen yet.", "soft"))
        elif self.objRounds.voted:
            self.pnlGames.add(label("Players vote on these.", "soft"))
        lstButtons = [button("Add a map", self._choose, "primary")]
        if lstRounds and self.objServer.objRunner.running and self.objRounds.take:
            lstButtons.append(button("Use now", self._use))
        for btnOne in lstButtons:
            btnOne.setAutoDefault(False)
        self.pnlGames.add_row(*lstButtons, 1, blnJoined=not lstRounds)

    def _draw_one(self, intAt: int, objRound: Round, lstRounds: Sequence[Round]) -> None:
        """One line: the map, its game type, and ways to move and to delete it."""
        strMap = shown_map(self.objRounds.strGame, objRound.strMap)
        lstOthers = [*lstRounds[:intAt], *lstRounds[intAt + 1 :]]
        lstParts: list[QWidget] = []
        if not self.objRounds.voted:
            for strTitle, intTo in (("Up", intAt - 1), ("Down", intAt + 1)):
                lstMoved = [*lstOthers[: max(0, intTo)], objRound, *lstOthers[max(0, intTo) :]]
                btnMove = button(strTitle, lambda lstMoved=lstMoved: self._keep(lstMoved))
                btnMove.setEnabled(0 <= intTo < len(lstRounds))
                lstParts.append(btnMove)
        lstParts.append(button("Delete", lambda: self._keep(lstOthers)))
        for wgtOne in lstParts:
            wgtOne.setAccessibleDescription(strMap)
        strAbout = " · ".join(filter(None, (objRound.strKind, shown(size(objRound)))))
        self.pnlGames.add(Line(Name(strMap), Name(strAbout), together(*lstParts), wgtLead=Icon("map", "soft", 18)))

    def _keep(self, lstRounds: Sequence[Round]) -> bool:
        """Writes the new order, or says why not."""
        try:
            self.objRounds.keep(lstRounds)
        except RoundsError as excError:
            self.frmWindow.say(str(excError), "warn")
            return False
        QTimer.singleShot(0, self.show_maps)
        return True

    def _choose(self) -> None:
        """Asks the server what it has, and then the person."""
        self.frmWindow.objBridge.run(self.objRounds.names, lambda tupNames: self._add(*tupNames))

    def _add(self, lstMaps: list[tuple[str, str]], lstKinds: list[str]) -> None:
        """Adds a game at the end."""
        AddMap(
            self, lstMaps, lstKinds, self.objRounds.sized, lambda objNew: self._keep([*self.objRounds.read(), objNew])
        ).exec()

    def _use(self) -> None:
        """Lets a server that runs take the new order."""
        self.frmWindow.objBridge.run(
            lambda: self.objServer.tell(self.objRounds.take), strSaid="The server has the new order."
        )


class AddMap(Ask):
    """Asks for a map, a game type, and how many players it is for."""

    def __init__(
        self,
        wgtParent: QWidget,
        lstMaps: list[tuple[str, str]],
        lstKinds: list[str],
        intMost: int,
        fncKeep: Callable[[Round], bool],
    ) -> None:
        """``intMost`` is 0 when the server does not ask for how many players."""
        super().__init__(wgtParent, "Add a map", "", "Add")
        self._fncKeep, self._dicIds = fncKeep, {strName: strMap for strMap, strName in reversed(lstMaps)}
        # Two maps with the same name are told apart by what the server calls them.
        dicSeen: dict[str, int] = {}
        for _strMap, strName in lstMaps:
            dicSeen[strName] = dicSeen.get(strName, 0) + 1
        lstNames = [strMap if dicSeen[strName] > 1 else strName for strMap, strName in lstMaps]
        self.cboMap, self.cboKind = self._list("Map", lstNames), self._list("Game type", lstKinds)
        self.numLow, self.numHigh = Number(), Number()
        pnlAll = Group("")
        pnlAll.add(Line("Map", "", self.cboMap))
        pnlAll.add(Line("Game type", "", self.cboKind))
        if intMost:
            for strTitle, numOne in (("Fewest players", self.numLow), ("Most players", self.numHigh)):
                numOne.setRange(0, intMost)
                numOne.setSpecialValueText(shown("Any"))
                numOne.setAccessibleName(shown(strTitle))
                pnlAll.add(Line(strTitle, "", numOne))
        self.layFields.addWidget(pnlAll)

    @staticmethod
    def _list(strTitle: str, lstWords: Sequence[str]) -> Choice:
        """A list that also takes a name which is not in it, like that of a map somebody made."""
        cboOne = Choice()
        cboOne.setEditable(True)
        cboOne.setInsertPolicy(Choice.InsertPolicy.NoInsert)
        cboOne.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        cboOne.addItems(list(dict.fromkeys(lstWords)))
        cboOne.setMinimumWidth(260)
        cboOne.setAccessibleName(shown(strTitle))
        return cboOne

    def accept(self) -> None:
        """Closes only when it was kept."""
        strMap = self.cboMap.currentText().strip()
        objRound = Round(self._dicIds.get(strMap, strMap), self.cboKind.currentText().strip())
        if self._fncKeep(replace(objRound, intLow=self.numLow.value(), intHigh=self.numHigh.value())):
            super().accept()
