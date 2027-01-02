"""The ranking of one server of another game: who plays how much, how well, and which level that makes."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog

from ..core import text
from ..core.games.ladder import write_standings
from ..core.games.profiles import NOTHING
from ..core.games.server import GameServer
from ..core.language import shown
from .forms import Form
from .widgets import Ask, Group, Page, Table, button

if TYPE_CHECKING:
    from .window import Window


class GameRanking(Page):
    """The tab with its players, the best ones first."""

    def __init__(self, frmWindow: Window, objServer: GameServer) -> None:
        """Starts empty."""
        super().__init__("")
        self.frmWindow, self.objServer = frmWindow, objServer
        self.tblAll = Table(
            [
                ("Player", lambda objOne: objOne.strName, lambda objOne: objOne.strName.casefold()),
                ("Rank", lambda objOne: objOne.rank, lambda objOne: (objOne.intRated > 0, objOne.intRank, objOne.intXp)),
                ("MMR", lambda objOne: objOne.intXp if objOne.intRank else "", lambda objOne: objOne.intXp),
                (
                    "In-game rank",
                    lambda objOne: shown(objOne.about),
                    lambda objOne: int("".join(filter(str.isdecimal, objOne.strGameRank)) or 0),
                ),
                ("Platform", lambda objOne: objOne.strFrom or NOTHING, lambda objOne: objOne.strFrom),
                ("Level", lambda objOne: objOne.level, lambda objOne: objOne.worth),
                ("Played", lambda objOne: text.duration(objOne.dblPlayed), lambda objOne: objOne.dblPlayed),
                ("Wins", lambda objOne: objOne.intWins, lambda objOne: objOne.intWins),
                ("Rounds", lambda objOne: objOne.intRounds, lambda objOne: objOne.intRounds),
                ("Points", lambda objOne: objOne.intPoints, lambda objOne: objOne.intPoints),
                ("Last seen", lambda objOne: text.when(objOne.dblLast), lambda objOne: objOne.dblLast),
            ],
            "Players show up here while the server runs.",
            strIcon="trophy",
            intHeight=440,
            strName="Ranking",
            fncFace=lambda objOne: (objOne.strName, objOne.strName),
        )
        pnlAll = Group("")
        pnlAll.add(self.tblAll)
        self.btnSave = button("Export", self._save)
        self.btnAnew = button("Start over", self._anew)
        for btnOne in (self.btnSave, self.btnAnew):
            btnOne.setAutoDefault(False)
        pnlAll.add_row(self.btnSave, self.btnAnew, 1)
        self.add(pnlAll)
        frmHow = Form(frmWindow.objBridge)
        strHow = "A level for time and rounds, and a rank for playing well, where the game tells points."
        frmHow.switch("Ranking", strHow, objServer.objOwn, "blnLadder")
        frmHow.switch("One rank on all your servers of this game", "", objServer.objOwn, "blnOneRank")
        if objServer.objGame.text("say"):
            frmHow.switch("Say new levels and ranks in the game", "", objServer.objOwn, "blnLevels")
        self.add(frmHow)
        self.finish()

    def show_ranking(self) -> None:
        """Draws the list again."""
        lstAll = self.objServer.objLadder.best()
        self.tblAll.fill(lstAll)
        for btnOne in (self.btnSave, self.btnAnew):
            btnOne.setEnabled(bool(lstAll))

    def _save(self) -> None:
        """Keeps it as a file for a spreadsheet."""
        strPath, _ = QFileDialog.getSaveFileName(
            self, shown("Export players"), f"{self.objServer.objOwn.strName}.csv", "Table (*.csv)"
        )
        if strPath:
            objLadder = self.objServer.objLadder
            self.frmWindow.objBridge.run(lambda: write_standings(objLadder, Path(strPath)), strSaid="Players saved.")

    def _anew(self) -> None:
        """Everybody begins anew, after asking."""
        if Ask.sure(
            self,
            "Start the ranking over?",
            "Everybody begins anew, also on servers that share the ranks.",
            "Start over",
            blnDanger=True,
        ):
            self.objServer.objLadder.forget()
            self.show_ranking()
