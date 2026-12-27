"""Shown in place of the dashboard until there is a server."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QFileDialog

from ...core import migrate
from ...core.features import BY_ID
from ...core.layout import CAN_HOST, ServerLayout, find_installed_servers
from ...core.paths import program_folder
from ..widgets import Banner, Card, Group, Page, Section, button, label
from .distant import CONNECT_HELP, Connect

if TYPE_CHECKING:
    from ..window import Window


PROGRAM = ServerLayout(Path()).launcher.name
HOST = "Use a server you already have, or let the app download a new one from Steam."
MAC_ONLY = (
    "Palworld's server runs on Windows and Linux only. From this Mac you can look after one that runs on another computer."
)


class Setup(Page):
    """The page for the very first start."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Set up your server", HOST if CAN_HOST else MAC_ONLY)
        self.frmWindow = frmWindow
        self.objEngine = frmWindow.objEngine
        self.tupOld = migrate.find_old_settings(program_folder())
        self.wgtBanner = Banner()
        self.add(self.wgtBanner)
        if self.tupOld is not None:
            self.wgtBanner.show_for(
                f"Settings from the old version of this app were found in {self.tupOld[0]}.",
                ("Bring them over", self._import),
            )

        if CAN_HOST:
            self._add_local()
        wgtAway = Section("Use a server on another computer", CONNECT_HELP)
        wgtAway.add(Connect(frmWindow))
        self.add(wgtAway)
        self.finish()

    def _add_local(self) -> None:
        """The three ways to begin on this computer: found, chosen or new."""
        pnlExtras = Card("Turn on while you are here", "Both can be changed later under Automation.")
        self.dicExtras: dict[str, QCheckBox] = {}
        for strFeatureId in ("backups", "crash_restart"):
            objFeature = BY_ID[strFeatureId]
            chkBox = QCheckBox(f"{objFeature.strTitle}. {objFeature.strHelp}")
            chkBox.setChecked(True)
            self.dicExtras[strFeatureId] = chkBox
            pnlExtras.add(chkBox)

        self.pnlFound = Group("Use a server on this computer")
        self.wgtPlaces = self.pnlFound.add(label("Looking for servers.", "soft"))
        self.add(self.pnlFound)

        pnlFresh = Card(
            "Install a new server",
            "Needs about 5 GB. The app downloads Valve's SteamCMD and then the free Palworld server. No Steam account is needed.",
        )
        pnlFresh.add_row(button("Choose where to install", self._install, "primary"), 1)
        self.add(pnlFresh)
        self.add(pnlExtras)
        self.frmWindow.objBridge.run(find_installed_servers, self._show_found)

    def _show_found(self, lstFolders: list[Path]) -> None:
        """Shows the servers that were found in Steam."""
        self.wgtPlaces.setText("" if lstFolders else "None was found in your Steam libraries.")
        self.wgtPlaces.setVisible(not lstFolders)
        for pthFolder in lstFolders:
            lblWords = label(str(pthFolder))
            layLine = self.pnlFound.add_row(
                lblWords,
                button("Use this server", lambda pthFolder=pthFolder: self._use(pthFolder), "primary"),
                blnJoined=False,
            )
            layLine.setStretch(0, 1)
        self.pnlFound.add_row(button("Choose a folder", self._choose), 1, blnJoined=False)

    def _choose(self) -> None:
        """Asks for the folder of a server."""
        strFolder = QFileDialog.getExistingDirectory(self.frmWindow, f"Choose the folder with {PROGRAM} in it")
        if strFolder:
            self._use(Path(strFolder))

    def _use(self, pthFolder: Path) -> None:
        """Uses a folder, and also understands the folder one or more levels up."""
        for pthPlace in (pthFolder, pthFolder / "PalServer", pthFolder / "steamapps" / "common" / "PalServer"):
            if ServerLayout(pthPlace).installed:
                break
        else:
            self.frmWindow.say(f"There is no Palworld server in that folder. Choose the one with {PROGRAM} in it.", "bad")
            return
        if self.frmWindow.objBridge.attempt(lambda: self.objEngine.use_server(pthPlace)):
            self._finish()

    def _install(self) -> None:
        """Asks for an empty folder and installs a new server in it."""
        strFolder = QFileDialog.getExistingDirectory(self.frmWindow, "Choose where to install the server")
        if not strFolder:
            return
        pthTarget = Path(strFolder)
        try:
            if any(pthTarget.iterdir()):
                pthTarget = pthTarget / "PalServer"
        except OSError as excError:
            self.frmWindow.say(f"That folder cannot be used: {excError.strerror}", "bad")
            return
        self._turn_on()
        if self.frmWindow.objBridge.attempt(lambda: self.objEngine.install_server(pthTarget)):
            self.frmWindow.say(f"Installing in {pthTarget}. Progress is shown at the top.")

    def _turn_on(self) -> None:
        """Turns on the features that were checked."""
        self.objEngine.settings.dicFeatures.update(
            {strName: chkBox.isChecked() for strName, chkBox in self.dicExtras.items()}
        )
        self.objEngine.save_settings()

    def _finish(self) -> None:
        """Opens the first page."""
        self._turn_on()
        self.frmWindow.reload()

    def _import(self) -> None:
        """Takes over the settings of version 1."""
        assert self.tupOld is not None
        lstDone = migrate.apply_old_settings(self.tupOld[1], self.objEngine.settings, self.objEngine.objSecrets)
        strFolder = self.objEngine.settings.objServer.strFolder
        if strFolder and ServerLayout(Path(strFolder)).installed:
            self.objEngine.use_server(Path(strFolder))
        self.objEngine.save_settings()
        self.wgtBanner.hide()
        self.frmWindow.say(
            f"Brought over: {', '.join(lstDone)}." if lstDone else "There was nothing in them to bring over.", "good"
        )
        self.frmWindow.reload()

    def refresh(self) -> None:
        """Opens the first page once there is a server."""
        if not self.frmWindow.needs_setup and self.frmWindow.objLatest.objTask is None:
            self.frmWindow.reload()


create = Setup
