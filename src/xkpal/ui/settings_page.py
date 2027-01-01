"""The base of every page with a long list of settings: groups, search, and nothing changes until it is saved.

World settings and PalDefender are both made from it. A page of this kind says where its settings
come from (``load``), how they are saved (``store``) and what is special about it, and gets the rest from here.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..core import catalog, text
from ..core.catalog import Setting, Type
from ..core.engine import PROBLEMS
from ..core.language import shown, unit
from .forms import Choice, Decimal, Lines, Number
from .widgets import Card, Group, Line, Nav, Page, SaveBar, Search, Switch, button, clear, label, set_role

if TYPE_CHECKING:
    from .window import Window

STACKED = {"ServerDescription", "DenyTechnologyList", "BanListURL"}
TOP = 2_000_000_000
# The list of groups is as wide as its longest name asks for, within reason.
LEAST, MOST = 150, 250


def stacked(objSetting: Setting) -> bool:
    """Says if the control needs the whole width, below its name."""
    return objSetting.strKey in STACKED or objSetting.enmType in (Type.PLATFORMS, Type.WORDS, Type.LINES)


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
                # A port is a name and not an amount.
                numItem.setGroupSeparatorShown(objSetting.strUnit != "" or (dblHigh > 9999 and dblHigh != 65535))
            else:
                numItem = Decimal()
                numItem.setDecimals(4)
                numItem.setSingleStep(0.1)
                numItem.setRange(min(dblLow, varValue), max(dblHigh, varValue))
            if objSetting.strUnit:
                numItem.setSuffix(unit(objSetting.strUnit))
            numItem.setKeyboardTracking(False)
            numItem.setValue(varValue)
            numItem.setFixedWidth(168)
            numItem.valueChanged.connect(fncChanged)
            return numItem
        case Type.CHOICE:
            cboBox = Choice()
            for strKey, strWords in objSetting.tupChoices:
                cboBox.addItem(shown(strWords), strKey)
            if cboBox.findData(varValue) < 0:
                cboBox.addItem(shown(str(varValue)), varValue)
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
                chkTick = QCheckBox(shown(strName))
                chkTick.setChecked(strName in varValue)
                chkTick.toggled.connect(lambda _: fncChanged([wgtBox.text() for wgtBox in lstBoxes if wgtBox.isChecked()]))
                lstBoxes.append(chkTick)
                layMain.addWidget(chkTick)
            layMain.addStretch(1)
            return wgtHolder
        case Type.LINES:
            return Lines(varValue, "", fncChanged, "Add line")
    txtField = QLineEdit(", ".join(varValue) if isinstance(varValue, list) else str(varValue))
    txtField.setMaxLength(2000)
    if objSetting.enmType is Type.LIST:
        txtField.setPlaceholderText(shown("Technology IDs, with commas between them"))
        txtField.textEdited.connect(
            lambda strWords: fncChanged([strPart.strip() for strPart in strWords.split(",") if strPart.strip()])
        )
        return txtField
    txtField.textEdited.connect(fncChanged)
    if not stacked(objSetting):
        txtField.setFixedWidth(300)
    if objSetting.enmType is not Type.SECRET:
        return txtField
    txtField.setEchoMode(QLineEdit.EchoMode.Password)
    txtField.setCursorPosition(0)  # Otherwise a long password begins with half a dot.
    txtField.setMinimumWidth(0)
    txtField.setMaximumWidth(300)
    # The field and its button together are as wide as any other field.
    wgtHolder = QWidget()
    wgtHolder.setFixedWidth(300)
    layMain = QHBoxLayout(wgtHolder)
    layMain.setContentsMargins(0, 0, 0, 0)
    layMain.setSpacing(8)
    btnShow = button("Show")
    # As wide as the longer of its two words, so nothing moves when it changes.
    btnShow.setFixedWidth(max(72, *(button(strWord).sizeHint().width() for strWord in ("Show", "Hide"))))

    def flip() -> None:
        """Shows or hides the password."""
        blnHidden = txtField.echoMode() == QLineEdit.EchoMode.Password
        txtField.setEchoMode(QLineEdit.EchoMode.Normal if blnHidden else QLineEdit.EchoMode.Password)
        btnShow.setText(shown("Hide" if blnHidden else "Show"))

    btnShow.clicked.connect(flip)
    txtField.setAccessibleName(shown(objSetting.strLabel))
    layMain.addWidget(txtField, 1)
    layMain.addWidget(btnShow)
    return wgtHolder


class SettingsPage(Page):
    """A page with many settings in groups. Changes wait on the page until they are saved."""

    WIDTH = 1180
    # What to say about a setting that nobody explains.
    MYSTERY = ""
    # What to say after saving, when the change works at once and when it has to wait.
    SAVED = ("Saved.", "Saved. It takes effect at the next restart.")

    def __init__(self, frmWindow: Window, strTitle: str, strText: str, tupGroups: Sequence[tuple[str, str]]) -> None:
        """Starts the page. Call ``build_list`` once everything above the list is in place."""
        super().__init__(strTitle, strText)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.tupGroups = tupGroups
        self.dicSaved: dict[str, str] = {}
        self.dicDraft: dict[str, str] = {}
        self.lstAll: list[Setting] = []
        self.dicByKey: dict[str, Setting] = {}
        self.strGroup = tupGroups[0][0]
        self.dicProblems: dict[str, str] = {}
        self._dicLines: dict[str, Line] = {}

    # What each page fills in

    def load(self) -> tuple[Sequence[Setting], dict[str, str]]:
        """The settings that exist, and what they are now."""
        raise NotImplementedError

    def store(self, dicChanges: dict[str, str]) -> bool:
        """Saves changes. Returns False when they wait for a restart. Runs outside the window's own thread."""
        raise NotImplementedError

    # Building

    def build_list(self) -> None:
        """Adds the search box, the groups and the settings, and the bar to save them."""
        self.txtSearch = Search("Search settings")
        self.txtSearch.textChanged.connect(lambda _: self._draw())
        # What counts for every setting stands beside the search, on the line above all of them.
        if self._layWords is not None:
            self._layWords.removeWidget(self.lblText)
        self.lblText.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layFind = QHBoxLayout()
        layFind.setSpacing(16)
        layFind.addWidget(self.txtSearch, 1)
        layFind.addWidget(self.lblText, 1)
        self.layBody.addLayout(layFind)
        layAcross = QHBoxLayout()
        layAcross.setSpacing(12)
        self.tblGroups = Nav()
        self.tblGroups.setAccessibleName(shown("Groups of settings"))
        self.tblGroups.sigChosen.connect(self._pick)
        wgtGroups = Card()
        wgtGroups.layOuter.setContentsMargins(6, 6, 6, 6)
        wgtGroups.add(self.tblGroups)
        layAcross.addWidget(wgtGroups, 0, Qt.AlignmentFlag.AlignTop)
        self.layList = QVBoxLayout()
        self.layList.setSpacing(20)
        wgtSide = QWidget()
        wgtSide.setLayout(self.layList)
        self.layList.setContentsMargins(0, 0, 0, 0)
        layAcross.addWidget(wgtSide, 1, Qt.AlignmentFlag.AlignTop)
        self.layBody.addLayout(layAcross)
        self.finish()
        self.wgtBar = SaveBar(self, self._save, self._discard)

    @property
    def unsaved(self) -> bool:  # type: ignore[override]
        """Says if there are changes that are not saved."""
        return bool(self.dicDraft)

    # Reading

    def read(self) -> bool:
        """Reads the settings and draws them. Returns False when that did not work, and says why on the page."""
        try:
            lstAll, self.dicSaved = self.load()
        except PROBLEMS as excError:
            clear(self.layList)
            self.layList.addWidget(label(f"The settings file could not be read. {excError}", "bad"))
            return False
        self.lstAll = list(lstAll)
        self.dicByKey = {objSetting.strKey: objSetting for objSetting in self.lstAll}
        self.dicDraft = {
            strKey: strRaw
            for strKey, strRaw in self.dicDraft.items()
            if strKey in self.dicByKey and not self._same(strKey, strRaw)
        }
        lstNames = [tupItem for tupItem in self.tupGroups if any(objItem.strGroup == tupItem[0] for objItem in self.lstAll)]
        self.tblGroups.fill(lstNames, self.strGroup)
        self.tblGroups.setFixedWidth(min(max(LEAST, Nav.room(lstNames)), MOST))
        self.tblGroups.setFixedHeight(
            sum(self.tblGroups.sizeHintForRow(intIndex) for intIndex in range(self.tblGroups.count()))
        )
        self._draw()
        return True

    def names(self, itrKeys: Sequence[str]) -> str:
        """A short list of settings by name, for a sentence."""
        lstNames = [self.dicByKey[strKey].strLabel if strKey in self.dicByKey else strKey for strKey in itrKeys]
        return ", ".join(lstNames[:4]) + (f" and {len(lstNames) - 4} more" if len(lstNames) > 4 else "")

    def show_detail(self, strName: str) -> None:
        """Opens the group of one setting and shows it."""
        objSetting = next((varItem for varItem in self.lstAll if varItem.strLabel == strName), None)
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
        dicTitles = dict(self.tupGroups)
        lstFound = []
        for strGroup, strTitle in self.tupGroups:
            lstItems = []
            for objItem in self.lstAll:
                strWhole = "\n".join((objItem.strLabel, objItem.strHelp, objItem.strKey, dicTitles[strGroup]))
                # A setting is found by its English name as well as by the one on the screen.
                strBoth = f"{strWhole}\n{shown(strWhole)}".lower()
                if objItem.strGroup == strGroup and all(strWord in strBoth for strWord in lstWords):
                    lstItems.append(objItem)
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
            blnStacked=stacked(objSetting),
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
            lstWords.append(self.MYSTERY)
        if objSetting.enmType not in (Type.SECRET, Type.TEXT, Type.WORDS, Type.LINES, Type.ANY) and not catalog.same(
            objSetting, strRaw, objSetting.strDefault
        ):
            lstWords.append(f"The default is {show_value(objSetting, objSetting.strDefault)}.")
        if objSetting.strKey in self.dicDraft:
            lstWords.append(
                f"Not saved. It was {show_value(objSetting, self.dicSaved.get(objSetting.strKey, objSetting.strDefault))}."
            )
        wgtLine.lblHelp.setText(shown(" ".join(lstWords)))
        wgtLine.lblHelp.setVisible(bool(lstWords))
        wgtLine.lblName.setText(shown(objSetting.strLabel))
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
            self.wgtBar.show_for(f"{text.count(len(self.dicDraft), 'change')} unsaved")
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
            self.read()
            self.frmWindow.say(self.SAVED[0] if blnNow else self.SAVED[1], "good")
            self.refresh()

        self.objBridge.run(lambda: self.store(dicChanges), saved)

    def use_values(self, strName: str, dicValues: Any) -> None:
        """Fills in values as changes that are not saved yet."""
        for strKey, varRaw in dicValues.items():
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
