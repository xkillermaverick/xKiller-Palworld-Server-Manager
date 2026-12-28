"""Shown in place of the dashboard until there is a server."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QFileDialog

from ...core import migrate, ways
from ...core.features import BY_ID
from ...core.language import shown
from ...core.layout import MAC, ServerLayout
from ...core.paths import program_folder
from ..found import FoundServers
from ..ways import WayPicker
from ..widgets import Banner, Card, Page, Section, button, label
from .distant import CONNECT_HELP, Connect

if TYPE_CHECKING:
    from ...core.finder import Findings
    from ..window import Window


PROGRAM = ServerLayout(Path()).launcher.name
MAC_HOST = (
    "Palworld has no server for the Mac. This Mac can look after one on another computer, or run the one for Linux in a "
    "container."
)


class Setup(Page):
    """The page for the very first start."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Set up your server", MAC_HOST if MAC else "")
        self.frmWindow = frmWindow
        self.objEngine = frmWindow.objEngine
        self.pthSteam: Path | None = None
        self.tupOld = migrate.find_old_settings(program_folder())
        self.wgtBanner = Banner()
        self.add(self.wgtBanner)
        if self.tupOld is not None:
            self.wgtBanner.show_for(
                f"Settings from the old version of this app were found in {self.tupOld[0]}.",
                ("Import", self._import),
            )

        self.lblStanding = label("", "soft")
        self.lblStanding.hide()
        self.add(self.lblStanding)
        self._add_local()
        wgtAway = Section("On another computer", CONNECT_HELP)
        wgtAway.add(Connect(frmWindow, self._connected))
        self.add(wgtAway)
        self._add_extras()
        self.add(label("Free for everyone who plays for fun. A business needs a license.", "soft"))
        self.finish()

    def _add_local(self) -> None:
        """The three ways to begin on this computer: found, chosen or new."""
        self.pnlFound = FoundServers(self.frmWindow, self._use, self._choose, self._know_steam)
        self.add(self.pnlFound)

        pnlFresh = Card("Install a new server", "About 5 GB. No Steam account needed.")
        self.btnWays = button("How it runs", self._show_ways)
        pnlFresh.add_row(button("Install", self._install, "primary"), self.btnWays, 1)
        self.lblWay = label("", "soft")
        pnlFresh.add(self.lblWay)
        self.lblSteam = label("", "soft")
        self.lblSteam.hide()
        pnlFresh.add(self.lblSteam)
        self.add(pnlFresh)
        self.wgtWays = WayPicker(self.frmWindow, self._say_way)
        self.wgtWays.setVisible(False)
        self.add(self.wgtWays)
        self._say_way()

    def _add_extras(self) -> None:
        """What is turned on together with the server: the usual helpers, and the app's website, the clan's, or both."""
        dicOn = self.objEngine.settings.dicFeatures
        pnlExtras = Card("Also turn on")
        self.dicExtras = {strName: QCheckBox(shown(BY_ID[strName].strTitle)) for strName in ("backups", "crash_restart")}
        for chkBox in self.dicExtras.values():
            chkBox.setChecked(True)
        self.chkOwn = QCheckBox(shown("Your website"))
        self.chkOwn.setToolTip(shown("Only this computer can open it until you let others in."))
        self.chkOwn.setChecked(dicOn.get("site", True))
        self.chkClan = QCheckBox("xkillerclan.com")
        self.chkClan.setChecked(dicOn.get("remote", False))
        for chkBox in (*self.dicExtras.values(), self.chkOwn, self.chkClan):
            pnlExtras.add(chkBox)
        self.add(pnlExtras)

    def _turn_on_website(self) -> None:
        """Turns on the websites that were checked. A new one is only open for this computer."""
        objSettings = self.objEngine.settings
        if self.chkOwn.isChecked() and "site" not in objSettings.dicFeatures:
            # Nothing leaves the computer, so encryption would only make the browser warn.
            objSettings.objSite.strReach, objSettings.objSite.blnSecure = "here", False
        objSettings.dicFeatures["site"] = self.chkOwn.isChecked()
        self.objEngine.save_settings()

    def _connected(self) -> None:
        """A server on another computer was chosen."""
        self._turn_on_website()
        self._choose_first_page()

    def _choose_first_page(self) -> None:
        """The clan's website needs an account first, so the page that asks for it comes before all others."""
        if self.chkClan.isChecked() and not self.objEngine.settings.dicFeatures.get("remote"):
            self.frmWindow.strCurrent = "remote:remote"

    def _show_ways(self) -> None:
        """Opens the choices, which most people never need."""
        self.btnWays.hide()
        self.wgtWays.show()
        self.wgtWays.look()

    def _say_way(self) -> None:
        """Says how a new server will run, when that is not the usual way."""
        objWay = self.objEngine.settings.objServer.objWay
        strTitle = next((objItem.strTitle for objItem in ways.WAYS if objItem.strId == objWay.strWay), "")
        if not ways.can_host(objWay):
            self.lblWay.setText(shown("On a Mac, choose how it runs first."))
        else:
            self.lblWay.setText(shown(f"It will run this way: {strTitle.lower()}."))
        self.lblWay.setVisible(objWay.strWay != "direct" or not ways.can_host(objWay))

    def _know_steam(self, objFindings: Findings) -> None:
        """Uses a SteamCMD that is already here, unless this app has its own or the user chose one."""
        self.pthSteam = None
        objServer = self.objEngine.settings.objServer
        if objFindings.lstSteamCmd and not objServer.strSteamcmdFolder and not self.objEngine.steamcmd.installed:
            self.pthSteam = objFindings.lstSteamCmd[0]
        self.lblSteam.setText(shown(f"Uses the SteamCMD in {self.pthSteam}." if self.pthSteam else ""))
        self.lblSteam.setVisible(self.pthSteam is not None)

    def _choose(self) -> None:
        """Asks for the folder of a server."""
        strFolder = QFileDialog.getExistingDirectory(self.frmWindow, shown(f"Choose the folder with {PROGRAM} in it"))
        if strFolder:
            self._use(Path(strFolder))

    def _use(self, pthFolder: Path) -> None:
        """Uses a folder, and also understands the folder one or more levels up."""
        for pthPlace in (pthFolder, pthFolder / "PalServer", pthFolder / "steamapps" / "common" / "PalServer"):
            if ways.guess(pthPlace, self.objEngine.settings.objServer.objWay):
                break
        else:
            self.frmWindow.say(f"There is no Palworld server in that folder. Choose the one with {PROGRAM} in it.", "bad")
            return
        if self.frmWindow.objBridge.attempt(lambda: self.objEngine.use_server(pthPlace)):
            self._finish()

    def _install(self) -> None:
        """Asks for an empty folder and installs a new server in it."""
        if not ways.can_host(self.objEngine.settings.objServer.objWay):
            self._show_ways()
            self.frmWindow.say("On a Mac the server needs a container. Choose that first.")
            return
        strFolder = QFileDialog.getExistingDirectory(self.frmWindow, shown("Choose where to install the server"))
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
        if self.pthSteam is not None:
            self.objEngine.settings.objServer.strSteamcmdFolder = str(self.pthSteam)
            self.objEngine.save_settings()
        self.pnlFound.stop()
        if self.frmWindow.objBridge.attempt(lambda: self.objEngine.install_server(pthTarget)):
            self.frmWindow.say(f"Installing in {pthTarget}. Progress is shown at the top.")

    def _turn_on(self) -> None:
        """Turns on the features that were checked."""
        self.objEngine.settings.dicFeatures.update(
            {strName: chkBox.isChecked() for strName, chkBox in self.dicExtras.items()}
        )
        self._turn_on_website()

    def _finish(self) -> None:
        """Opens the first page."""
        self.pnlFound.stop()
        self._turn_on()
        self._choose_first_page()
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
        self.frmWindow.say(f"Imported: {', '.join(lstDone)}." if lstDone else "There was nothing to import.", "good")
        self.frmWindow.reload()

    def refresh(self) -> None:
        """Opens the first page once there is a server."""
        self.lblStanding.setText(shown(self.objEngine.objUsage.standing))
        self.lblStanding.setVisible(bool(self.lblStanding.text()))
        if not self.frmWindow.needs_setup and self.frmWindow.objLatest.objTask is None:
            self._choose_first_page()
            self.frmWindow.reload()


create = Setup
