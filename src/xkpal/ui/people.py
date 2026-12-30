"""Lists of people with what each of them may do, and the roles to choose from."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QGridLayout, QLineEdit, QWidget

from ..core import access
from ..core.access import Role
from ..core.events import Kind
from ..core.language import shown
from .forms import Choice
from .widgets import Ask, Group, Line, button, label, row

if TYPE_CHECKING:
    from .window import Window


def role_name(frmWindow: Window, strRole: str) -> str:
    """The name of a role, or that it is gone."""
    lstOwn = frmWindow.objEngine.settings.objAccess.lstRoles
    return next((objRole.strName for objRole in access.roles(lstOwn) if objRole.strId == strRole), "Deleted role")


def role_picker(frmWindow: Window, strNow: str) -> Choice:
    """A drop-down list with every role."""
    cboRole = Choice()
    for objRole in access.roles(frmWindow.objEngine.settings.objAccess.lstRoles):
        cboRole.addItem(shown(objRole.strName), objRole.strId)
    if strNow and cboRole.findData(strNow) < 0:
        # Somebody has a list that was removed. It allows nothing until another one is chosen.
        cboRole.addItem(shown("Deleted role"), strNow)
    cboRole.setCurrentIndex(max(0, cboRole.findData(strNow)))
    cboRole.setAccessibleName(shown("Role"))
    cboRole.setFixedWidth(172)
    return cboRole


class People(Group):
    """People, each with a role. Whatever is chosen here counts at once."""

    def __init__(
        self,
        frmWindow: Window,
        strTitle: str,
        strText: str,
        dicPeople: dict[str, str],
        dicNames: dict[str, str] | None = None,
        *,
        strNobody: str,
        strIdName: str,
        strIdHint: str,
        strAdd: str = "Add person",
        fncFits: Callable[[str], bool] = bool,
        strWrong: str = "",
        fncOffers: Callable[[], Mapping[str, str]] | None = None,
    ) -> None:
        """Shows who is on the list. ``fncOffers`` gives people who are known already, so nobody has to type an ID."""
        super().__init__(strTitle, strText)
        self.frmWindow, self.strTitle = frmWindow, strTitle
        self.dicPeople, self.dicNames = dicPeople, dicNames if dicNames is not None else {}
        self.strNobody, self.strIdName, self.strIdHint, self.strAdd = strNobody, strIdName, strIdHint, strAdd
        self.fncFits, self.strWrong, self.fncOffers = fncFits, strWrong, fncOffers
        self._tupShown: tuple[object, ...] | None = None
        self.show_people()

    def show_people(self) -> None:
        """Shows the list again when something in it changed."""
        dicOffers = {strId: strName for strId, strName in self._offers().items() if strId not in self.dicPeople}
        lstRoles = access.roles(self.frmWindow.objEngine.settings.objAccess.lstRoles)
        tupNow = (
            tuple(self.dicPeople.items()),
            tuple(self.dicNames.items()),
            tuple(dicOffers.items()),
            tuple((objRole.strId, objRole.strName) for objRole in lstRoles),
        )
        if tupNow == self._tupShown:
            return
        self._tupShown = tupNow
        self.empty()
        if not self.dicPeople:
            self.add(label(self.strNobody, "soft"))
        for strId, strRole in self.dicPeople.items():
            self._person(strId, strRole)
        for strId, strName in dicOffers.items():
            btnAllow = button("Allow", lambda strId=strId, strName=strName: self._ask(strId, strName))
            self.add(Line(strName or strId, f"Asked for access. {_capital(self.strIdName)}: {strId}", btnAllow))
        self.add_row(button(self.strAdd, self._ask), 1, blnJoined=False)

    def _offers(self) -> Mapping[str, str]:
        """People who are known and could be added."""
        return self.fncOffers() if self.fncOffers is not None else {}

    def _person(self, strId: str, strRole: str) -> None:
        """One person with their role."""
        strName = self.dicNames.get(strId, "")
        cboRole = role_picker(self.frmWindow, strRole)
        cboRole.currentIndexChanged.connect(lambda _intIndex: self._keep(strId, cboRole.currentData()))
        btnRemove = button("Remove", lambda: self._remove(strId))
        wgtBoth = QWidget()
        wgtBoth.setLayout(row(cboRole, btnRemove))
        wgtBoth.layout().setContentsMargins(0, 0, 0, 0)
        self.add(Line(strName or strId, f"{_capital(self.strIdName)}: {strId}" if strName else "", wgtBoth))

    def _keep(self, strId: str, strRole: str, strName: str = "") -> None:
        """Gives somebody a role."""
        self.dicPeople[strId] = strRole
        if strName:
            self.dicNames[strId] = strName
        self._saved(strId, f"Role now: {role_name(self.frmWindow, strRole)}")

    def _remove(self, strId: str) -> None:
        """Takes somebody off the list. That is quick to undo, so it does not ask."""
        self._saved(strId, "Removed", fncChange=lambda: self.dicPeople.pop(strId, None))
        self.dicNames.pop(strId, None)
        self.show_people()

    def _saved(self, strId: str, strWords: str, fncChange: Callable[[], object] | None = None) -> None:
        """Writes the change down and saves it."""
        strName = self.dicNames.get(strId) or strId
        if fncChange is not None:
            fncChange()
        self.frmWindow.objBridge.attempt(
            lambda: self.frmWindow.objEngine.announce_event(Kind.PERSON, f"{self.strTitle}: {strName}", strWords)
        )
        self.frmWindow.objBridge.save_soon()
        self.show_people()

    def _ask(self, strId: str = "", strName: str = "") -> None:
        """Asks who it is and what they may do."""
        objDialog = Ask(self.frmWindow, self.strAdd, "", "Add")
        txtId, txtName = QLineEdit(strId), QLineEdit(strName)
        txtId.setPlaceholderText(shown(self.strIdHint))
        txtId.setReadOnly(bool(strId))
        txtId.setMaxLength(80)
        txtName.setMaxLength(60)
        cboRole = role_picker(self.frmWindow, "viewer")
        for strTitle, wgtField in ((_capital(self.strIdName), txtId), ("Name", txtName), ("Role", cboRole)):
            lblTitle = label(strTitle, "name")
            lblTitle.setBuddy(wgtField)
            wgtField.setAccessibleName(shown(strTitle))
            objDialog.layFields.addWidget(lblTitle)
            objDialog.layFields.addWidget(wgtField)
            objDialog.layFields.addSpacing(6)

        def check() -> None:
            """Only closes when the ID can be right."""
            if self.fncFits(txtId.text().strip()):
                objDialog.accept()
                return
            objDialog.lblProblem.setText(shown(self.strWrong or f"Enter the {self.strIdName}."))
            objDialog.lblProblem.show()

        objDialog.btnGo.clicked.disconnect()
        objDialog.btnGo.clicked.connect(check)
        (txtName if strId else txtId).setFocus()
        if objDialog.exec():
            self._keep(txtId.text().strip(), cboRole.currentData(), txtName.text().strip())


class RoleLists(Group):
    """The roles: four that are always there, and as many own ones as somebody wants."""

    def __init__(self, frmWindow: Window, fncAfter: Callable[[], None]) -> None:
        """Shows every list with what it allows."""
        super().__init__(
            "Roles",
            "Changes apply to everyone with the role.",
        )
        self.frmWindow, self.fncAfter = frmWindow, fncAfter
        self.lstOwn = frmWindow.objEngine.settings.objAccess.lstRoles
        self.show_lists()

    def show_lists(self) -> None:
        """Shows the lists again."""
        self.empty()
        for objRole in access.roles(self.lstOwn)[: len(access.BUILT_IN)]:
            wgtBoth = QWidget()
            wgtBoth.setLayout(
                row(
                    button("Rename", lambda objRole=objRole: self._rename(objRole)),
                    button("Copy", lambda objRole=objRole: self._edit(None, objRole)),
                )
            )
            wgtBoth.layout().setContentsMargins(0, 0, 0, 0)
            self.add(Line(objRole.strName, self._words(objRole), wgtBoth))
        for objRole in access.own(self.lstOwn):
            wgtBoth = QWidget()
            wgtBoth.setLayout(
                row(
                    button("Edit", lambda objRole=objRole: self._edit(objRole, objRole)),
                    button("Remove", lambda objRole=objRole: self._remove(objRole)),
                )
            )
            wgtBoth.layout().setContentsMargins(0, 0, 0, 0)
            self.add(Line(objRole.strName, self._words(objRole), wgtBoth))
        self.add_row(button("New role", lambda: self._edit(None, Role(lstRights=["view"]))), 1, blnJoined=False)

    @staticmethod
    def _words(objRole: Role) -> str:
        """What a list allows, in one sentence."""
        if set(objRole.lstRights) >= set(access.ALL):
            return "Everything."
        lstMissing = [objRight.strTitle for objRight in access.RIGHTS if objRight.strId not in objRole.lstRights]
        if len(lstMissing) < len(access.ALL) / 3:
            return f"Everything except: {_sentence(lstMissing)}."
        lstHas = [objRight.strTitle for objRight in access.RIGHTS if objRight.strId in objRole.lstRights]
        return f"{_sentence(lstHas, blnStart=True)}." if lstHas else "Nothing."

    def _rename(self, objRole: Role) -> None:
        """Gives one of the first four another name. Nothing typed brings the usual one back."""
        strUsual = next(objOne.strName for objOne in access.BUILT_IN if objOne.strId == objRole.strId)
        strName = Ask.words(self.frmWindow, "Rename role", "", "Save", objRole.strName, strUsual)
        lstOthers = [objOne.strName.casefold() for objOne in access.roles(self.lstOwn) if objOne.strId != objRole.strId]
        if strName is None or strName.casefold() in lstOthers:
            return
        self.lstOwn[:] = [objOne for objOne in self.lstOwn if objOne.strId != objRole.strId]
        if strName and strName != strUsual:
            self.lstOwn.append(Role(objRole.strId, strName[:40]))
        self._saved(f"Role {strName or strUsual}", "Renamed")

    def _edit(self, objOld: Role | None, objFrom: Role) -> None:
        """Asks for a name and what the list allows."""
        objDialog = Ask(self.frmWindow, "Edit role" if objOld else "New role", "", "Save")
        objDialog.setMinimumWidth(620)
        strStart = objFrom.strName if objOld or not objFrom.strName else f"{objFrom.strName} copy"
        txtName = QLineEdit(strStart)
        txtName.setPlaceholderText(shown("Role name"))
        txtName.setAccessibleName(shown("Role name"))
        txtName.setMaxLength(40)
        objDialog.layFields.addWidget(txtName)
        dicBoxes: dict[str, QCheckBox] = {}
        wgtHolder = QWidget()
        layGrid = QGridLayout(wgtHolder)
        layGrid.setContentsMargins(0, 8, 0, 0)
        layGrid.setHorizontalSpacing(28)
        layGrid.setVerticalSpacing(7)
        # Two columns: the server and the world on the left, everything else on the right.
        for intColumn, lstGroups in enumerate((("Server", "World"), ("Players", "Files", "App"))):
            intRow = 0
            for strGroup in lstGroups:
                layGrid.addWidget(label(strGroup, "name"), intRow, intColumn)
                for objRight in (objOne for objOne in access.RIGHTS if objOne.strGroup == strGroup):
                    intRow += 1
                    dicBoxes[objRight.strId] = chkRight = QCheckBox(shown(objRight.strTitle))
                    chkRight.setChecked(objRight.strId in objFrom.lstRights)
                    layGrid.addWidget(chkRight, intRow, intColumn)
                intRow += 1
        objDialog.layFields.addWidget(wgtHolder)

        def check() -> None:
            """Only closes when the list has a name of its own."""
            strName = txtName.text().strip().casefold()
            blnTaken = any(
                objRole is not objOld and objRole.strName.casefold() == strName for objRole in access.roles(self.lstOwn)
            )
            if strName and not blnTaken:
                objDialog.accept()
                return
            objDialog.lblProblem.setText(
                shown("There is already a list with that name." if strName else "Give the list a name.")
            )
            objDialog.lblProblem.show()

        objDialog.btnGo.clicked.disconnect()
        objDialog.btnGo.clicked.connect(check)
        txtName.setFocus()
        if not objDialog.exec():
            return
        objRole = objOld
        if objRole is None:
            objRole = Role(access.new_id(txtName.text(), (objOne.strId for objOne in self.lstOwn)))
            self.lstOwn.append(objRole)
        objRole.strName = txtName.text().strip()
        objRole.lstRights = [strId for strId, chkRight in dicBoxes.items() if chkRight.isChecked()]
        self._saved(f"Role {objRole.strName}", self._words(objRole))

    def _remove(self, objRole: Role) -> None:
        """Removes a list. Whoever had it may do nothing until they get another one."""
        if Ask.sure(
            self.frmWindow,
            f"Remove {objRole.strName}?",
            "People with this role lose access until you give them another one.",
            "Remove",
            blnDanger=True,
        ):
            self.lstOwn.remove(objRole)
            self._saved(f"Role {objRole.strName}", "Removed")

    def _saved(self, strWhat: str, strWords: str) -> None:
        """Writes the change down, saves it and shows it everywhere on the page."""
        self.frmWindow.objBridge.attempt(lambda: self.frmWindow.objEngine.announce_event(Kind.PERSON, strWhat, strWords))
        self.frmWindow.objBridge.save_soon()
        self.show_lists()
        self.fncAfter()


def _capital(strWords: str) -> str:
    """The same words with a capital at the start."""
    return strWords[:1].upper() + strWords[1:]


def _sentence(lstTitles: list[str], *, blnStart: bool = False) -> str:
    """Several rights as one sentence."""
    lstWords = [strTitle[0].lower() + strTitle[1:] for strTitle in lstTitles]
    strAll = ", ".join(lstWords)
    return strAll[0].upper() + strAll[1:] if blnStart else strAll
