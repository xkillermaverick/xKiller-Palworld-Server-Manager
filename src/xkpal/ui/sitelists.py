"""The lists of the control panel: accounts, blocked addresses and plug-ins."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QDate, QDateTime, QTime
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDateEdit, QFileDialog, QLineEdit, QMenu, QWidget

from ..core import text
from ..core.access import BY_ID
from ..core.language import Name, shown
from ..core.site.people import SHORTEST, Member, SiteError, check_password
from ..core.site.shield import name, networks
from .people import role_name, role_picker
from .widgets import Ask, Group, Line, Switch, button, label, row

if TYPE_CHECKING:
    from ..core.site.host import Host
    from .ownsite import OwnSite


class _Changing(Group):
    """A list that is only built again when something in it changed, so that nobody's click gets lost."""

    def __init__(self, pnlSite: OwnSite, strTitle: str, strText: str = "") -> None:
        """Starts empty."""
        super().__init__(strTitle, strText)
        self.pnlSite, self.frmWindow, self.objBridge = pnlSite, pnlSite.frmWindow, pnlSite.objBridge
        self._tupShown: tuple[object, ...] | None = None

    def _changed(self, itrNow: Iterable[object]) -> bool:
        """Says if the list has to be built again, and empties it then."""
        tupNow = tuple(itrNow)
        if tupNow == self._tupShown:
            return False
        self._tupShown = tupNow
        self.empty()
        return True


