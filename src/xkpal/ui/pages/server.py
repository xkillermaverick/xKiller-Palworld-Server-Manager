"""Where the server is and how it starts."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMenu

from ...core import addresses, routers, ways
from ...core.language import shown
from ...core.layout import WINDOWS
from ..checks import FileCheck
from ..forms import Form
from ..homename import HomeNameCard
from ..links import go, show_place
from ..wall import WallLine
from ..ways import WayPicker
from ..widgets import Ask, Group, Line, Page, button, label

if TYPE_CHECKING:
    from ..window import Window


# Why friends elsewhere cannot join, although the port is open in the router.
_UNREACHED = {
    routers.Why.SHARED: "Your internet provider shares it with other customers. Ask for an address of your own, or use a tunnel.",
    routers.Why.BEHIND: "There is a second router in front of yours. Open the port in both, or use a tunnel.",
}


class Server(Page):
    """The page with everything about how the server starts."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Server setup")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        objEngine, objOptions = self.objEngine, self.objEngine.settings.objServer
        objLaunch = objOptions.objLaunch

        pnlPlace = Form(self.objBridge, "Server")
        self.txtFolder = pnlPlace.folder("Folder", "", objOptions.strFolder, self._use)
        self.lblBuild = label("", "soft")
        pnlPlace.add(self.lblBuild, blnJoined=True)
        btnFiles = button("Open a settings file")
        self.mnuFiles = QMenu(btnFiles)
        self.mnuFiles.aboutToShow.connect(self._fill_files)
        btnFiles.setMenu(self.mnuFiles)
        pnlPlace.add_row(
            button("Update or repair", self._repair),
            btnFiles,
            button(
                "Open folder",
                lambda: show_place(self.objEngine.settings.objServer.strFolder),
            ),
            1,
        )
        self.add(pnlPlace)

        self.wgtWays = WayPicker(frmWindow)
        self.add(self.wgtWays)

        pnlJoin = Group("How players join")
        self.lblHome = label("")
        pnlJoin.add(Line("Local address", "", self.lblHome))
        self.btnAway = button("Look up", self._look)
        pnlJoin.add(
            Line(
                "Internet address",
                "Your router must send the game port (UDP) to this computer.",
                self.btnAway,
            )
        )
        # Shown when the router itself only has an address inside another network.
        self.wgtShared = pnlJoin.add(
            Line("Nobody can reach this address", " ", button("playit.gg", lambda: go("https://playit.gg")))
        )
        self.wgtShared.setVisible(False)
        # Consoles have no field for an address. They only find what is in the game's own list.
        self.wgtConsoles = pnlJoin.add(
            Line("Xbox and PlayStation", "They find the server only in the community server list.")
        )
        self.wgtWall = WallLine(frmWindow)
        pnlJoin.add(self.wgtWall)
        self.add(pnlJoin)
        self.pnlName = HomeNameCard(frmWindow)
        self.add(self.pnlName)

        pnlStart = Form(self.objBridge, "Start options", "Used from the next start on.")
        self.lblKept = label("", "soft")
        pnlStart.add(self.lblKept)
        pnlStart.number("Game port", "", objLaunch, "intPort")
        pnlStart.switch(
            "Show in the community server list",
            "Anyone can find it, so set a server password under World settings.",
            objLaunch,
            "blnCommunity",
        )
        pnlStart.text(
            "Public address",
            "Only for the community list, and only when it shows the wrong one.",
            objLaunch,
            "strPublicIp",
            "Automatic",
        )
        pnlStart.number("Public port", "", objLaunch, "intPublicPort", strZero="Same as game")
        pnlStart.switch("Start the server when this app opens", "", objOptions, "blnStartWithApp")
        pnlStart.number("Shutdown timeout", "After this, it is ended.", objOptions, "intStopTimeout", "seconds")
        self.add(pnlStart)

        pnlExtra = Form(self.objBridge, "Advanced")
        if WINDOWS:
            pnlExtra.switch(
                "Show server window", "The Console page stays empty while this is on.", objLaunch, "blnShowConsole"
            )
        pnlExtra.switch("JSON logs", "", objLaunch, "blnJsonLog")
        pnlExtra.text("Extra start options", "Added to the end of the command.", objLaunch, "strExtra", blnWide=True)
        self.lblCommand = label("", "soft")
        self.lblCommand.setTextInteractionFlags(self.lblCommand.textInteractionFlags().TextSelectableByMouse)
        self.wgtCommand = pnlExtra.add(Line("Full command", "", self.lblCommand, blnStacked=True))
        self.btnCopy = button("Copy command", self._copy)
        pnlExtra.add_row(self.btnCopy, 1)
        self.txtSteam = pnlExtra.folder(
            "SteamCMD folder",
            "Valve's downloader.",
            objOptions.strSteamcmdFolder,
            self._steam,
        )
        self.txtSteam.setPlaceholderText(str(objEngine.objPaths.default_steamcmd))
        self.add(pnlExtra)
        self.pnlFiles = FileCheck(frmWindow)
        self.add(self.pnlFiles)
        self.finish()

    def shown(self) -> None:
        """The page is seen: checks the permissions, and which ways to run the server work here."""
        self.pnlFiles.look()
        self.wgtWays.look()
        self.pnlName.show_state()

    def refresh(self) -> None:
        """Shows the installed version, the address and the start command."""
        objLayout, objLaunch = self.objEngine.objLayout, self.objEngine.settings.objServer.objLaunch
        strBuild = objLayout.installed_build() if objLayout else ""
        self.lblBuild.setText(
            shown(f"Installed build {strBuild}." if strBuild else "Not installed yet, or Steam's record of it is missing.")
        )
        self.txtFolder.setText(self.objEngine.settings.objServer.strFolder)
        self.lblHome.setText(shown(f"{addresses.home() or '127.0.0.1'}:{objLaunch.intPort}"))
        objProcess = self.objEngine.objProcess
        blnKept = objProcess is not None and objProcess.blnKept
        self.lblKept.setVisible(blnKept)
        self.lblKept.setText(shown("Another program starts the server, so give it the same start options there."))
        self.wgtCommand.setVisible(not blnKept)
        self.btnCopy.setVisible(not blnKept)
        if self.objEngine.objProcess is not None and not blnKept:
            lstCommand = self.objEngine.objProcess.command(
                objLaunch, blnMapData=self.objEngine.objFeatures.is_on("world_map")
            )
            self.lblCommand.setText(subprocess.list2cmdline(lstCommand))
        self.wgtConsoles.setVisible(not objLaunch.blnCommunity)
        self.wgtWall.look(objLaunch.intPort)

    def _look(self) -> None:
        """Looks up the address for friends elsewhere, only when asked."""

        def show(strAddress: str) -> None:
            """Shows and copies the address."""
            strWords = f"{strAddress}:{self.objEngine.settings.objServer.objLaunch.intPort}"
            self.btnAway.setText(shown("Look up again"))
            QGuiApplication.clipboard().setText(strWords)
            self.frmWindow.say(f"Your internet address is {strWords}. It was copied.")

        def tell(enmWhy: routers.Why) -> None:
            """Says when nobody can reach it. The router may need a few seconds for its answer."""
            self.wgtShared.setVisible(enmWhy is not routers.Why.NOTHING)
            self.wgtShared.lblHelp.setText(shown(_UNREACHED.get(enmWhy, " ")))

        self.objBridge.run(addresses.internet, show)
        self.objBridge.run(lambda: routers.why(routers.outside()), tell)

    def _use(self, strFolder: str) -> None:
        """Uses another server folder."""
        if not ways.guess(Path(strFolder), self.objEngine.settings.objServer.objWay):
            self.frmWindow.say("There is no Palworld server in that folder.", "bad")
        elif self.objBridge.attempt(lambda: self.objEngine.use_server(Path(strFolder))):
            self.frmWindow.forget_pages("server")
        self.refresh()

    def _repair(self) -> None:
        """Lets Steam check and update every file, after asking."""
        blnRunning = self.frmWindow.objLatest.running
        strWords = "Players get a 1 minute warning, then the server stops and starts again. " if blnRunning else ""
        if Ask.sure(
            self.frmWindow,
            "Update or repair the server?",
            f"{strWords}Steam checks every file. Your worlds and settings are kept.",
            "Update",
        ):
            self.objBridge.attempt(lambda: self.objEngine.install_server(intSeconds=60 if blnRunning else 0))

    def _fill_files(self) -> None:
        """Fills the menu with the files that are there."""
        self.mnuFiles.clear()
        objLayout = self.objEngine.objLayout
        if objLayout is None:
            return
        pthConfig = objLayout.world_settings.parent
        lstLoaders = [objLayout.binaries / "ue4ss" / "UE4SS-settings.ini", objLayout.binaries / "UE4SS-settings.ini"]
        for pthLocation in (
            objLayout.world_settings,
            pthConfig / "Engine.ini",
            pthConfig / "GameUserSettings.ini",
            *lstLoaders,
        ):
            if pthLocation.is_file():
                self.mnuFiles.addAction(pthLocation.name, lambda pthLocation=pthLocation: self._open_file(pthLocation))
        if self.mnuFiles.isEmpty():
            self.mnuFiles.addAction(shown("None yet.")).setEnabled(False)

    def _open_file(self, pthLocation: Path) -> None:
        """Opens a settings file, with a warning when the server runs."""
        show_place(pthLocation)
        if self.frmWindow.objLatest.running:
            self.frmWindow.say("Close the server before you change this file, or it writes over your changes.", "warn")

    def _copy(self) -> None:
        """Copies the start command."""
        QGuiApplication.clipboard().setText(self.lblCommand.text())
        self.frmWindow.say("Command copied.")

    def _steam(self, strFolder: str) -> None:
        """Uses another folder for SteamCMD."""
        self.objEngine.settings.objServer.strSteamcmdFolder = strFolder
        self.objBridge.save_soon()


create = Server
