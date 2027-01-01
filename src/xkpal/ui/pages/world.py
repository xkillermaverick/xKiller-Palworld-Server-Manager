"""Every world setting, in plain words. Nothing changes until it is saved."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QMenu

from ...core import catalog, doctor, ini, presets, saves, text
from ...core.catalog import Setting
from ...core.language import shown
from ...core.text import count
from ..settings_page import SettingsPage
from ..widgets import Ask, Banner, Line, Switch, button, label

if TYPE_CHECKING:
    from ..window import Window


class World(SettingsPage):
    """The page with every setting of the game."""

    MYSTERY = "Pocketpair does not explain this one."

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__(
            frmWindow, "World settings", "Changes to a running server take effect at its next restart.", catalog.GROUPS
        )
        btnFileButton = button("Copy and paste")
        mnuFileMenu = QMenu(btnFileButton)
        mnuFileMenu.addAction(shown("Paste settings"), self._paste)
        mnuFileMenu.addSeparator()
        mnuFileMenu.addAction(shown("Copy file"), lambda: self._copy(blnPrivate=True))
        mnuFileMenu.addAction(shown("Copy without passwords"), lambda: self._copy(blnPrivate=False))
        mnuFileMenu.addAction(shown("Save a copy"), self._write)
        btnFileButton.setMenu(mnuFileMenu)
        self.layTop.addWidget(btnFileButton)
        btnMenuButton = button("Presets")
        self.mnuChoices = QMenu(btnMenuButton)
        self.mnuChoices.aboutToShow.connect(self._fill_menu)
        btnMenuButton.setMenu(self.mnuChoices)
        self.layTop.addWidget(btnMenuButton)

        self.wgtBanner = Banner()
        self.add(self.wgtBanner)
        self.wgtOverride = Banner()
        self.add(self.wgtOverride)
        self.build_list()
        if self.objEngine.objWorld is None:
            self.layList.addWidget(label("Set up a server first.", "soft"))
        else:
            self.read()

    def load(self) -> tuple[Sequence[Setting], dict[str, str]]:
        """Every setting this app knows, and what a newer server added."""
        dicSaved = self.objEngine.objWorld.raw()
        return [*catalog.SETTINGS, *catalog.unknown(dicSaved)], dicSaved

    def store(self, dicChanges: dict[str, str]) -> bool:
        """Saves the changes, or keeps them for the next restart."""
        return self.objEngine.change_world_settings(dicChanges)

    def refresh(self) -> None:
        """Notices when the file was changed by something else."""
        objWorld, objLayout = self.objEngine.objWorld, self.objEngine.objLayout
        if objWorld is None or objLayout is None:
            return
        if objWorld.raw() != self.dicSaved:
            self.read()
        lstWaiting = list(objWorld.pending())
        if lstWaiting and self.frmWindow.objLatest.running:
            self.wgtBanner.show_for(
                f"Waiting for the next restart: {self.names(lstWaiting)}.",
                ("Restart now", lambda: self.objBridge.attempt(self.objEngine.restart_server)),
                ("Discard changes", self._drop),
            )
        else:
            self.wgtBanner.hide()
        strActive = saves.active_world(objLayout)
        pthFolder = objLayout.worlds / strActive if saves.valid_id(strActive) else None
        if pthFolder is not None and objWorld.world_overrides(pthFolder):
            self.wgtOverride.show_for(
                "This world came from co-op and carries its own settings, so the ones here are ignored.",
                (
                    "Use these settings",
                    lambda: self.objBridge.attempt(lambda: self.objEngine.set_options_aside(pthFolder)),
                ),
            )
        else:
            self.wgtOverride.hide()

    def _drop(self) -> None:
        """Forgets the changes that were waiting for a restart."""
        self.objEngine.objWorld.discard_waiting()
        self.refresh()

    # The file as text

    def _finished(self, *, blnPrivate: bool) -> str:
        """The whole settings file with the changes on this page in it."""
        dicValues = {**self.dicSaved, **self.dicDraft}
        if not blnPrivate:
            dicValues |= {strKey: '""' for strKey in catalog.SECRET_KEYS if strKey in dicValues}
        return ini.render(dicValues)

    def _paste(self) -> None:
        """Reads settings from the clipboard and fills them in."""
        strWords = QGuiApplication.clipboard().text()[:200_000]
        dicValues = doctor.filled(strWords, self.dicSaved)
        if not dicValues:
            self.frmWindow.say("Copy some Palworld settings first, from a website or another server's file.", "warn")
            return
        self.use_values(text.count(len(dicValues), "pasted setting"), dicValues)

    def _copy(self, *, blnPrivate: bool) -> None:
        """Copies the finished file, with or without the passwords."""
        QGuiApplication.clipboard().setText(self._finished(blnPrivate=blnPrivate))
        self.frmWindow.say("Copied. Your passwords are in it, so do not share it." if blnPrivate else "Copied.")

    def _write(self) -> None:
        """Saves a copy of the finished file."""
        strRules = "Rules for a co-op world (*.sav)"
        strPath, strKind = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Save a copy"), "PalWorldSettings.ini", f"Settings (*.ini);;{strRules}"
        )
        if not strPath:
            return
        pthTo = Path(strPath)
        if strKind == strRules or pthTo.suffix.lower() == ".sav":
            pthTo = pthTo.with_name("WorldOption.sav") if pthTo.suffix.lower() == ".ini" else pthTo.with_suffix(".sav")
            dicValues = {**self.dicSaved, **self.dicDraft}

            def make() -> None:
                """Makes the file beside the window, because it reads a part of the world."""
                from ...core.worlds.tools import rules_file

                rules_file(self.objEngine, dicValues, pthTo)

            strDone = f"Saved as {pthTo.name}. Put it into the folder of a co-op world, beside Level.sav."
            self.objBridge.run(make, strSaid=strDone)
        elif self.objBridge.attempt(lambda: pthTo.write_text(self._finished(blnPrivate=True), encoding="utf-8")):
            self.frmWindow.say("Saved. Your passwords are in it, so do not share it.", "good")

    # Presets

    def use(self, objPreset: presets.Preset) -> None:
        """Fills in a preset."""
        self.use_values(objPreset.strName, objPreset.dicValues)

    def _fill_menu(self) -> None:
        """Fills the menu with the presets."""
        self.mnuChoices.clear()
        lstMine = presets.saved(self.objEngine.objPaths.presets)
        for objItem in (*presets.BUILT_IN, *lstMine):
            actEntry = self.mnuChoices.addAction(
                shown(f"Use {objItem.strName}"), lambda objItem=objItem: self.use_values(objItem.strName, objItem.dicValues)
            )
            actEntry.setToolTip(shown(objItem.strHelp))
        self.mnuChoices.setToolTipsVisible(True)
        self.mnuChoices.addSeparator()
        self.mnuChoices.addAction(shown("Save as preset"), self._keep)
        self.mnuChoices.addAction(shown("Import from file"), self._import)
        if self.objEngine.objAmp is not None:
            self.mnuChoices.addAction(shown("Fill in what AMP has"), self._from_amp)
            self.mnuChoices.addAction(shown("Send everything to AMP"), self._to_amp)
        if lstMine:
            mnuExport, mnuRemove = (
                self.mnuChoices.addMenu(shown("Export preset")),
                self.mnuChoices.addMenu(shown("Delete preset")),
            )
            for objItem in lstMine:
                mnuExport.addAction(shown(objItem.strName), lambda objItem=objItem: self._export(objItem))
                mnuRemove.addAction(shown(objItem.strName), lambda objItem=objItem: self._delete(objItem))

    def _keep(self) -> None:
        """Saves the settings on the screen as a preset."""
        strName = Ask.words(
            self.frmWindow,
            "Save as preset",
            "Names, passwords and addresses are left out, so it is safe to share.",
            "Save",
            strHint="Weekend",
        )
        if strName and self.objBridge.attempt(
            lambda: presets.save(self.objEngine.objPaths.presets, strName, {**self.dicSaved, **self.dicDraft})
        ):
            self.frmWindow.say(f"Saved the preset {strName}.", "good")

    def _import(self) -> None:
        """Reads a preset from a file and fills it in."""
        strPath, _ = QFileDialog.getOpenFileName(
            self.frmWindow,
            shown("Choose a file with settings"),
            "",
            "Settings from a server, AMP, a preset or a co-op world (*.ini *.kvp *.json *.sav)",
        )
        if strPath:
            self.objBridge.attempt(lambda: self._fill_in(Path(strPath).stem, presets.bring(Path(strPath))))

    def _from_amp(self) -> None:
        """Fills in the settings as they are in AMP."""
        self.objBridge.run(self.objEngine.settings_in_amp, lambda objFound: self._fill_in("AMP", objFound))

    def _to_amp(self) -> None:
        """Makes the settings in AMP the same as the saved ones here."""
        if Ask.sure(
            self.frmWindow,
            "Send everything to AMP?",
            "The settings here replace the ones in AMP, with the name and the passwords. They count from the next start.",
            "Send",
        ):
            self.objBridge.run(self.objEngine.give_amp_everything, strSaid="AMP has every world setting now")

    def _fill_in(self, strName: str, objFound: presets.Found) -> None:
        """Fills in what was found. When there is more to say than that, it is said first."""
        dicValues = dict(objFound.dicValues)
        if objFound.dicPersonal or objFound.dicRenamed or objFound.lstGone or objFound.lstWrong:
            frmBrought = Brought(self.frmWindow, objFound)
            if not frmBrought.exec():
                return
            if frmBrought.chkPersonal.isChecked():
                dicValues |= objFound.dicPersonal
        self.use_values(strName, dicValues)

    def _export(self, objItem: presets.Preset) -> None:
        """Saves a preset as a file to share."""
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Export preset"), f"{objItem.strName}.json", "Presets (*.json)"
        )
        if strPath and self.objBridge.attempt(lambda: shutil.copyfile(objItem.pthLocation, strPath)):
            self.frmWindow.say("Preset exported.", "good")

    def _delete(self, objItem: presets.Preset) -> None:
        """Deletes one of the user's own presets, after asking."""
        if Ask.sure(
            self.frmWindow,
            f"Delete the preset {objItem.strName}?",
            "Your world settings stay as they are.",
            "Delete",
            blnDanger=True,
        ):
            self.objBridge.attempt(lambda: objItem.pthLocation.unlink(missing_ok=True))


