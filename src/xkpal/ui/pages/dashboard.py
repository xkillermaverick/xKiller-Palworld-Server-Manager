"""The first page: how the server is doing, what happened and what is planned, on cards the user can arrange."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout

from ...core import arrangement, runtimes, text
from ...core.engine import Link, State
from .. import homecards
from ..board import Board, Tile
from ..links import go
from ..widgets import Banner, Page, button, clear

if TYPE_CHECKING:
    from ..window import Window

# What makes each card, and whether it needs a line of its own.
_MAKERS = {
    "numbers": (homecards.Numbers, True),
    "plans": (homecards.Plans, True),
    "players": (homecards.Here, False),
    "events": (homecards.Recent, False),
    "message": (homecards.Speak, False),
    "address": (homecards.Address, False),
}
# These say nothing about a server on another computer.
_NEAR = ("plans", "address")


class Dashboard(Page):
    """The first page: how the server is doing and what happens next."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("")
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.layBody.setSpacing(12)
        self.wgtBanner = Banner()
        self.add(self.wgtBanner)
        dicTiles = {
            strId: Tile(strId, arrangement.CARDS[strId], typCard(frmWindow), blnWide)
            for strId, (typCard, blnWide) in _MAKERS.items()
            if not (self.objEngine.distant and strId in _NEAR)
        }
        self._dicTiles = dicTiles
        self.wgtBoard = Board(dicTiles, self._moved)
        self.add(self.wgtBoard)
        # Choosing cards is rare, so it stands at the very end.
        self.layChoices = QHBoxLayout()
        self.layChoices.setSpacing(8)
        self.layBody.addLayout(self.layChoices)
        self.finish()
        self._show_board()

    def _show_board(self) -> None:
        """Shows the cards in the user's order, and under them what can be done with the arrangement."""
        lstShown = arrangement.cards(self.objEngine.settings.objInterface)
        self.wgtBoard.show_order(lstShown)
        clear(self.layChoices)
        self.layChoices.addStretch(1)
        if not self.wgtBoard.arranging:
            self.layChoices.addWidget(button("Edit cards", lambda: self._arrange(True), "link"))
        else:
            for strId, objTile in self._dicTiles.items():
                if strId not in lstShown:
                    btnAdd = button(f"Add {objTile.strName}", lambda strId=strId: self._bring(strId))
                    self.layChoices.addWidget(btnAdd)
            self.layChoices.addWidget(button("Done", lambda: self._arrange(False), "primary"))
        self.layChoices.addStretch(1)
        self.layChoices.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def _arrange(self, blnOn: bool) -> None:
        """Starts or ends moving the cards."""
        self.wgtBoard.arrange(blnOn)
        self._show_board()

    def _moved(self, lstOrder: list[str], strAway: str) -> None:
        """Keeps the new order, and what was put away."""
        objInterface = self.objEngine.settings.objInterface
        self.frmWindow.objDesk.objHistory.remember(objInterface, "cards")
        objInterface.lstCards = arrangement.placed(arrangement.CARDS, lstOrder)
        if strAway:
            objInterface.lstCardsAway = [*objInterface.lstCardsAway, strAway]
            self._show_board()
        self.frmWindow.objBridge.save_soon()

    def _bring(self, strId: str) -> None:
        """Brings back a card that was put away."""
        objInterface = self.objEngine.settings.objInterface
        self.frmWindow.objDesk.objHistory.remember(objInterface, "cards")
        objInterface.lstCardsAway = [strOne for strOne in objInterface.lstCardsAway if strOne != strId]
        self._show_board()
        self.refresh()
        self.frmWindow.objBridge.save_soon()

    def refresh(self) -> None:
        """Brings every card that can be seen up to date."""
        if self.frmWindow.needs_setup:
            self.frmWindow.open("dashboard")
            return
        self._show_banner()
        for strId in arrangement.cards(self.objEngine.settings.objInterface):
            if strId in self._dicTiles:
                self._dicTiles[strId].wgtCard.refresh()

    def _show_banner(self) -> None:
        """Shows the one message that matters most now."""
        objEngine, frmWindow, objNow = self.objEngine, self.frmWindow, self.frmWindow.objLatest
        objUpdates, varNews = objEngine.objFeatures.get("app_updates"), objEngine.objFeatures.get("server_updates")
        if not objNow.running and objEngine.runtime_missing and not objEngine.busy:
            strName = runtimes.VISUAL.strName
            strWhich = f"a newer {strName}" if runtimes.version_here() else strName
            self.wgtBanner.show_for(
                f"The server needs {strWhich} to start. It is free.",
                ("Install", lambda: frmWindow.objBridge.attempt(lambda: objEngine.add_runtime(runtimes.VISUAL))),
                ("Get it yourself", lambda: go(runtimes.VISUAL.strPage)),
            )
        elif objNow.enmLink is Link.OFF and objEngine.objWorld is not None:
            self.wgtBanner.show_for(
                "The app cannot see players or save. REST API is off.",
                ("Turn on", self._connect),
            )
        elif objEngine.distant and objNow.enmState is State.AWAY:
            blnRefused = objNow.enmLink is Link.REFUSED
            self.wgtBanner.show_for(
                "The server refused the admin password." if blnRefused else "The other computer is not answering.",
                ("Check the connection", lambda: frmWindow.open("server")),
            )
        elif objNow.enmLink is Link.REFUSED:
            self.wgtBanner.show_for(
                "The running server uses a different admin password from its settings file. A restart fixes this.",
                ("Restart now", lambda: frmWindow.objBridge.attempt(objEngine.restart_server)),
            )
        elif objNow.intSettingsWaiting and objNow.running:
            self.wgtBanner.show_for(
                f"{text.count(objNow.intSettingsWaiting, 'setting')} will change at the next restart.",
                ("Restart now", lambda: frmWindow.objBridge.attempt(objEngine.restart_server)),
                ("Review", lambda: frmWindow.open("world" if objEngine.objWorld.dicWaiting else "tuneup")),
            )
        elif varNews is not None and varNews.available and objEngine.refused(varNews.available):
            self.wgtBanner.show_for(
                "The new Palworld failed the test. Your server stays as it is.",
                ("Show", lambda: frmWindow.open("updates")),
            )
        elif varNews is not None and varNews.available and objNow.enmState is not State.INSTALLING:
            self.wgtBanner.show_for(
                "A newer Palworld server is out. Players with the new version cannot join until you update.",
                (
                    "Update server",
                    lambda: frmWindow.objBridge.attempt(
                        lambda: objEngine.install_server(intSeconds=60 if objNow.running else 0)
                    ),
                ),
            )
        elif objUpdates is not None and objUpdates.objRelease is not None:
            self.wgtBanner.show_for(
                f"Version {objUpdates.objRelease.strVersion} of this app is out.",
                ("What's new", lambda: frmWindow.open("about")),
            )
        else:
            self.wgtBanner.hide()

    def _connect(self) -> None:
        """Turns on the connection the app needs to see and control the server."""
        objEngine = self.objEngine
        self.frmWindow.objBridge.run(
            lambda: objEngine.objWorld and objEngine.change_world_settings(objEngine.objWorld.connection_changes()),
            lambda objNow: self.frmWindow.say(
                "Turned on." if objNow else "It turns on at the next restart.", "good" if objNow else ""
            ),
        )


create = Dashboard