class Accounts(_Changing):
    """Who may sign in to the site, and what each of them may do there."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts with nobody until the site is open."""
        super().__init__(pnlSite, "People who can sign in", "Roles are made under Bots and commands.")

    def show_accounts(self, *, blnAgain: bool = False) -> None:
        """Shows every account."""
        objHost = self.pnlSite.objHost
        if objHost is None:
            return
        if blnAgain:
            self._tupShown = None
        lstAll = [objOne for objOne in objHost.objPeople.everyone() if not objOne.strCustomer]
        lstRoles = [(objRole.strId, objRole.strName) for objRole in self.frmWindow.objEngine.settings.objAccess.lstRoles]
        lstNow = [
            (
                objOne.strId,
                objOne.strRole,
                objOne.blnStopped,
                objOne.dblEnds,
                objOne.two_step,
                bool(objOne.strProof or objOne.strCompany),
                self._seen(objOne),
            )
            for objOne in lstAll
        ]
        if not self._changed((True, *lstNow, *lstRoles)):
            return
        if not lstAll:
            self.add(label("Start with your own account.", "soft"))
            self.add_row(button("Create account", self._first, "primary"), 1)
            return
        for objOne in lstAll:
            self._account(objOne)
        self.add_row(button("Invite", self._invite, "primary"), 1, blnJoined=False)

    @staticmethod
    def _seen(objOne: Member) -> str:
        """When somebody was here last, for the line under the name."""
        return text.when(objOne.dblSeen, blnInside=True) if objOne.dblSeen else ""

    def _account(self, objOne: Member) -> None:
        """One account with its list and what can be done with it."""
        if objOne.blnStopped:
            strNote = "Suspended."
        elif objOne.out:
            strNote = "Access has ended."
        elif not (objOne.strProof or objOne.strCompany):
            strNote = "Invited."
        else:
            strNote = f"Last seen {self._seen(objOne)}." if objOne.dblSeen else "Not here yet."
            strNote += " Two-step sign-in is on." if objOne.two_step else ""
        if objOne.dblEnds and not objOne.out:
            strNote += f" Access until {text.when(objOne.dblEnds, blnInside=True)}."
        cboRole = role_picker(self.frmWindow, objOne.strRole)
        cboRole.currentIndexChanged.connect(lambda _intIndex: self._give(objOne, cboRole.currentData()))
        btnMore = button("More")
        btnMore.setAccessibleName(shown(f"More about {objOne.strName}"))
        mnuMore = QMenu(btnMore)
        mnuMore.addAction(shown("Reset password"), lambda: self._again(objOne))
        mnuMore.addAction(shown("Allow" if objOne.blnStopped else "Suspend"), lambda: self._stop(objOne))
        mnuMore.addAction(shown("Last day"), lambda: self._until(objOne))
        mnuMore.addSeparator()
        mnuMore.addAction(shown("Remove"), lambda: self._remove(objOne))
        btnMore.setMenu(mnuMore)
        wgtBoth = QWidget()
        wgtBoth.setLayout(row(cboRole, btnMore))
        wgtBoth.layout().setContentsMargins(0, 0, 0, 0)
        self.add(Line(Name(objOne.strName), strNote, wgtBoth))

    def _first(self) -> None:
        """Makes the owner's account. The password is typed here, on this computer."""
        objDialog = Ask(self.frmWindow, "Your account", "You can do everything on the site with it.", "Create")
        txtName, txtWord, txtAgain = QLineEdit(), QLineEdit(), QLineEdit()
        for strTitle, txtField in (("Name", txtName), ("Password", txtWord), ("Repeat password", txtAgain)):
            lblTitle = label(strTitle, "name")
            lblTitle.setBuddy(txtField)
            txtField.setAccessibleName(shown(strTitle))
            txtField.setMaxLength(200)
            objDialog.layFields.addWidget(lblTitle)
            objDialog.layFields.addWidget(txtField)
            objDialog.layFields.addSpacing(6)
        for txtField in (txtWord, txtAgain):
            txtField.setEchoMode(QLineEdit.EchoMode.Password)
        txtWord.setPlaceholderText(shown(f"At least {SHORTEST} characters"))

        def check() -> None:
            """Only closes when the account can be made."""
            strWrong = ""
            try:
                if len(txtName.text().strip()) < 2:
                    raise SiteError("Enter a name.")
                check_password(txtWord.text(), txtName.text().strip())
            except SiteError as excError:
                strWrong = str(excError)
            if not strWrong and txtWord.text() != txtAgain.text():
                strWrong = "The two passwords are not the same."
            if not strWrong:
                objDialog.accept()
                return
            objDialog.lblProblem.setText(shown(strWrong))
            objDialog.lblProblem.show()

        objDialog.btnGo.clicked.disconnect()
        objDialog.btnGo.clicked.connect(check)
        txtName.setFocus()
        if objDialog.exec():
            strName, strWord = txtName.text().strip(), txtWord.text()
            self._work(
                lambda objHost: objHost.objPeople.add(strName, "owner", strWord),
                lambda _varMade: self._done(f"{strName} can sign in now.", f"Control panel: {strName}", "Account created"),
            )

    def _invite(self) -> None:
        """Asks who it is and what they may do, and makes a link for them."""
        objDialog = Ask(self.frmWindow, "Invite", "They choose their own password with the link.", "Create link")
        txtName, cboRole = QLineEdit(), role_picker(self.frmWindow, "viewer")
        txtName.setMaxLength(40)
        for strTitle, wgtField in (("Name", txtName), ("Role", cboRole)):
            lblTitle = label(strTitle, "name")
            lblTitle.setBuddy(wgtField)
            wgtField.setAccessibleName(shown(strTitle))
            objDialog.layFields.addWidget(lblTitle)
            objDialog.layFields.addWidget(wgtField)
            objDialog.layFields.addSpacing(6)
        txtName.setFocus()
        if objDialog.exec():
            strName, strRole = txtName.text(), cboRole.currentData()

            def made(varMade: Any) -> None:
                """Shows the link."""
                self._done("", f"{varMade[0].strName} was invited to the control panel", role_name(self.frmWindow, strRole))
                self._link(varMade[0].strName, varMade[1])

            self._work(lambda objHost: objHost.objPeople.add(strName, strRole), made)

    def _link(self, strName: str, strInvite: str) -> None:
        """Shows an invitation, which cannot be shown again later."""
        if self.pnlSite.objHost is None:
            return
        strLink = f"{self.pnlSite.objHost.address()}/control#invite={strInvite}"
        objDialog = Ask(self.frmWindow, f"A link for {strName}", "It works once and for 7 days.", "Copy")
        txtLink = QLineEdit(strLink)
        txtLink.setReadOnly(True)
        txtLink.setAccessibleName(shown("Invite link"))
        txtLink.setCursorPosition(0)
        objDialog.layFields.addWidget(txtLink)
        objDialog.btnBack.setText(shown("Close"))
        if objDialog.exec():
            QGuiApplication.clipboard().setText(strLink)
            self.frmWindow.say("The link was copied.", "good")

    def _again(self, objOne: Member) -> None:
        """A new link for somebody who lost the password or the phone."""
        self._work(
            lambda objHost: objHost.objPeople.invite_again(objOne.strId),
            lambda strInvite: (
                self._done("", f"{objOne.strName} was invited again"),
                self._link(objOne.strName, strInvite),
            ),
        )

    def _give(self, objOne: Member, strRole: str) -> None:
        """Gives somebody another role."""
        self._work(
            lambda objHost: objHost.objPeople.set_role(objOne.strId, strRole),
            lambda _varNone: self._done(
                "", f"Control panel: {objOne.strName}", f"Role now: {role_name(self.frmWindow, strRole)}"
            ),
        )

    def _stop(self, objOne: Member) -> None:
        """Keeps somebody out for now, or lets them in again."""
        blnStopped = not objOne.blnStopped
        strName = objOne.strName
        strWords = f"{strName} is blocked from the control panel" if blnStopped else f"{strName} may use the control panel"
        self._work(
            lambda objHost: objHost.objPeople.stop(objOne.strId, blnStopped),
            lambda _varNone: self._done("", strWords),
        )

    def _until(self, objOne: Member) -> None:
        """Asks for the last day somebody may come in, or lets them stay."""
        objDialog = Ask(self.frmWindow, f"Access of {objOne.strName}", "", "Save")
        chkEnds, dtmLast = Switch("Access ends"), QDateEdit()
        dtmLast.setCalendarPopup(True)
        dtmLast.setMinimumDate(QDate.currentDate())
        dtmLast.setAccessibleName(shown("Last day"))
        dtmLast.setDate(QDateTime.fromSecsSinceEpoch(int(objOne.dblEnds or time.time() + 30 * 86400)).date())
        chkEnds.setChecked(bool(objOne.dblEnds))
        dtmLast.setEnabled(chkEnds.isChecked())
        chkEnds.toggled.connect(dtmLast.setEnabled)
        objDialog.layFields.addWidget(Line("Access ends", "", chkEnds))
        objDialog.layFields.addWidget(Line("Last day", "", dtmLast))
        if not objDialog.exec():
            return
        dblEnds = float(QDateTime(dtmLast.date(), QTime(23, 59, 59)).toSecsSinceEpoch()) if chkEnds.isChecked() else 0.0
        self._work(
            lambda objHost: objHost.objPeople.ends(objOne.strId, dblEnds),
            lambda _varNone: self._done(
                "",
                f"Control panel: {objOne.strName}",
                f"Access ends: {text.when(dblEnds)}" if dblEnds else "Access does not end",
            ),
        )

    def _remove(self, objOne: Member) -> None:
        """Removes an account after asking."""
        strText = "You can invite them again later."
        if Ask.sure(self.frmWindow, f"Remove {objOne.strName}?", strText, "Remove", blnDanger=True):
            self._work(
                lambda objHost: objHost.objPeople.remove(objOne.strId),
                lambda _varNone: self._done("", f"{objOne.strName} was removed from the control panel"),
            )

    def _work(self, fncWork: Callable[[Host], Any], fncDone: Callable[[Any], object]) -> None:
        """Does something with the accounts, away from the window."""
        objHost = self.pnlSite.objHost
        if objHost is None:
            self.frmWindow.say("Turn the website on first.", "warn")
            return
        self.objBridge.run(
            lambda: fncWork(objHost), lambda varMade: fncDone(varMade), fncEnded=lambda: self.show_accounts(blnAgain=True)
        )

    def _done(self, strSaid: str, strTitle: str, strDetail: str = "") -> None:
        """Writes it down and shows the list again."""
        self.pnlSite.note(strTitle, strDetail)
        if strSaid:
            self.frmWindow.say(strSaid, "good")


