"""Backups to go back to, and the worlds on this server."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from ...core import addons, backup, saves, text
from ...core.language import shown
from ..forms import Form
from ..widgets import Ask, Card, Page, Picked, Section, Table, button, label

if TYPE_CHECKING:
    from ..window import Window


class Backups(Page):
    """The page with the backups and the worlds."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Backups and worlds")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        objEngine = self.objEngine
        self.btnMake = button("Back up now", lambda: self.objBridge.attempt(objEngine.back_up), "primary")
        self.layTop.addWidget(self.btnMake)

        wgtKept = Section("Backups")
        self.lblTotal = label("", "soft")
        wgtKept.add(self.lblTotal)
        self.tblList = Table(
            [
                ("Made", lambda objBackup: text.when(objBackup.dblMadeAt), lambda objBackup: objBackup.dblMadeAt),
                ("Why", lambda objBackup: objBackup.label, lambda objBackup: objBackup.label),
                ("Size", lambda objBackup: text.size(objBackup.intSize), lambda objBackup: objBackup.intSize),
            ],
            "No backups yet. Make one now, or turn on scheduled backups under Automation.",
            strIcon="archive",
            intHeight=360,
            strName="Backups",
        )
        wgtKept.add(self.tblList)
        self.btnBack = button("Restore", self._restore, "primary")
        wgtKept.layOuter.addSpacing(6)
        wgtKept.add(
            Picked(
                self.tblList,
                "Choose a backup to restore, check or delete it.",
                self.btnBack,
                button("Check", self._check),
                button("Delete", self._delete, "danger"),
                lstAlways=[button("Open folder", lambda: self._open(objEngine.backup_folder))],
            )
        )
        self.add(wgtKept)

        pnlPlaces = Form(self.objBridge, "Where backups go")
        pnlPlaces.folder(
            "Folder",
            "Moving to another folder leaves the old backups where they are.",
            str(objEngine.backup_folder),
            self._move,
        )
        objOptions = objEngine.settings.objBackup
        self.txtSecond = pnlPlaces.folder(
            "Second copy",
            "Every backup is also copied here, so one broken disk cannot take both.",
            objOptions.strCopyTo,
            self._copy_to,
        )
        self.txtSecond.setPlaceholderText(shown("Not used"))
        self.btnForget = button("Stop making a second copy", lambda: self._copy_to(""))
        pnlPlaces.add_row(self.btnForget, 1)
        self.add(pnlPlaces)

        wgtWorlds = Section("Worlds", "The world in use is backed up before another one is loaded.")
        self.tblWorlds = Table(
            [
                (
                    "World",
                    lambda objWorld: f"{objWorld.strId[:8]} (in use)" if objWorld.blnActive else objWorld.strId[:8],
                    lambda objWorld: objWorld.strId,
                ),
                ("Players", lambda objWorld: objWorld.intPlayers, lambda objWorld: objWorld.intPlayers),
                ("Size", lambda objWorld: text.size(objWorld.intSize), lambda objWorld: objWorld.intSize),
                ("Last saved", lambda objWorld: text.when(objWorld.dblSavedAt), lambda objWorld: objWorld.dblSavedAt),
            ],
            "No worlds yet. The server makes one the first time it runs.",
            strIcon="globe",
            intHeight=240,
            strName="Worlds",
        )
        wgtWorlds.add(self.tblWorlds)
        self.btnLoad = button("Use this world", self._load)
        wgtWorlds.layOuter.addSpacing(6)
        wgtWorlds.add(
            Picked(
                self.tblWorlds,
                "Choose a world to use it or open its folder.",
                self.btnLoad,
                button("Open its folder", lambda: self._open(self.tblWorlds.current.pthFolder)),
                lstAlways=[button("Add a world", self._add)],
            )
        )
        self.tblWorlds.sigPicked.connect(self._picked)
        self.add(wgtWorlds)

        pnlEdit = Card(
            "Edit a saved world",
            "PalworldSaveTools can change players, Pals, guilds and bases. The app stops the server, makes a backup, "
            "and keeps the server off until you close the editor.",
        )
        self.lblWhere = label("", "soft")
        pnlEdit.add(self.lblWhere)
        self.btnEdit = button("", self._edit)
        pnlEdit.add_row(self.btnEdit, 1)
        self.add(pnlEdit)
        self.finish()
        self._blnListing = False
        self._varSeen: object = None

    # Showing

    def refresh(self) -> None:
        """Brings the page up to date. The folders are read beside the window, so that it stays quick."""
        objEngine = self.objEngine
        objNow = self.frmWindow.objLatest
        blnIdle = objNow.objTask is None
        self.btnMake.setEnabled(blnIdle and objEngine.objLayout is not None)
        blnReady = bool(objEngine.objAddons.version(addons.SAVE_TOOLS, objEngine.objLayout))
        self.btnEdit.setText(
            shown(
                "Stop the server and edit"
                if objNow.running
                else "Open the editor"
                if blnReady
                else "Install PalworldSaveTools"
            )
        )
        if objNow.running and not blnReady:
            self.btnEdit.setText(shown("Install PalworldSaveTools"))
        self.btnEdit.setEnabled(blnIdle and objEngine.objLayout is not None)
        self.btnForget.parentWidget().setVisible(bool(objEngine.settings.objBackup.strCopyTo))
        self._picked()
        tupState = (objEngine.backup_folder, objEngine.objLayout, blnIdle, tuple(objEngine.objHistory.recent(1)))
        if tupState != self._varSeen and not self._blnListing:
            self._varSeen, self._blnListing = tupState, True
            objLayout = objEngine.objLayout
            self.objBridge.run(
                lambda: (backup.list_backups(objEngine.backup_folder), saves.list_worlds(objLayout) if objLayout else []),
                self._fill,
            )

    def _fill(self, tupFound: tuple[list, list]) -> None:
        """Shows the backups and worlds that were found."""
        self._blnListing = False
        lstMade, lstWorlds = tupFound
        self.tblList.fill(lstMade)
        self.tblWorlds.fill(lstWorlds)
        self.lblTotal.setText(
            shown(
                f"{text.count(len(lstMade), 'backup')}, {text.size(sum(varItem.intSize for varItem in lstMade))} in total"
                if lstMade
                else ""
            )
        )
        self.lblTotal.setVisible(bool(lstMade))
        objActive = next((objWorld for objWorld in lstWorlds if objWorld.blnActive), None)
        self.lblWhere.setText(
            shown(f"When the editor asks for a file, choose {objActive.pthFolder / 'Level.sav'}" if objActive else "")
        )
        self.lblWhere.setVisible(objActive is not None)

    def _picked(self) -> None:
        """Lets only the buttons work that fit what is chosen."""
        blnIdle = self.frmWindow.objLatest.objTask is None
        self.btnBack.setEnabled(blnIdle)
        objWorld = self.tblWorlds.current
        self.btnLoad.setEnabled(objWorld is not None and not objWorld.blnActive and blnIdle)

    def _open(self, pthFolder: Path) -> None:
        """Opens a folder in the file manager."""
        pthFolder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pthFolder)))

    # Doing

    def _restore(self) -> None:
        """Puts the chosen backup back, after asking."""
        varItem = self.tblList.current
        strRunning = "The server restarts, and everyone is disconnected. " if self.frmWindow.objLatest.running else ""
        if Ask.sure(
            self.frmWindow,
            f"Go back to {text.when(varItem.dblMadeAt)}?",
            f"{strRunning}Your world as it is now is backed up first, so you can undo this.",
            "Restore",
        ):
            self.objBridge.attempt(lambda: self.objEngine.restore(varItem))

    def _check(self) -> None:
        """Checks if the chosen backup is complete."""
        varItem = self.tblList.current

        def show(strProblem: str) -> None:
            """Says how the check ended."""
            self.frmWindow.say(
                strProblem or f"The backup from {text.when(varItem.dblMadeAt)} is complete.", "bad" if strProblem else "good"
            )

        self.objBridge.run(lambda: backup.check(varItem.pthLocation), show)

    def _delete(self) -> None:
        """Deletes the chosen backup, after asking."""
        varItem = self.tblList.current
        if Ask.sure(
            self.frmWindow,
            f"Delete the backup from {text.when(varItem.dblMadeAt)}?",
            "This cannot be undone.",
            "Delete",
            blnDanger=True,
        ):
            self.objBridge.run(lambda: backup.remove(varItem.pthLocation), lambda _: self._again())

    def _again(self) -> None:
        """Reads the folders again."""
        self._varSeen = None
        self.refresh()

    def _move(self, strFolder: str) -> None:
        """Uses another folder for backups."""
        self.objEngine.settings.objBackup.strFolder = strFolder
        self.objBridge.save_soon()
        self._again()

    def _copy_to(self, strFolder: str) -> None:
        """Uses a second folder for a copy of every backup."""
        self.objEngine.settings.objBackup.strCopyTo = strFolder
        self.txtSecond.setText(strFolder)
        self.objBridge.save_soon()
        self.refresh()

    def _load(self) -> None:
        """Lets the server load the chosen world, after asking."""
        objWorld = self.tblWorlds.current
        strRunning = "The server restarts, and everyone is disconnected. " if self.frmWindow.objLatest.running else ""
        if Ask.sure(self.frmWindow, "Use this world?", f"{strRunning}The world in use now is kept.", "Use this world"):
            self.objBridge.attempt(lambda: self.objEngine.switch_world(objWorld.strId))

    def _add(self) -> None:
        """Copies a world from somewhere else and uses it."""
        strPath = QFileDialog.getExistingDirectory(self.frmWindow, shown("Choose the world folder with Level.sav in it"))
        if strPath and Ask.sure(
            self.frmWindow,
            "Add this world and use it?",
            "It is copied, so the original is not touched. If it is from a co-op game, use World tools instead. They keep "
            "the character of the player who hosted it.",
            "Add world",
        ):
            self.objBridge.attempt(lambda: self.objEngine.import_world(Path(strPath)))

    def _edit(self) -> None:
        """Opens the save editor, or the page to install it."""
        objEngine = self.objEngine
        if not objEngine.objAddons.version(addons.SAVE_TOOLS, objEngine.objLayout):
            self.frmWindow.open("mods")
            return
        if self.frmWindow.objLatest.running and not Ask.sure(
            self.frmWindow, "Stop the server to edit its world?", "Players get a 1 minute warning.", "Stop and edit"
        ):
            return
        self.objBridge.attempt(lambda: objEngine.edit_world(60 if self.frmWindow.objLatest.running else 0))


create = Backups
