"""The servers of other games: a row for each one, and a way to add more."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QMenu, QWidget

from ...core.games import catalog, profiles
from ...core.language import Name, shown
from .. import addgame, gamewindow
from ..folds import FeatureForm
from ..forms import Form
from ..links import go, show_place
from ..widgets import Ask, Group, Icon, Line, Page, Switch, button, label, set_role

if TYPE_CHECKING:
    from ...core.games.server import GameServer
    from ...core.parts.games import Games
    from ..window import Window


class GamesPage(Page):
    """The page with every server of another game."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds what always stays."""
        super().__init__("Other games", "")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._varDrawn: object = None
        self._dicLines: dict[str, tuple[Line, QWidget]] = {}
        self.add(
            FeatureForm(
                self.objBridge,
                "games",
                lambda _blnOn: self.refresh(),
                lstPoints=(
                    ("download", "Installed with one click"),
                    ("settings", "Settings in plain words"),
                    ("archive", "Backups of every world"),
                ),
            )
        )
        self.pnlServers = Group("Servers")
        self.add(self.pnlServers)
        # shortcut: one key for all servers. When two owners share this app, a server needs a key of its own.
        self.frmPlayers = Form(
            self.objBridge,
            "What is known about players",
            "Hours and kills on Steam and the level on FACEIT, when a profile is public. Only numbers of the same game count for the rank.",
        )
        for strTitle, strName, strPage in (
            ("Steam key", profiles.STEAM_KEY, profiles.STEAM_PAGE),
            ("FACEIT key", profiles.FACEIT_KEY, profiles.FACEIT_PAGE),
        ):
            self.frmPlayers.secret(strTitle, "", strName, "Paste your key")
            btnKey = button("Get key", partial(go, strPage))
            btnKey.setAccessibleDescription(shown(strTitle))
            self.frmPlayers.add_row(btnKey, 1, blnJoined=False)
        self.lblPlayers = label("", "warn")
        self.add(self.frmPlayers)
        self.add(self.lblPlayers)
        self.finish()
        self._tmrLook = QTimer(self, interval=1000)
        self._tmrLook.timeout.connect(self.refresh)
        self.refresh()

    @property
    def objPart(self) -> Games | None:
        """The part that looks after them, while it is on."""
        return self.objEngine.objFeatures.get("games")

    def shown(self) -> None:
        """The page is seen: looks every second."""
        self._tmrLook.start()
        self.refresh()

    def hidden(self) -> None:
        """The page is hidden: stops looking."""
        self._tmrLook.stop()

    def refresh(self) -> None:
        """Shows how each of them is doing. The rows are only made again when there are others."""
        objPart = self.objPart
        self.pnlServers.setVisible(objPart is not None)
        self.frmPlayers.setVisible(objPart is not None)
        if objPart is None:
            self._varDrawn = None
            return
        self.lblPlayers.setText(shown(objPart.objProfiles.strProblem))
        self.lblPlayers.setVisible(bool(objPart.objProfiles.strProblem))
        lstServers = list(objPart.dicServers.values())
        varNow = [(objServer.objOwn.strId, objServer.objOwn.strName) for objServer in lstServers]
        if varNow != self._varDrawn:
            self._varDrawn = varNow
            self._draw(lstServers)
        for objServer in lstServers:
            wgtLine, btnPower = self._dicLines[objServer.objOwn.strId]
            strAbout, strRole = gamewindow.about(objServer)
            if strRole != "warn" and objServer.objGame.strName != objServer.objOwn.strName:
                strAbout = f"{objServer.objGame.strName} · {strAbout}"
            if wgtLine.lblHelp.text() != strAbout:
                wgtLine.lblHelp.setText(strAbout)
                set_role(wgtLine.lblHelp, strRole)
            blnBusy = objServer.objTask is not None
            strPower = shown("Cancel" if blnBusy else "Stop" if objServer.objRunner.running else "Start")
            if btnPower.text() != strPower:
                btnPower.setText(strPower)
                btnPower.setAccessibleDescription(objServer.objOwn.strName)
            btnPower.setEnabled(not blnBusy or objServer.objTask.blnCanCancel)

    def _draw(self, lstServers: list[GameServer]) -> None:
        """Makes the rows."""
        self.pnlServers.empty()
        self._dicLines = {}
        for objServer in lstServers:
            wgtBox = QWidget()
            layBox = QHBoxLayout(wgtBox)
            layBox.setContentsMargins(0, 0, 0, 0)
            layBox.setSpacing(8)
            btnPower = button("Start", lambda objServer=objServer: self._power(objServer))
            btnOpen = button("Manage", lambda objServer=objServer: self._open(objServer))
            btnOpen.setAccessibleDescription(objServer.objOwn.strName)
            btnMore = button("More")
            btnMore.setAccessibleName(shown(f"More about {objServer.objOwn.strName}"))
            btnMore.setMenu(self._menu(objServer, btnMore))
            for btnOne in (btnPower, btnOpen, btnMore):
                layBox.addWidget(btnOne)
            wgtLine = Line(Name(objServer.objOwn.strName), " ", wgtBox, wgtLead=Icon("gamepad-2", "soft", 20))
            self._dicLines[objServer.objOwn.strId] = (wgtLine, btnPower)
            self.pnlServers.add(wgtLine)
        if not lstServers:
            intGames = sum(bool(objGame.program) for objGame in catalog.all_games())
            self.pnlServers.add(label(f"Minecraft, Rust, Valheim, ARK and {intGames - 4} more.", "soft"))
        self.pnlServers.add_row(button("Add server", self._add, "primary"), 1, blnJoined=not lstServers)

    def _menu(self, objServer: GameServer, btnMore: QWidget) -> QMenu:
        """What is not needed every day."""
        mnuMore = QMenu(btnMore)
        for intTab, strTab in enumerate(gamewindow.tabs(objServer)):
            mnuMore.addAction(shown(strTab), lambda intTab=intTab: self._open(objServer, intTab))
        mnuMore.addSeparator()
        mnuMore.addAction(shown("Open folder"), lambda: show_place(objServer.root))
        if objServer.objGame.installs:
            mnuMore.addAction(shown("Update now"), lambda: self._begin(objServer.update()))
        mnuMore.addAction(shown("Make a copy"), lambda: self._copy(objServer))
        mnuMore.addSeparator()
        mnuMore.addAction(shown("Remove"), lambda: self._remove(objServer))
        return mnuMore

    def _copy(self, objServer: GameServer) -> None:
        """Makes another one like it."""
        self.objBridge.attempt(lambda: self._begin(self.objPart.copy(objServer)))

    def _begin(self, blnBegun: bool) -> None:
        """Shows that something began, or says why not."""
        if not blnBegun:
            self.frmWindow.say("Something else is still being done. Try again in a moment.", "warn")
        self.refresh()

    def _power(self, objServer: GameServer) -> None:
        """Starts it, stops it, or stops what is being done."""
        if objServer.objTask is not None:
            objServer.objTask.cancel()
        else:
            self._begin(objServer.want(not objServer.objRunner.running))

    def _open(self, objServer: GameServer, intTab: int = 0) -> None:
        """Opens the window for one."""
        gamewindow.show(self.frmWindow, objServer, intTab)
        self.refresh()

    def _add(self) -> None:
        """Asks for a new one."""
        if self.objPart is not None and addgame.ask(self.frmWindow, self.objPart):
            self.refresh()

    def _remove(self, objServer: GameServer) -> None:
        """Takes one off the list, after asking what happens to its folder."""
        objPart = self.objPart
        if objPart is None:
            return
        frmAsk = Ask(self.frmWindow, f"Remove {objServer.objOwn.strName}?", "Its backups stay.", "Remove", blnDanger=True)
        chkFiles = Switch("Delete its folder too", False)
        if objPart.may_delete(objServer):
            frmAsk.layFields.addWidget(Line("Delete its folder too", "With its worlds. This cannot be undone.", chkFiles))
        if frmAsk.exec():
            blnFiles = chkFiles.isChecked()
            self.objBridge.run(lambda: objPart.remove(objServer, blnFiles=blnFiles), fncEnded=self.refresh)


create = GamesPage
