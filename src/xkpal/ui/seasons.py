"""The seasons on the Backups page: which one is on, ending it, and the tables of those before."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..core import text
from ..core.language import shown
from ..core.seasons import Season, following
from .widgets import Ask, Group, Line, Picked, Table, button, label

if TYPE_CHECKING:
    from .window import Window

WARNING = 300  # So long the players are told before the world closes.


class Standing(Ask):
    """The table of one season."""

    def __init__(self, frmWindow: Window, objSeason: Season) -> None:
        """Shows the players, and the guilds when there were some."""
        super().__init__(frmWindow, objSeason.strName, f"Ended {text.when(objSeason.dblEnded, blnInside=True)}", "Done")
        self.btnBack.hide()
        self.setMinimumWidth(560)
        self.tblPlayers = Table(
            [
                ("Player", lambda dicOne: dicOne["name"], lambda dicOne: dicOne["name"].casefold()),
                ("Level", lambda dicOne: dicOne["level"], lambda dicOne: dicOne["level"]),
                ("Pals", lambda dicOne: dicOne["pals"], lambda dicOne: dicOne["pals"]),
            ],
            "Nobody was in this world.",
            strIcon="users",
            intHeight=300,
            strName="Players",
        )
        self.tblPlayers.fill(objSeason.lstPlayers)
        self.layFields.addWidget(self.tblPlayers)
        if objSeason.lstGuilds:
            self.tblGuilds = Table(
                [
                    ("Guild", lambda dicOne: dicOne["name"], lambda dicOne: dicOne["name"].casefold()),
                    ("Players", lambda dicOne: dicOne["people"], lambda dicOne: dicOne["people"]),
                    ("Levels together", lambda dicOne: dicOne["levels"], lambda dicOne: dicOne["levels"]),
                ],
                "",
                strIcon="flag",
                intHeight=200,
                strName="Guilds",
            )
            self.tblGuilds.fill(objSeason.lstGuilds)
            self.layFields.addSpacing(10)
            self.layFields.addWidget(self.tblGuilds)


class Seasons(Group):
    """The season that is on, and the list of those before."""

    def __init__(self, frmWindow: Window) -> None:
        """Draws both."""
        super().__init__("Seasons")
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.btnEnd = button("End season", self._end)
        self.wgtNow = self.add(Line(" ", " ", self.btnEnd))
        self.tblPast = Table(
            [
                ("Season", lambda objOne: objOne.strName, lambda objOne: objOne.dblEnded),
                ("Ended", lambda objOne: text.when(objOne.dblEnded), lambda objOne: objOne.dblEnded),
                (
                    "First place",
                    lambda objOne: objOne.lstPlayers[0]["name"] if objOne.lstPlayers else "",
                    lambda objOne: objOne.lstPlayers[0]["name"].casefold() if objOne.lstPlayers else "",
                ),
                ("Players", lambda objOne: len(objOne.lstPlayers), lambda objOne: len(objOne.lstPlayers)),
            ],
            "No season is over yet.",
            strIcon="trophy",
            intHeight=240,
            strName="Seasons",
        )
        self.add(self.tblPast)
        self.add(
            Picked(
                self.tblPast,
                "Choose a season to see its table.",
                button("Show table", lambda: Standing(self.frmWindow, self.tblPast.current).exec()),
                label("Its world is in the list of worlds.", "soft", blnWrap=False),
            )
        )
        self.refresh()

    def refresh(self) -> None:
        """Shows how things are now."""
        objLog = self.objEngine.objSeasons
        self.wgtNow.lblName.setText(objLog.objNow.strName)
        strSince = f"Since {text.when(objLog.objNow.dblBegan, blnInside=True)}" if objLog.objNow.dblBegan else ""
        self.wgtNow.lblHelp.setText(
            shown(strSince or "At the end, the best players are written down and a new world begins.")
        )
        self.btnEnd.setEnabled(self.frmWindow.objLatest.objTask is None and self.objEngine.objLayout is not None)
        if self.tblPast.objModel.lstItems != objLog.lstPast:
            self.tblPast.fill(list(objLog.lstPast))

    def _end(self) -> None:
        """Asks what the next one is called, and ends this one."""
        objEngine, strName = self.objEngine, self.objEngine.objSeasons.objNow.strName
        objMetrics = objEngine.objSnapshot.objMetrics
        blnPlaying = bool(objMetrics and objMetrics.intPlayers)
        strWarn = " Players are told five minutes before." if blnPlaying else ""
        strNext = Ask.words(
            self.frmWindow,
            f"End {strName}?",
            f"Everybody begins again in a new world. The old one is kept, with a table of the best players.{strWarn}",
            "End season",
            following(strName),
            "Name of the next season",
        )
        if strNext is not None:
            self.frmWindow.objBridge.attempt(
                lambda: objEngine.next_season(" ".join(strNext.split())[:60], WARNING if blnPlaying else 0)
            )