class Brought(Ask):
    """What was found in a file with settings: what comes in, what has a new name, and what is left out."""

    def __init__(self, frmWindow: Window, objFound: presets.Found) -> None:
        """Lists only what there is something to say about."""
        super().__init__(frmWindow, "Import settings", "", "Fill in")
        self.lstWords = [count(len(objFound.dicValues), "setting")]
        self.layFields.addWidget(label(self.lstWords[0]))
        for strTitle, lstNames in (
            ("With a new name", [f"{strOld} → {strNew}" for strOld, strNew in objFound.dicRenamed.items()]),
            ("Not in the game any more", objFound.lstGone),
            ("With a value the game does not take", objFound.lstWrong),
        ):
            if lstNames:
                self.lstWords += [strTitle, *lstNames]
                self.layFields.addWidget(label(strTitle, "name"))
                lblNames = label("", "soft")
                lblNames.setText("\n".join(lstNames))
                self.layFields.addWidget(lblNames)
        self.chkPersonal = Switch("Name, passwords and ports too")
        wgtLine = Line("Name, passwords and ports too", "", self.chkPersonal)
        wgtLine.setVisible(bool(objFound.dicPersonal))
        self.layFields.addWidget(wgtLine)

    def words(self) -> str:
        """Everything it says."""
        return "\n".join(self.lstWords)


create = World
