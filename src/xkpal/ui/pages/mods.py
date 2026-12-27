"""Mods on the server, mods to be found on websites, and the community tools that go with them."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ...core import addons, mods
from ...core.language import Name, shown
from ...core.modstore.goods import ModFile
from ...core.modstore.placing import schema_folder, script_folder
from ...core.modstore.shown import Shown
from ..findmods import MOD_FILES, Arriving, FindMods, get_file
from ..forms import FeatureForm
from ..widgets import EDGE, Ask, Group, Line, Page, Pane, Panes, Picked, Switch, Table, Tabs, button, label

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
        btnSite.setAccessibleName(shown(f"{objAddon.strName} website"))
        self.btnRemove = button("Remove", self._remove)
        self.btnInstall = button("Install", self._install)
        for btnItem in (btnSite, self.btnRemove, self.btnInstall):
            layAcross.addWidget(btnItem)

    def refresh(self, blnIdle: bool) -> None:
        """Shows which version is installed."""
        objEngine = self.frmPage.objEngine
        strHave = objEngine.objAddons.version(self.objAddon, objEngine.objLayout)
        strState = f"Version {strHave} is installed." if strHave else "Not installed."
        if not strHave and self._by_hand():
            strState = "It is on the server already, but this app did not install it, so it cannot tell the version."
        self.lblState.setText(shown(f"License: {self.objAddon.strLicense}. {strState}"))
        self.btnInstall.setText(shown("Update" if strHave else "Install"))
        blnReady = blnIdle and objEngine.objLayout is not None
        if self.objAddon is addons.PALSCHEMA and blnReady and script_folder(objEngine.objLayout) is None:
            blnReady = False
            self.lblState.setText(shown(f"{self.lblState.text()} Install UE4SS first."))
        self.btnInstall.setEnabled(blnReady)
        self.btnRemove.setVisible(bool(strHave))
        self.btnRemove.setEnabled(blnIdle)

    def _by_hand(self) -> bool:
        """Says if somebody put this loader there without this app."""
        objLayout = self.frmPage.objEngine.objLayout
        if objLayout is None or self.objAddon not in (addons.UE4SS, addons.PALSCHEMA):
            return False
        return (script_folder if self.objAddon is addons.UE4SS else schema_folder)(objLayout) is not None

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
            self.frmPage.objBridge.attempt(lambda: self.frmPage.objEngine.remove_addon(self.objAddon))


TABS = ("Installed", "Find mods", "Community tools")


class Mods(Page):
    """The page with mods and add-ons."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Mods and tools")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._varSeen: object = None
        self._dicNewer: dict[str, ModFile] = {}
        self.wgtTabs = Tabs(TABS)
        self.add(self.wgtTabs)
        self.wgtArriving = Arriving(frmWindow)
        self.add(self.wgtArriving)
        self.add(Panes(self.wgtTabs, (self._installed, self._find, self._tools)))
        self.wgtTabs.sigChosen.connect(lambda _intIndex: self.again())
        self.objBridge.sigMods.connect(self.again)
        self.finish()

    # The tabs

    def _installed(self, wgtPane: Pane) -> None:
        """What is on the server now."""
        pnlForm = FeatureForm(self.objBridge, "mods", lambda _blnOn: self.again())
        self.tblList = Table(
            [
                ("Mod", lambda objShown: Name(objShown.strName), lambda objShown: objShown.strName.lower()),
                ("Kind", lambda objShown: objShown.strKind, lambda objShown: objShown.strKind),
                ("Source", lambda objShown: objShown.strFrom, lambda objShown: objShown.strFrom),
                ("Version", self._version, None),
                ("State", self._state, None),
            ],
            "No mods yet. Look for some under Find mods, or add one from a file.",
            strIcon="puzzle",
            intHeight=460,
            strName="Mods",
        )
        pnlForm.pnlInside.add(self.tblList)
        self.btnUpdate = button("Update", self._update, "primary")
        self.btnFlip = button("Turn on", self._flip)
        self.btnBefore = button("Go back", self._go_back)
        self.btnRemove = button("Remove", self._remove, "danger")
        pnlForm.pnlInside.add(
            Picked(
                self.tblList,
                "Choose a mod to turn it on or off, or to remove it.",
                self.btnUpdate,
                self.btnFlip,
                self.btnBefore,
                button("Show in folder", self._show),
                self.btnRemove,
                lstAlways=[button("Add from a file", self._add)],
            ),
            blnJoined=True,
        )
        self.tblList.sigPicked.connect(self._picked)
        self.chkAllowed = Switch("Load Workshop mods")
        self.chkAllowed.toggled.connect(self._allow)
        pnlForm.pnlInside.add(
            Line("Load Workshop mods", "Palworld's own switch for mods from the Steam Workshop.", self.chkAllowed)
        )
        pnlForm.pnlInside.add(
            label(
                "Changes count from the next restart. Mods can break when Palworld updates, so make a backup first.", "soft"
            )
        )
        wgtPane.layColumn.addWidget(pnlForm)

    def _find(self, wgtPane: Pane) -> None:
        """What is on the websites."""
        self.wgtFind = FindMods(self.frmWindow)
        wgtPane.layColumn.addWidget(self.wgtFind)

    def _tools(self, wgtPane: Pane) -> None:
        """What other people made to go with a server."""
        pnlTools = Group("", "Made by other people, and installed only when you ask for them.")
        self.lstTools = [Tool(self, objAddon) for objAddon in addons.ALL]
        for wgtTool in self.lstTools:
            pnlTools.add(wgtTool)
        wgtPane.layColumn.addWidget(pnlTools)

    def show_detail(self, strName: str) -> None:
        """Opens the tab that a search result or another page asked for."""
        if strName in (*TABS, "Mods"):
            self.wgtTabs.pick(TABS.index(strName) if strName in TABS else 0)
        elif strName in [objAddon.strName for objAddon in addons.ALL]:
            self.wgtTabs.pick(2)
        super().show_detail(strName)

    # What is installed

    def _version(self, objShown: Shown) -> str:
        """The version, and the newer one when there is one."""
        objFile = self._newer(objShown)
        if objFile is None:
            return objShown.strVersion
        strNew = f"{objFile.strVersion} is out" if objFile.strVersion else "a newer one is out"
        return f"{objShown.strVersion}, {strNew}" if objShown.strVersion else strNew.capitalize()

    @staticmethod
    def _state(objShown: Shown) -> str:
        """Says in a word if a mod is on."""
        if not objShown.for_server:
            return "Players only"
        return "On" if objShown.on else "Off"

    def _newer(self, objShown: Shown) -> ModFile | None:
        """The newer file for a mod, when a website has one."""
        return self._dicNewer.get(objShown.objKept.strId) if objShown.objKept is not None else None

    def again(self) -> None:
        """Reads the mods again."""
        self._varSeen = None
        self.refresh()

    def shown(self) -> None:
        """The page came on screen, and a file may have arrived meanwhile."""
        self.wgtArriving.look()
        self.again()

    def refresh(self) -> None:
        """Brings the open tab up to date."""
        blnIdle = self.frmWindow.objLatest.objTask is None
        if self.wgtTabs.current == 1:
            self.wgtFind.refresh()
            return
        if self.wgtTabs.current == 2:
            for wgtTool in self.lstTools:
                wgtTool.refresh(blnIdle)
            return
        objLayout = self.objEngine.objLayout
        if not self.objEngine.objFeatures.is_on("mods") or objLayout is None:
            return
        self._picked()
        tupState = (objLayout, blnIdle)
        if tupState != self._varSeen:
            self._varSeen = tupState
            objPart = self.objEngine.objFeatures.get("mod_store")

            def work() -> tuple[list[Shown], bool, dict[str, ModFile]]:
                """Runs away from the window."""
                lstNewer = objPart.newer() if objPart is not None else []
                dicNewer = {objKept.strId: objFile for objKept, objFile in lstNewer}
                return self.objEngine.shown_mods(), mods.mods_allowed(objLayout), dicNewer

            self.objBridge.run(work, self._fill)

    def _fill(self, tupFound: tuple[list[Shown], bool, dict[str, ModFile]]) -> None:
        """Shows the mods that were found."""
        lstShown, blnAllowed, self._dicNewer = tupFound
        self.tblList.fill(lstShown)
        self.chkAllowed.blockSignals(True)
        self.chkAllowed.setChecked(blnAllowed)
        self.chkAllowed.dblPlace = float(blnAllowed)
        self.chkAllowed.blockSignals(False)
        self._picked()

    def _picked(self) -> None:
        """Lets only the buttons work that fit the chosen mod."""
        objShown = self.tblList.current
        if objShown is None:
            return
        blnIdle = self.frmWindow.objLatest.objTask is None
        objFile, objKept = self._newer(objShown), objShown.objKept
        self.btnUpdate.setVisible(objFile is not None)
        self.btnUpdate.setEnabled(blnIdle)
        self.btnFlip.setVisible(objShown.can_switch)
        self.btnFlip.setText(shown("Turn off" if objShown.on else "Turn on"))
        dicBefore = objKept.dicBefore if objKept is not None else {}
        self.btnBefore.setVisible(bool(dicBefore))
        self.btnBefore.setText(shown(f"Go back to {dicBefore.get('version')}" if dicBefore.get("version") else "Go back"))
        self.btnBefore.setEnabled(blnIdle)
        self.btnRemove.setVisible(objShown.can_switch)

    def _allow(self, blnOn: bool) -> None:
        """Turns the game's main switch for mods on or off."""
        self.objBridge.run(lambda: mods.set_mods_allowed(self.objEngine.objLayout, blnOn), lambda _: self.again())

    def _update(self) -> None:
        """Gets the newer version of the chosen mod."""
        objShown, objPart = self.tblList.current, self.objEngine.objFeatures.get("mod_store")
        objFile = self._newer(objShown)
        if objPart is None or objFile is None:
            return
        objFound = objPart.as_found(objShown.objKept)
        if objFile.strId:
            get_file(self.frmWindow, objPart, objFound, objFile, objShown.objKept)
        else:
            # Several files are newer, so a person has to choose which one takes its place.
            self.wgtTabs.pick(1)
            self.wgtFind.open_mod(objFound)

    def _flip(self) -> None:
        """Turns the chosen mod on or off."""
        objShown = self.tblList.current
        self.objBridge.run(
            lambda: self.objEngine.switch_mod(objShown, not objShown.on), lambda _: self.again(), fncEnded=self.again
        )

    def _go_back(self) -> None:
        """Puts the version from before the last update back, after asking."""
        objKept = self.tblList.current.objKept
        strRestart = "The server restarts to load it. " if self.frmWindow.objLatest.running else ""
        if Ask.sure(
            self.frmWindow,
            f"Go back to the older {objKept.strName}?",
            f"{strRestart}Settings files you changed yourself stay as they are.",
            "Go back",
        ):
            self.objBridge.attempt(lambda: self.objEngine.undo_mod(objKept))

    def _show(self) -> None:
        """Opens the folder of the chosen mod."""
        pthPlace = self.tblList.current.tupMods[0].pthLocation
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pthPlace if pthPlace.is_dir() else pthPlace.parent)))

    def _add(self) -> None:
        """Adds a mod from a file."""
        strPath, _ = QFileDialog.getOpenFileName(self.frmWindow, shown("Choose a mod"), "", MOD_FILES)
        if strPath:
            self.objBridge.run(
                lambda: self.objEngine.add_mod(Path(strPath)),
                lambda strSaid: (self.again(), self.frmWindow.say(strSaid, "good")),
            )

    def _remove(self) -> None:
        """Deletes the chosen mod, after asking."""
        objShown = self.tblList.current
        if Ask.sure(
            self.frmWindow, f"Remove {objShown.strName}?", "Its files are deleted from the server.", "Remove", blnDanger=True
        ):
            self.objBridge.run(lambda: self.objEngine.remove_mod(objShown.tupMods[0]), lambda _: self.again())


create = Mods
