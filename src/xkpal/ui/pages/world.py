"""Every world setting, in plain words. Nothing changes until it is saved."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ...core import catalog, doctor, ini, presets, saves, text
from ...core.catalog import Setting, Type
from ...core.engine import PROBLEMS
from ..forms import Choice, Decimal, Number
from ..widgets import Ask, Banner, Group, Line, Nav, Page, SaveBar, Search, Switch, button, clear, label

if TYPE_CHECKING:
    from ..window import Window

STACKED = {"ServerDescription", "DenyTechnologyList", "BanListURL"}
TOP = 2_000_000_000


def show_value(objSetting: Setting, strRaw: str) -> str:
    """A value in words, without ever showing a password."""
    varValue = catalog.to_python(objSetting, strRaw)
    if objSetting.enmType is Type.SECRET:
        return "set" if varValue else "empty"
    if isinstance(varValue, bool):
        return "on" if varValue else "off"
    if isinstance(varValue, list):
        return ", ".join(varValue) or "none"
    if objSetting.enmType is Type.CHOICE:
        return dict(objSetting.tupChoices).get(str(varValue), str(varValue))
    if isinstance(varValue, float):
        return f"{varValue:g}"
    return f"{varValue:,}" if isinstance(varValue, int) else str(varValue) or "empty"


def make_control(objSetting: Setting, strRaw: str, fncChanged: Callable[[Any], None]) -> QWidget:
    """The right control for one setting."""
    varValue = catalog.to_python(objSetting, strRaw)
    match objSetting.enmType:
        case Type.BOOL:
            chkSwitch = Switch(objSetting.strLabel, bool(varValue))
            chkSwitch.toggled.connect(fncChanged)
            return chkSwitch
        case Type.INT | Type.RATE:
            dblLow = objSetting.dblMinimum if objSetting.dblMinimum is not None else -TOP if float(varValue) < 0 else 0
            dblHigh = objSetting.dblMaximum if objSetting.dblMaximum is not None else TOP
            numItem: Number | Decimal
            if objSetting.enmType is Type.INT:
                numItem = Number()
                numItem.setRange(int(min(dblLow, varValue)), int(max(dblHigh, varValue)))
                numItem.setGroupSeparatorShown(objSetting.strUnit != "" or dblHigh > 9999)
            else:
                numItem = Decimal()
                numItem.setDecimals(4)
                numItem.setSingleStep(0.1)
                numItem.setRange(min(dblLow, varValue), max(dblHigh, varValue))
            if objSetting.strUnit:
                numItem.setSuffix(f" {objSetting.strUnit}")
            numItem.setKeyboardTracking(False)
            numItem.setValue(varValue)
            numItem.setFixedWidth(168)
            numItem.valueChanged.connect(fncChanged)
            return numItem
        case Type.CHOICE:
            cboBox = Choice()
            for strKey, strWords in objSetting.tupChoices:
                cboBox.addItem(strWords, strKey)
            if cboBox.findData(varValue) < 0:
                cboBox.addItem(str(varValue), varValue)
            cboBox.setCurrentIndex(cboBox.findData(varValue))
            cboBox.setMinimumWidth(200)
            cboBox.currentIndexChanged.connect(lambda _: fncChanged(cboBox.currentData()))
            return cboBox
        case Type.PLATFORMS:
            wgtHolder = QWidget()
            layMain = QHBoxLayout(wgtHolder)
            layMain.setContentsMargins(0, 0, 0, 0)
            layMain.setSpacing(14)
            lstNames = [*catalog.PLATFORMS, *(strName for strName in varValue if strName not in catalog.PLATFORMS)]
            lstBoxes = []
            for strName in lstNames:
                chkTick = QCheckBox(strName)
                chkTick.setChecked(strName in varValue)
                chkTick.toggled.connect(lambda _: fncChanged([wgtBox.text() for wgtBox in lstBoxes if wgtBox.isChecked()]))
                lstBoxes.append(chkTick)
                layMain.addWidget(chkTick)
            layMain.addStretch(1)
            return wgtHolder
    txtField = QLineEdit(", ".join(varValue) if isinstance(varValue, list) else str(varValue))
    txtField.setMaxLength(2000)
    if objSetting.enmType is Type.LIST:
        txtField.setPlaceholderText("Technology IDs, with commas between them")
        txtField.textEdited.connect(
            lambda strWords: fncChanged([strPart.strip() for strPart in strWords.split(",") if strPart.strip()])
        )
        return txtField
    txtField.textEdited.connect(fncChanged)
    if objSetting.strKey not in STACKED:
        txtField.setFixedWidth(300)
    if objSetting.enmType is not Type.SECRET:
        return txtField
    txtField.setEchoMode(QLineEdit.EchoMode.Password)
    txtField.setFixedWidth(220)
    wgtHolder = QWidget()
    layMain = QHBoxLayout(wgtHolder)
    layMain.setContentsMargins(0, 0, 0, 0)
    layMain.setSpacing(8)
    btnShow = button("Show")
    btnShow.setFixedWidth(72)

    def flip() -> None:
        """Shows or hides the password."""
        blnHidden = txtField.echoMode() == QLineEdit.EchoMode.Password
        txtField.setEchoMode(QLineEdit.EchoMode.Normal if blnHidden else QLineEdit.EchoMode.Password)
        btnShow.setText("Hide" if blnHidden else "Show")

    btnShow.clicked.connect(flip)
    txtField.setAccessibleName(objSetting.strLabel)
    layMain.addWidget(txtField)
    layMain.addWidget(btnShow)
    return wgtHolder


class World(Page):
    """The page with every setting of the game."""

    WIDTH = 1180

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("World settings", "Changes to a running server take effect at its next restart.")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.dicSaved: dict[str, str] = {}
        self.dicDraft: dict[str, str] = {}
        self.strGroup = "server"
        self.dicProblems: dict[str, str] = {}
        self._dicLines: dict[str, Line] = {}

        btnFileButton = button("Copy and paste")
        mnuFileMenu = QMenu(btnFileButton)
        mnuFileMenu.addAction("Paste settings", self._paste)
        mnuFileMenu.addSeparator()
        mnuFileMenu.addAction("Copy the finished file", lambda: self._copy(blnPrivate=True))
        mnuFileMenu.addAction("Copy it without passwords", lambda: self._copy(blnPrivate=False))
        mnuFileMenu.addAction("Save a copy", self._write)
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
        self.txtSearch = Search("Search all settings")
        self.txtSearch.textChanged.connect(lambda _: self._draw())
        self.add(self.txtSearch)

        layAcross = QHBoxLayout()
        layAcross.setSpacing(18)
        self.tblGroups = Nav()
        self.tblGroups.setAccessibleName("Groups of settings")
        self.tblGroups.setFixedWidth(178)
        self.tblGroups.sigChosen.connect(self._pick)
        layAcross.addWidget(self.tblGroups, 0, Qt.AlignmentFlag.AlignTop)
        self.layList = QVBoxLayout()
        self.layList.setSpacing(20)
        wgtSide = QWidget()
        wgtSide.setLayout(self.layList)
        self.layList.setContentsMargins(0, 0, 0, 0)
        layAcross.addWidget(wgtSide, 1, Qt.AlignmentFlag.AlignTop)
        self.layBody.addLayout(layAcross)
        self.finish()
        self.wgtBar = SaveBar(self, self._save, self._discard)
        self._read()

    @property
    def unsaved(self) -> bool:  # type: ignore[override]
        """Says if there are changes that are not saved."""
        return bool(self.dicDraft)

    # Reading

    def _read(self) -> None:
        """Reads the settings from the file."""
        if self.objEngine.objWorld is None:
            self.layList.addWidget(label("Set up a server first.", "soft"))
            return
        try:
            self.dicSaved = self.objEngine.objWorld.raw()
        except PROBLEMS as excError:
            self.layList.addWidget(label(f"The settings file could not be read. {excError}", "bad"))
            return
        self.lstExtra = catalog.unknown(self.dicSaved)
        self.lstAll = [*catalog.SETTINGS, *self.lstExtra]
        self.dicByKey = {objSetting.strKey: objSetting for objSetting in self.lstAll}
        lstNames = [
            tupGroup for tupGroup in catalog.GROUPS if any(objItem.strGroup == tupGroup[0] for objItem in self.lstAll)
        ]
        self.tblGroups.fill(lstNames, self.strGroup)
        self.tblGroups.setFixedHeight(
            sum(self.tblGroups.sizeHintForRow(intIndex) for intIndex in range(self.tblGroups.count())) + 8
        )
        self._draw()

    def refresh(self) -> None:
        """Notices when the file was changed by something else."""
        objWorld, objLayout = self.objEngine.objWorld, self.objEngine.objLayout
        if objWorld is None or objLayout is None:
            return
        dicNow = objWorld.raw()
        if dicNow != self.dicSaved:
            self.dicSaved = dicNow
            self.dicDraft = {strKey: strRaw for strKey, strRaw in self.dicDraft.items() if not self._same(strKey, strRaw)}
            self._draw()
        lstWaiting = [self.dicByKey[strKey].strLabel if strKey in self.dicByKey else strKey for strKey in objWorld.pending()]
        if lstWaiting and self.frmWindow.objLatest.running:
            strWords = ", ".join(lstWaiting[:4]) + (f" and {len(lstWaiting) - 4} more" if len(lstWaiting) > 4 else "")
            self.wgtBanner.show_for(
                f"Waiting for the next restart: {strWords}.",
                ("Restart now", lambda: self.objBridge.attempt(self.objEngine.restart_server)),
                ("Drop these changes", self._drop),
            )
        else:
            self.wgtBanner.hide()
        strActive = saves.active_world(objLayout)
        pthFolder = objLayout.worlds / strActive if saves.valid_id(strActive) else None
        if pthFolder is not None and objWorld.world_overrides(pthFolder):
            self.wgtOverride.show_for(
                "This world came from co-op and carries its own settings, so the ones here are ignored.",
                (
                    "Use these settings instead",
                    lambda: self.objBridge.attempt(lambda: self.objEngine.set_options_aside(pthFolder)),
                ),
            )
        else:
            self.wgtOverride.hide()

    def _drop(self) -> None:
        """Forgets the changes that were waiting for a restart."""
        self.objEngine.objWorld.discard_waiting()
        self.refresh()

    def show_detail(self, strName: str) -> None:
        """Opens the group of one setting and shows it."""
        objSetting = next((varItem for varItem in getattr(self, "lstAll", ()) if varItem.strLabel == strName), None)
        if objSetting is not None:
            self.txtSearch.clear()
            self.tblGroups.select(objSetting.strGroup)
            super().show_detail(strName)

    # Drawing

    def _pick(self, strGroup: str) -> None:
        """Opens a group."""
        self.strGroup = strGroup
        if self.txtSearch.text():
            self.txtSearch.clear()
        else:
            self._draw()
        self.verticalScrollBar().setValue(0)

    def _found(self) -> list[tuple[str, list[Setting]]]:
        """The settings to show: one group, or everything that matches the search."""
        lstWords = self.txtSearch.text().lower().split()
        if not lstWords:
            return [("", [objItem for objItem in self.lstAll if objItem.strGroup == self.strGroup])]
        dicTitles = dict(catalog.GROUPS)
        lstFound = []
        for strGroup, strTitle in catalog.GROUPS:
            lstItems = [
                objItem
                for objItem in self.lstAll
                if objItem.strGroup == strGroup
                and all(
                    strWord in f"{objItem.strLabel} {objItem.strHelp} {objItem.strKey} {dicTitles[strGroup]}".lower()
                    for strWord in lstWords
                )
            ]
            if lstItems:
                lstFound.append((strTitle, lstItems))
        return lstFound

    def _draw(self) -> None:
        """Draws the settings again."""
        clear(self.layList)
        self._dicLines.clear()
        lstFound = self._found()
        if not lstFound:
            self.layList.addWidget(label("No setting matches that.", "soft"))
        for strTitle, lstItems in lstFound:
            pnlSection = Group(strTitle)
            for objSetting in lstItems:
                pnlSection.add(self._line(objSetting))
            self.layList.addWidget(pnlSection)
        self.layList.addStretch(1)
        self._show_draft()

    def _line(self, objSetting: Setting) -> Line:
        """One setting with its control."""
        strRaw = self.dicDraft.get(objSetting.strKey, self.dicSaved.get(objSetting.strKey, objSetting.strDefault))
        wgtControl = make_control(objSetting, strRaw, lambda varValue: self._change(objSetting, varValue))
        wgtLine = Line(
            objSetting.strLabel,
            "",
            wgtControl,
            blnStacked=objSetting.strKey in STACKED or objSetting.enmType is Type.PLATFORMS,
        )
        self._dicLines[objSetting.strKey] = wgtLine
        self._mark(objSetting)
        return wgtLine

    def _same(self, strKey: str, strRaw: str) -> bool:
        """Says if a value is the one in the file."""
        objSetting = self.dicByKey[strKey]
        return catalog.same(objSetting, self.dicSaved.get(strKey, objSetting.strDefault), strRaw)

    def _mark(self, objSetting: Setting) -> None:
        """Shows under a setting what it does, and what it was before."""
        wgtLine = self._dicLines.get(objSetting.strKey)
        if wgtLine is None:
            return
        strRaw = self.dicDraft.get(objSetting.strKey, self.dicSaved.get(objSetting.strKey, objSetting.strDefault))
        lstWords = [objSetting.strHelp] if objSetting.strHelp else []
        if not objSetting.blnDocumented and not objSetting.strHelp:
            lstWords.append("Pocketpair does not explain this one.")
        if objSetting.enmType not in (Type.SECRET, Type.TEXT) and not catalog.same(
            objSetting, strRaw, objSetting.strDefault
        ):
            lstWords.append(f"The default is {show_value(objSetting, objSetting.strDefault)}.")
        if objSetting.strKey in self.dicDraft:
            lstWords.append(
                f"Not saved. It was {show_value(objSetting, self.dicSaved.get(objSetting.strKey, objSetting.strDefault))}."
            )
        wgtLine.lblHelp.setText(" ".join(lstWords))
        wgtLine.lblHelp.setVisible(bool(lstWords))
        wgtLine.lblName.setText(objSetting.strLabel)
        from ..widgets import set_role

        set_role(wgtLine.lblName, "changed" if objSetting.strKey in self.dicDraft else "name")

    def _change(self, objSetting: Setting, varValue: Any) -> None:
        """Keeps a changed value apart until it is saved."""
        try:
            strRaw = catalog.to_raw(objSetting, varValue)
        except (ValueError, TypeError) as excError:
            self.dicProblems[objSetting.strKey] = str(excError)
            self._show_draft()
            return
        self.dicProblems.pop(objSetting.strKey, None)
        if self._same(objSetting.strKey, strRaw):
            self.dicDraft.pop(objSetting.strKey, None)
        else:
            self.dicDraft[objSetting.strKey] = strRaw
        self._mark(objSetting)
        self._show_draft()

    def _show_draft(self) -> None:
        """Shows how many changes are not saved, or what is wrong."""
        if self.dicProblems:
            self.wgtBar.show_for(next(iter(self.dicProblems.values())))
        elif self.dicDraft:
            self.wgtBar.show_for(f"{text.count(len(self.dicDraft), 'change')} not saved")
        else:
            self.wgtBar.show_for("")

    # Saving

    def _discard(self) -> None:
        """Forgets the changes that are not saved."""
        self.dicDraft.clear()
        self.dicProblems.clear()
        self._draw()

    def _save(self) -> None:
        """Saves the changes."""
        if self.dicProblems:
            self.frmWindow.say(next(iter(self.dicProblems.values())), "bad")
            return
        dicChanges = dict(self.dicDraft)

        def saved(blnNow: bool) -> None:
            """Forgets the changes that were saved, but keeps newer ones."""
            self.dicDraft = {strKey: strRaw for strKey, strRaw in self.dicDraft.items() if dicChanges.get(strKey) != strRaw}
            self.dicSaved = self.objEngine.objWorld.raw()
            self._draw()
            self.frmWindow.say("Saved." if blnNow else "Saved. It takes effect at the next restart.", "good")
            self.refresh()

        self.objBridge.run(lambda: self.objEngine.change_world_settings(dicChanges), saved)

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
        self._use(text.count(len(dicValues), "pasted setting"), dicValues)

    def _copy(self, *, blnPrivate: bool) -> None:
        """Copies the finished file, with or without the passwords."""
        QGuiApplication.clipboard().setText(self._finished(blnPrivate=blnPrivate))
        self.frmWindow.say("Copied. Your passwords are in it, so do not share it." if blnPrivate else "Copied.")

    def _write(self) -> None:
        """Saves a copy of the finished file."""
        strPath, _ = QFileDialog.getSaveFileName(self.frmWindow, "Save a copy", "PalWorldSettings.ini", "Settings (*.ini)")
        if strPath and self.objBridge.attempt(
            lambda: Path(strPath).write_text(self._finished(blnPrivate=True), encoding="utf-8")
        ):
            self.frmWindow.say("Saved. Your passwords are in it, so do not share it.", "good")

    # Presets

    def use(self, objPreset: presets.Preset) -> None:
        """Fills in a preset."""
        self._use(objPreset.strName, objPreset.dicValues)

    def _fill_menu(self) -> None:
        """Fills the menu with the presets."""
        self.mnuChoices.clear()
        lstMine = presets.saved(self.objEngine.objPaths.presets)
        for objItem in (*presets.BUILT_IN, *lstMine):
            actEntry = self.mnuChoices.addAction(
                f"Use {objItem.strName}", lambda objItem=objItem: self._use(objItem.strName, objItem.dicValues)
            )
            actEntry.setToolTip(objItem.strHelp)
        self.mnuChoices.setToolTipsVisible(True)
        self.mnuChoices.addSeparator()
        self.mnuChoices.addAction("Save these settings as a preset", self._keep)
        self.mnuChoices.addAction("Use a preset from a file", self._import)
        if lstMine:
            mnuExport, mnuRemove = self.mnuChoices.addMenu("Export a preset"), self.mnuChoices.addMenu("Delete a preset")
            for objItem in lstMine:
                mnuExport.addAction(objItem.strName, lambda objItem=objItem: self._export(objItem))
                mnuRemove.addAction(objItem.strName, lambda objItem=objItem: self._delete(objItem))

    def _use(self, strName: str, varValues: Any) -> None:
        """Fills in values as changes that are not saved yet."""
        for strKey, varRaw in varValues.items():
            if strKey not in self.dicByKey:
                continue
            if self._same(strKey, varRaw):
                self.dicDraft.pop(strKey, None)
            else:
                self.dicDraft[strKey] = varRaw
        self._draw()
        self.frmWindow.say(
            f"Filled in: {strName}. Look it over, then save." if self.dicDraft else f"Already in use: {strName}."
        )

    def _keep(self) -> None:
        """Saves the settings on the screen as a preset."""
        strName = Ask.words(
            self.frmWindow,
            "Save as a preset",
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
            self.frmWindow, "Choose a preset", "", "Presets and settings (*.json *.ini)"
        )
        if strPath:
            self.objBridge.attempt(lambda: self._use(Path(strPath).stem, presets.import_file(Path(strPath))))

    def _export(self, objItem: presets.Preset) -> None:
        """Saves a preset as a file to share."""
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, "Export a preset", f"{objItem.strName}.json", "Presets (*.json)"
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


create = World