class Blocked(_Changing):
    """The addresses that are kept out now."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts empty."""
        super().__init__(pnlSite, "Blocked now")

    def show_blocks(self) -> None:
        """Shows every address with the reason."""
        objHost = self.pnlSite.objHost
        lstBlocks = objHost.objShield.blocks() if objHost is not None else []
        if not self._changed((True, *((objOne.strNetwork, objOne.dblUntil) for objOne in lstBlocks))):
            return
        if not lstBlocks:
            self.add(label("Nobody.", "soft"))
        for objOne in lstBlocks[:50]:
            strText = f"{objOne.strWhy}. Until {text.when(objOne.dblUntil, blnInside=True)}."
            strShown = name(networks([objOne.strNetwork])[0])
            self.add(Line(strShown, strText, button("Unblock", lambda strOne=objOne.strNetwork: self._lift(strOne))))
        if len(lstBlocks) > 50:
            self.add(label(f"And {len(lstBlocks) - 50} more.", "soft"))

    def _lift(self, strNetwork: str) -> None:
        """Lets an address in again."""
        objHost = self.pnlSite.objHost
        if objHost is not None and objHost.objShield.lift(strNetwork):
            self.pnlSite.note(f"{name(networks([strNetwork])[0])} may use the control panel again")
        self.show_blocks()


