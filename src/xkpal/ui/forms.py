"""Rows that read and write the app's own settings."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QTime
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget

from ..core.language import shown, unit
from ..core.settings import LIMITS
from .bridge import Bridge
from .widgets import Group, Line, Panel, Switch, button, label


class NoWheel:
    """Scrolling the page must never change a value the pointer happens to be over."""

    def wheelEvent(self, evtQt: Any) -> None:
        """Lets the wheel scroll the page unless this field was clicked first."""
        if self.hasFocus():  # type: ignore[attr-defined]
            super().wheelEvent(evtQt)  # type: ignore[misc]
        else:
            evtQt.ignore()


class Number(NoWheel, QSpinBox):
    """A field for a whole number."""

    pass


class Decimal(NoWheel, QDoubleSpinBox):
    """A field for a decimal number."""

    def textFromValue(self, dblValue: float) -> str:
        """Shows 1.5 and 2 instead of 1.50 and 2.00."""
        strText = super().textFromValue(dblValue)
        strPoint = self.locale().decimalPoint()
        return strText.rstrip("0").rstrip(strPoint) if strPoint in strText else strText


class Choice(NoWheel, QComboBox):
    """A drop-down list."""

    pass


class Form(Group):
    """A group whose rows save themselves."""

    def __init__(
        self,
        objBridge: Bridge,
        strTitle: str = "",
        strText: str = "",
        *,
        blnPlain: bool = False,
        fncDraft: Callable[[], object] | None = None,
    ) -> None:
        """Starts an empty group whose fields save by themselves.

        With ``fncDraft`` they only change the copy they were given. That function is told, and a button saves it later.
        """
        super().__init__(strTitle, strText, blnPlain=blnPlain)
        self.objBridge = objBridge
        self._fncDraft = fncDraft

    def _set(self, objTarget: Any, strName: str, varValue: Any, fncAfter: Callable[[Any], None] | None) -> None:
        """Keeps a changed setting and saves it."""
        if getattr(objTarget, strName) == varValue:
            return
        setattr(objTarget, strName, varValue)
        if self._fncDraft is not None:
            self._fncDraft()
        else:
            self.objBridge.save_soon()
        if fncAfter is not None:
            fncAfter(varValue)

    def switch(
        self, strTitle: str, strText: str, objTarget: Any, strName: str, fncAfter: Callable[[Any], None] | None = None
    ) -> Switch:
        """Adds a switch for one setting."""
        chkItem = Switch(strTitle, bool(getattr(objTarget, strName)))
        chkItem.toggled.connect(lambda blnOn: self._set(objTarget, strName, blnOn, fncAfter))
        self.add(Line(strTitle, strText, chkItem))
        return chkItem

    def number(
        self, strTitle: str, strText: str, objTarget: Any, strName: str, strUnit: str = "", *, strZero: str = ""
    ) -> Number | Decimal:
        """Adds a number field for one setting, with the limits of that setting."""
        dblLow, dblHigh = LIMITS[(type(objTarget), strName)]
        varValue = getattr(objTarget, strName)
        numItem: Number | Decimal
        if isinstance(varValue, float):
            numItem = Decimal()
            numItem.setDecimals(1)
            numItem.setSingleStep(0.5)
            numItem.setRange(dblLow, dblHigh)
        else:
            numItem = Number()
            numItem.setRange(int(dblLow), int(dblHigh))
        if strUnit:
            # One minute, two minutes.
            strNoun, _, strRest = strUnit.partition(" ")
            strSingle = f"{strNoun.removesuffix('s')} {strRest}".strip()

            def name_unit(varNew: float) -> None:
                """Writes the unit in the form that fits the number."""
                numItem.setSuffix(unit(strSingle if varNew == 1 else strUnit))

            name_unit(varValue)
            numItem.valueChanged.connect(name_unit)
        if strZero:
            numItem.setSpecialValueText(shown(strZero))
        numItem.setValue(varValue)
        numItem.setFixedWidth(172)
        numItem.setKeyboardTracking(False)
        numItem.valueChanged.connect(lambda varNew: self._set(objTarget, strName, varNew, None))
        self.add(Line(strTitle, strText, numItem))
        return numItem

    def text(
        self,
        strTitle: str,
        strText: str,
        objTarget: Any,
        strName: str,
        strHint: str = "",
        *,
        blnWide: bool = False,
        intLimit: int = 500,
    ) -> QLineEdit:
        """Adds a text field for one setting."""
        txtItem = QLineEdit(str(getattr(objTarget, strName)))
        txtItem.setPlaceholderText(shown(strHint))
        txtItem.setMaxLength(intLimit)
        txtItem.editingFinished.connect(lambda: self._set(objTarget, strName, txtItem.text().strip(), None))
        if not blnWide:
            txtItem.setFixedWidth(270)
        self.add(Line(strTitle, strText, txtItem, blnStacked=blnWide))
        return txtItem

    def choice(
        self,
        strTitle: str,
        strText: str,
        objTarget: Any,
        strName: str,
        lstOptions: Sequence[tuple[str, str]],
        fncAfter: Callable[[Any], None] | None = None,
    ) -> Choice:
        """Adds a drop-down list for one setting."""
        cboItem = Choice()
        for strValue, strWords in lstOptions:
            cboItem.addItem(shown(strWords), strValue)
        cboItem.setCurrentIndex(max(0, cboItem.findData(getattr(objTarget, strName))))
        cboItem.setMinimumWidth(200)
        cboItem.currentIndexChanged.connect(lambda _intIndex: self._set(objTarget, strName, cboItem.currentData(), fncAfter))
        self.add(Line(strTitle, strText, cboItem))
        return cboItem

    def secret(self, strTitle: str, strText: str, strName: str, strHint: str = "") -> QLineEdit:
        """Never shows a saved secret again. It can only be replaced or removed."""
        objSecrets = self.objBridge.objEngine.objSecrets
        wgtBox = QWidget()
        layMain = QHBoxLayout(wgtBox)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        txtItem = QLineEdit()
        txtItem.setEchoMode(QLineEdit.EchoMode.Password)
        txtItem.setMaxLength(1000)
        txtItem.setAccessibleName(shown(strTitle))
        btnSave, btnRemove = button("Save"), button("Remove")

        def show() -> None:
            """Shows whether something is saved, but never what."""
            blnSaved = objSecrets.has(strName)
            txtItem.setPlaceholderText(shown("Saved. Paste a new one to replace it." if blnSaved else strHint))
            btnRemove.setVisible(blnSaved)
            btnSave.setEnabled(bool(txtItem.text().strip()))

        def store(strValue: str) -> None:
            """Keeps the new value, or removes it when it is empty."""
            if not self.objBridge.attempt(lambda: objSecrets.set(strName, strValue)):
                return
            txtItem.clear()
            self.objBridge.save_soon()
            show()

        txtItem.textChanged.connect(lambda _strText: btnSave.setEnabled(bool(txtItem.text().strip())))
        txtItem.returnPressed.connect(lambda: store(txtItem.text().strip()) if txtItem.text().strip() else None)
        btnSave.clicked.connect(lambda: store(txtItem.text().strip()))
        btnRemove.clicked.connect(lambda: store(""))
        layMain.addWidget(txtItem, 1)
        layMain.addWidget(btnSave)
        layMain.addWidget(btnRemove)
        show()
        self.add(Line(strTitle, strText, wgtBox, blnStacked=True))
        return txtItem

    def folder(
        self, strTitle: str, strText: str, strShown: str, fncPick: Callable[[str], None], strAction: str = "Change"
    ) -> QLineEdit:
        """Adds a folder with a button to choose another."""
        wgtBox = QWidget()
        layMain = QHBoxLayout(wgtBox)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        txtItem = QLineEdit(strShown)
        txtItem.setReadOnly(True)
        txtItem.setAccessibleName(shown(strTitle))

        def choose() -> None:
            """Asks for a folder and shows it."""
            strFolder = QFileDialog.getExistingDirectory(self.window(), shown(strTitle), txtItem.text())
            if strFolder:
                txtItem.setText(strFolder)
                fncPick(strFolder)

        layMain.addWidget(txtItem, 1)
        layMain.addWidget(button(strAction, choose))
        self.add(Line(strTitle, strText, wgtBox, blnStacked=True))
        return txtItem

    def file(self, strTitle: str, strText: str, objTarget: Any, strName: str, strKinds: str) -> QLineEdit:
        """Adds a file with buttons to choose one and to go without."""
        wgtBox = QWidget()
        layMain = QHBoxLayout(wgtBox)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        txtItem = QLineEdit(str(getattr(objTarget, strName)))
        txtItem.setReadOnly(True)
        txtItem.setPlaceholderText(shown("None"))
        txtItem.setAccessibleName(shown(strTitle))

        def keep(strFile: str) -> None:
            """Shows the file and saves it."""
            txtItem.setText(strFile)
            btnNone.setVisible(bool(strFile))
            self._set(objTarget, strName, strFile, None)

        def choose() -> None:
            """Asks for a file."""
            strFile, _strKind = QFileDialog.getOpenFileName(self.window(), shown(strTitle), txtItem.text(), strKinds)
            if strFile:
                keep(strFile)

        btnNone = button("Remove", lambda: keep(""))
        btnNone.setVisible(bool(txtItem.text()))
        layMain.addWidget(txtItem, 1)
        layMain.addWidget(button("Choose", choose))
        layMain.addWidget(btnNone)
        self.add(Line(strTitle, strText, wgtBox, blnStacked=True))
        return txtItem


class Fold(Panel):
    """Something that can be on or off: its switch, and its choices only while it is on."""

    def __init__(
        self, objBridge: Bridge, strTitle: str, strText: str, blnOn: bool, fncChanged: Callable[[bool], None]
    ) -> None:
        """Starts a group that opens when its switch is on."""
        super().__init__()
        self.objBridge = objBridge
        self.chkPower = Switch(strTitle, blnOn)
        self.chkPower.setAccessibleDescription(shown(strText))
        wgtHead = Line(strTitle, strText, self.chkPower)
        wgtHead.lblName.setProperty("role", "fold")
        self.add(wgtHead)
        self.pnlInside = Form(objBridge, blnPlain=True)
        self.pnlInside.setVisible(blnOn)
        self.add(self.pnlInside, blnJoined=True)

        def flip(blnNow: bool) -> None:
            """Opens or closes the group and passes on the choice."""
            fncChanged(blnNow)
            self.pnlInside.setVisible(blnNow)
            objBridge.save_soon()

        self.chkPower.toggled.connect(flip)

    def show_as(self, blnOn: bool) -> None:
        """Shows the switch as it is now, when something else than a click changed it."""
        if self.chkPower.isChecked() != blnOn:
            self.chkPower.blockSignals(True)
            self.chkPower.setChecked(blnOn)
            self.chkPower.dblPlace = float(blnOn)
            self.chkPower.blockSignals(False)
        self.pnlInside.setVisible(blnOn)


class FeatureForm(Fold):
    """An optional part of the app."""

    def __init__(
        self, objBridge: Bridge, strFeatureId: str, fncAfter: Callable[[bool], None] | None = None, strTitle: str = ""
    ) -> None:
        """Starts the group for one feature, with the words from the list of features."""
        from ..core import account
        from ..core.features import BY_ID

        objFeature = BY_ID[strFeatureId]
        dicFeatures = objBridge.objEngine.settings.dicFeatures

        def flip(blnOn: bool) -> None:
            """Turns the feature on or off."""
            dicFeatures[strFeatureId] = blnOn
            if fncAfter is not None:
                fncAfter(blnOn)

        super().__init__(
            objBridge, strTitle or objFeature.strTitle, objFeature.strHelp, bool(dicFeatures.get(strFeatureId)), flip
        )
        self._fncRefusal = lambda: account.refusal(objBridge.objEngine, objFeature.strSwitch)
        self.lblClosed = label("", "warn")
        self._say_closed()
        self.add(self.lblClosed, blnJoined=True)
        # It belongs right below the switch.
        self._layColumn.removeWidget(self.lblClosed)
        self._layColumn.insertWidget(1, self.lblClosed)

    def _say_closed(self) -> None:
        """Says why this part does not work at the moment, whether it is on or not."""
        strRefusal = self._fncRefusal()
        self.lblClosed.setText(shown(strRefusal))
        self.lblClosed.setVisible(bool(strRefusal))

    def showEvent(self, evtShown: QShowEvent) -> None:
        """Looks again each time it comes into view."""
        self._say_closed()
        super().showEvent(evtShown)


class Steps(Group):
    """Things to do in order."""

    def __init__(self, strTitle: str, lstSteps: Sequence[str]) -> None:
        """Shows numbered steps."""
        super().__init__(strTitle)
        for intNumber, strWords in enumerate(lstSteps, 1):
            lblCount = label(str(intNumber), "reading", blnWrap=False)
            lblCount.setFixedWidth(22)
            self.add_row(lblCount, label(strWords), intSpacing=10, blnJoined=False).setStretch(1, 1)


class Lines(QWidget):
    """An editable list, one item to a row."""

    def __init__(self, lstItems: Sequence[str], strHint: str, fncChanged: Callable[[list[str]], None], strAdd: str) -> None:
        """Starts a list of text fields that can grow and shrink."""
        super().__init__()
        self._strHint = strHint
        self._fncChanged = fncChanged
        layOuter = QVBoxLayout(self)
        layOuter.setContentsMargins(0, 0, 0, 0)
        layOuter.setSpacing(6)
        self._layRows = QVBoxLayout()
        self._layRows.setSpacing(6)
        layOuter.addLayout(self._layRows)
        self._lstFields: list[QLineEdit] = []
        for strItem in lstItems:
            self._add(strItem)
        btnMore = button(strAdd, lambda: self._add("").setFocus())
        layLine = QHBoxLayout()
        layLine.addWidget(btnMore)
        layLine.addStretch(1)
        layOuter.addLayout(layLine)

    def _add(self, strText: str) -> QLineEdit:
        """Adds one field with a button to remove it."""
        wgtBox = QWidget()
        layMain = QHBoxLayout(wgtBox)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        txtField = QLineEdit(strText)
        txtField.setPlaceholderText(shown(self._strHint))
        txtField.setAccessibleName(shown(self._strHint))
        txtField.setMaxLength(300)
        txtField.editingFinished.connect(self._tell)

        def remove() -> None:
            """Removes this field."""
            self._lstFields.remove(txtField)
            wgtBox.setParent(None)
            wgtBox.deleteLater()
            self._tell()

        layMain.addWidget(txtField, 1)
        layMain.addWidget(button("Remove", remove))
        self._layRows.addWidget(wgtBox)
        self._lstFields.append(txtField)
        return txtField

    def _tell(self) -> None:
        """Passes on every line that is not empty."""
        self._fncChanged([strText for txtField in self._lstFields if (strText := txtField.text().strip())])


def to_time(strText: str) -> QTime:
    """Turns a text such as 04:00 into a time for the field."""
    dtmValue = QTime.fromString(strText, "HH:mm")
    return dtmValue if dtmValue.isValid() else QTime(4, 0)
