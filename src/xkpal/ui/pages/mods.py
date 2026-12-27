"""Mods on the server, and the community tools that go with them."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ...core import addons, mods
from ..forms import FeatureForm
from ..widgets import EDGE, Ask, Group, Line, Page, Picked, Switch, Table, button, label

if TYPE_CHECKING:
    from ..window import Window


class Tool(QWidget):
    """One community tool: what it is, who made it, and whether it is installed."""

    def __init__(self, frmPage: Mods, objAddon: addons.Addon) -> None:
        """One add-on with its license and its buttons."""
        super().__init__()
        self.frmPage, self.objAddon = frmPage, objAddon
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(*EDGE)
        layAcross.setSpacing(10)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        layWords.addWidget(label(objAddon.strName, "name"))
        layWords.addWidget(label(objAddon.strHelp, "soft"))
        self.lblState = label("", "soft")
        layWords.addWidget(self.lblState)
        layAcross.addLayout(layWords, 1)
        btnSite = button("Website", lambda: QDesktopServices.openUrl(QUrl(objAddon.strPage)), "link")
        btnSite.setAccessibleName(f"{objAddon.strName} website")
        self.btnRemove = button("Remove", self._remove)
        self.btnInstall = button("Install", self._install)
        for btnItem in (btnSite, self.btnRemove, self.btnInstall):
            layAcross.addWidget(btnItem)

    def refresh(self, blnIdle: bool) -> None:
        """Shows which version is installed."""
        objEngine = self.frmPage.objEngine
        strHave = objEngine.objAddons.version(self.objAddon, objEngine.objLayout)
        self.lblState.setText(
            f"License: {self.objAddon.strLicense}. " + (f"Version {strHave} is installed." if strHave else "Not installed.")
        )
        self.btnInstall.setText("Update" if strHave else "Install")
        self.btnInstall.setEnabled(blnIdle and objEngine.objLayout is not None)
        self.btnRemove.setVisible(bool(strHave))
        self.btnRemove.setEnabled(blnIdle)

    def _install(self) -> None:
        """Installs or updates the add-on, after asking."""
        blnRunning = self.objAddon is not addons.SAVE_TOOLS and self.frmPage.frmWindow.objLatest.running
        strNote = "The server restarts to load it. " if blnRunning else ""
        if Ask.sure(
            self.frmPage.frmWindow,
            f"Get {self.objAddon.strName}?",
            f"{strNote}It is downloaded from its authors' own GitHub page and checked before it is unpacked. "
            "It is not part of this app, so ask its authors for help with it.",
            "Get it",
        ):
            self.frmPage.objBridge.attempt(lambda: self.frmPage.objEngine.install_addon(self.objAddon))

    def _remove(self) -> None:
        """Takes the add-on out again, after asking."""
        if Ask.sure(
            self.frmPage.frmWindow,
            f"Remove {self.objAddon.strName}?",
            "Its own settings and logs stay.",
            "Remove",
            blnDanger=True,
        ):
            self.frmPage.objBridge.run(
                lambda: self.frmPage.objEngine.remove_addon(self.objAddon), lambda _: self.frmPage.again()
            )


class Mods(Page):
    """The page with add-ons and mods."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Mods and tools")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        pnlTools = Group("Community tools", "Made by other people, and installed only when you ask for them.")
        self.lstTools = [Tool(self, objAddon) for objAddon in addons.ALL]
        for wgtTool in self.lstTools:
            pnlTools.add(wgtTool)
        self.add(pnlTools)

        pnlForm = FeatureForm(self.objBridge, "mods", lambda _blnOn: self.again())
        self.chkAllowed = Switch("Load Workshop mods")
        self.chkAllowed.toggled.connect(self._allow)
        pnlForm.pnlInside.add(
            Line("Load Workshop mods", "Palworld's own switch for mods from the Steam Workshop.", self.chkAllowed)
        )
        self.tblList = Table(
            [
                ("Mod", lambda objMod: objMod.strName, lambda objMod: objMod.strName.lower()),
                ("Kind", lambda objMod: objMod.strKind, lambda objMod: objMod.strKind),
                ("Version", lambda objMod: objMod.strVersion, None),
                ("State", self._state, None),
            ],
            "No mods found.",
            strIcon="puzzle",
            intHeight=300,
            strName="Mods",
        )
        pnlForm.pnlInside.add(self.tblList)
        self.btnFlip = button("Turn on", self._flip)
        self.btnRemove = button("Remove", self._remove, "danger")
        pnlForm.pnlInside.add(
            Picked(
                self.tblList,
                "Choose a mod to turn it on or off, or to remove it.",
                self.btnFlip,
                button("Show in folder", self._show),
                self.btnRemove,
                lstAlways=[button("Add from a file", self._add)],
            ),
            blnJoined=True,
        )
        pnlForm.pnlInside.add(
            label(
                "Changes take effect at the next restart. Mods can break when Palworld updates, so make a backup first.",
                "soft",
            )
        )
        self.tblList.sigPicked.connect(self._picked)
        self.add(pnlForm)
        self.finish()
        self._varSeen: object = None

    @staticmethod
    def _state(objMod: mods.Mod) -> str:
        """Says in a word if a mod is on."""
        if not objMod.blnServerReady:
            return "Players only"
        return "On" if objMod.blnEnabled else "Off"

    def again(self) -> None:
        """Reads the mods again."""
        self._varSeen = None
        self.refresh()

    def refresh(self) -> None:
        """Brings the page up to date."""
        blnIdle = self.frmWindow.objLatest.objTask is None
        for wgtTool in self.lstTools:
            wgtTool.refresh(blnIdle)
        objLayout = self.objEngine.objLayout
        if not self.objEngine.settings.dicFeatures.get("mods") or objLayout is None:
            return
        self._picked()
        tupState = (objLayout, blnIdle)
        if tupState != self._varSeen:
            self._varSeen = tupState
            self.objBridge.run(lambda: (mods.list_mods(objLayout), mods.mods_allowed(objLayout)), self._fill)

    def _fill(self, tupFound: tuple[list[mods.Mod], bool]) -> None:
        """Shows the mods that were found."""
        self.tblList.fill(tupFound[0])
        self.chkAllowed.blockSignals(True)
        self.chkAllowed.setChecked(tupFound[1])
        self.chkAllowed.dblPlace = float(tupFound[1])
        self.chkAllowed.blockSignals(False)

    def _picked(self) -> None:
        """Lets only the buttons work that fit the chosen mod."""
        objMod = self.tblList.current
        self.btnFlip.setEnabled(objMod is not None and objMod.can_switch)
        self.btnFlip.setText("Turn off" if objMod is not None and objMod.blnEnabled else "Turn on")
        self.btnRemove.setEnabled(objMod is not None and objMod.strKind not in ("Mod loader", "Anti-cheat"))

    def _allow(self, blnOn: bool) -> None:
        """Turns the game's main switch for mods on or off."""
        self.objBridge.run(lambda: mods.set_mods_allowed(self.objEngine.objLayout, blnOn), lambda _: self.again())

    def _flip(self) -> None:
        """Turns the chosen mod on or off."""
        objMod = self.tblList.current
        self.objBridge.run(
            lambda: mods.set_enabled(self.objEngine.objLayout, objMod.strPackage, not objMod.blnEnabled),
            lambda _: self.again(),
        )

    def _show(self) -> None:
        """Opens the folder of the chosen mod."""
        pthPlace = self.tblList.current.pthLocation
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pthPlace if pthPlace.is_dir() else pthPlace.parent)))

    def _add(self) -> None:
        """Adds a mod from a file."""
        strPath, _ = QFileDialog.getOpenFileName(self.frmWindow, "Choose a mod", "", "Mods (*.zip *.pak)")
        if strPath:
            self.objBridge.run(
                lambda: mods.add_file(self.objEngine.objLayout, Path(strPath)),
                lambda strAdded: (
                    self.again(),
                    self.frmWindow.say(f"Added {', '.join(strAdded)}. It loads at the next restart.", "good"),
                ),
            )

    def _remove(self) -> None:
        """Deletes the chosen mod, after asking."""
        objMod = self.tblList.current
        if Ask.sure(
            self.frmWindow, f"Remove {objMod.strName}?", "Its files are deleted from the server.", "Remove", blnDanger=True
        ):
            self.objBridge.run(lambda: mods.remove(self.objEngine.objLayout, objMod), lambda _: self.again())


create = Mods