class PluginList(_Changing):
    """Pages that other people made for the site."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts empty."""
        super().__init__(
            pnlSite,
            "Plug-ins",
            "Extra pages for the site. They cannot see passwords.",
        )

    def show_plugins(self) -> None:
        """Shows every plug-in with what it wants to do."""
        objHost = self.pnlSite.objHost
        lstAll = objHost.objPlugins.all() if objHost is not None else []
        if not self._changed((True, *((objOne.strId, objOne.strVersion, *objOne.lstRights) for objOne in lstAll))):
            return
        if not lstAll:
            self.add(label("There are none yet.", "soft"))
        for objOne in lstAll:
            strRights = ", ".join(BY_ID[strRight].strTitle for strRight in objOne.lstRights) or "Nothing on the server"
            strBy = " ".join(filter(None, (objOne.strVersion, f"by {objOne.strAuthor}" if objOne.strAuthor else "")))
            strText = "\n".join(filter(None, (strBy, objOne.strHelp, f"It can: {strRights}")))
            self.add(Line(Name(objOne.strName), strText, button("Remove", lambda objOne=objOne: self._remove(objOne))))
        self.add_row(button("Add plug-in", self._add), 1, blnJoined=False)

    def _add(self) -> None:
        """Asks for the file of a plug-in and adds it."""
        from pathlib import Path

        strFile, _strKind = QFileDialog.getOpenFileName(
            self.frmWindow, shown("Add plug-in"), "", "Plug-ins (*.zip plugin.json)"
        )
        objHost = self.pnlSite.objHost
        if strFile and objHost is not None:
            self.objBridge.run(
                lambda: objHost.objPlugins.add(Path(strFile)),
                lambda objNew: self.frmWindow.say(f"{objNew.strName} was added.", "good"),
                fncEnded=self.show_plugins,
            )

    def _remove(self, objOne: Any) -> None:
        """Removes a plug-in after asking."""
        objHost = self.pnlSite.objHost
        if objHost is not None and Ask.sure(
            self.frmWindow, f"Remove {objOne.strName}?", "Its page disappears from the site.", "Remove", blnDanger=True
        ):
            self.objBridge.run(lambda: objHost.objPlugins.remove(objOne.strId), fncEnded=self.show_plugins)
