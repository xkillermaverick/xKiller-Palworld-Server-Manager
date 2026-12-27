"""Other managers that may look after this server: the switch, the code that lets one in, and what each of them may do."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMenu, QPlainTextEdit, QWidget

from ..core import addresses, text
from ..core.language import Name, shown
from ..core.linked.code import LinkCode
from .forms import Fold
from .people import role_name, role_picker
from .widgets import Ask, Line, Panel, button, label, row

if TYPE_CHECKING:
    from ..core.site.host import Host
    from ..core.site.managers import Manager
    from .ownsite import OwnSite

ONLY_HERE = "Only this computer can reach the site now. Open it for this network on the tab Address first."
MOST_ADDRESSES = 6


def addresses_of(objHost: Host) -> tuple[str, ...]:
    """Every address the other manager can try: the names the user gave, and this computer's own number."""
    strWay = "https" if objHost.options.blnSecure else "http"
    lstAll = [objHost.address()]
    if objHost.options.strReach != "here":
        for strName in (*objHost.options.lstNames, addresses.home()):
            if strName := strName.strip():
                strShown = f"[{strName}]" if ":" in strName else strName
                lstAll.append(f"{strWay}://{strShown}:{objHost.options.intPort}")
    return tuple(dict.fromkeys(lstAll))[:MOST_ADDRESSES]


class LinkedManagers(Fold):
    """The managers on other computers that may look after this server."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts with the switch. The list follows when the site is open."""
        self.pnlSite, self.frmWindow = pnlSite, pnlSite.frmWindow
        objOptions = pnlSite.objOptions
        super().__init__(
            pnlSite.objBridge,
            "Other managers",
            "This app on another computer can show this server on its page Servers, and do what its permission list allows.",
            objOptions.blnManagers,
            lambda blnOn: setattr(objOptions, "blnManagers", blnOn),
        )
        self.lblHere = label(ONLY_HERE, "warn")
        self.pnlInside.add(self.lblHere, blnJoined=True)
        self.pnlList = Panel(blnPlain=True)
        self.pnlInside.add(self.pnlList, blnJoined=True)
        self._varShown: object = None

    def show_managers(self) -> None:
        """Shows every linked manager. The list is only built again when something in it changed."""
        objHost = self.pnlSite.objHost
        if objHost is None:
            return
        self.lblHere.setVisible(objHost.options.strReach == "here")
        lstAll = objHost.objManagers.everyone()
        lstRoles = [(objRole.strId, objRole.strName) for objRole in self.frmWindow.objEngine.settings.objAccess.lstRoles]
        varNow = [(objOne.strId, objOne.strRole, objOne.blnStopped, self._note(objOne)) for objOne in lstAll], lstRoles
        if varNow == self._varShown:
            return
        self._varShown = varNow
        self.pnlList.empty()
        for objOne in lstAll:
            self._manager(objHost, objOne)
        self.pnlList.add_row(button("Let another manager connect", self._offer, "primary"), 1, blnJoined=False)

    @staticmethod
    def _note(objOne: Manager) -> str:
        """How it is with one of them, for the line under its name."""
        if objOne.blnStopped:
            return "Kept out for now."
        # One that is connected is heard all the time, so the exact minute would only make the line flicker.
        strWhen = (
            "Connected" if time.time() - objOne.dblSeen < 180 else f"Last here {text.when(objOne.dblSeen, blnInside=True)}"
        )
        return f"{strWhen}, from {objOne.strAddress}." if objOne.strAddress else f"{strWhen}."

    def _manager(self, objHost: Host, objOne: Manager) -> None:
        """One of them, with its list and what can be done with it."""
        cboRole = role_picker(self.frmWindow, objOne.strRole)
        cboRole.currentIndexChanged.connect(lambda _intIndex: self._give(objHost, objOne, cboRole.currentData()))
        btnMore = button("More")
        btnMore.setAccessibleName(shown(f"More about {objOne.strName}"))
        mnuMore = QMenu(btnMore)
        mnuMore.addAction(
            shown("Let in again" if objOne.blnStopped else "Keep out for now"), lambda: self._stop(objHost, objOne)
        )
        mnuMore.addSeparator()
        mnuMore.addAction(shown("End the link"), lambda: self._remove(objHost, objOne))
        btnMore.setMenu(mnuMore)
        wgtBoth = QWidget()
        layBoth = row(cboRole, btnMore)
        layBoth.setContentsMargins(0, 0, 0, 0)
        wgtBoth.setLayout(layBoth)
        self.pnlList.add(Line(Name(objOne.strName), self._note(objOne), wgtBoth))

    # Letting one in

    def _offer(self) -> None:
        """Asks what the other manager may do, and makes a code for it."""
        objHost = self.pnlSite.objHost
        if objHost is None:
            self.frmWindow.say("Turn the site on first.", "warn")
            return
        objDialog = Ask(
            self.frmWindow,
            "Let another manager connect",
            "It can never do more here than its permission list allows. You can change the list later, or end the link.",
            "Make a code",
        )
        cboRole = role_picker(self.frmWindow, "admin")
        lblTitle = label("Permission list", "name")
        lblTitle.setBuddy(cboRole)
        objDialog.layFields.addWidget(lblTitle)
        objDialog.layFields.addWidget(cboRole)
        if objDialog.exec():
            strId, strSecret = objHost.objManagers.make_offer(cboRole.currentData())
            self._show_code(objHost, str(LinkCode(strId, strSecret, addresses_of(objHost))))

    def _show_code(self, objHost: Host, strCode: str) -> None:
        """Shows the code until it was used, and closes by itself then."""
        objDialog = Ask(
            self.frmWindow,
            "The code for the other manager",
            "There, open the page Servers, choose A server on another computer, and paste it. It works once, for ten "
            "minutes. Whoever has it can link a manager, so give it to nobody else.",
            "Copy",
        )
        txtCode = QPlainTextEdit(strCode)
        txtCode.setReadOnly(True)
        txtCode.setAccessibleName(shown("Code"))
        txtCode.setFixedHeight(96)
        objDialog.layFields.addWidget(txtCode)
        lblWait = label("Waiting for the other manager.", "soft")
        objDialog.layFields.addWidget(lblWait)
        objDialog.btnBack.setText(shown("Close"))
        setBefore = {objOne.strId for objOne in objHost.objManagers.everyone()}
        tmrLook = QTimer(objDialog)

        def copy() -> None:
            """Copies the code. The question stays open, so it can say when it worked."""
            QGuiApplication.clipboard().setText(strCode)
            objDialog.btnGo.setText(shown("Copied"))

        def look() -> None:
            """Looks if somebody used the code, or if it is too old now."""
            lstNew = [objOne for objOne in objHost.objManagers.everyone() if objOne.strId not in setBefore]
            if lstNew:
                objDialog.accept()
                self.frmWindow.say(f"{lstNew[0].strName} is linked.", "good")
            elif objHost.objManagers.offer is None:
                tmrLook.stop()
                txtCode.setEnabled(False)
                objDialog.btnGo.setEnabled(False)
                lblWait.setText(shown("The code is too old now. Close this and make a new one."))

        objDialog.btnGo.clicked.disconnect()
        objDialog.btnGo.clicked.connect(copy)
        tmrLook.timeout.connect(look)
        tmrLook.start(400)
        if not objDialog.exec():
            objHost.objManagers.withdraw()
        self.show_managers()

    # What can be done with those that are linked

    def _give(self, objHost: Host, objOne: Manager, strRole: str) -> None:
        """Gives one of them another permission list."""
        if self.objBridge.attempt(lambda: objHost.objManagers.set_role(objOne.strId, strRole)):
            self.pnlSite.note(f"Linked manager: {objOne.strName}", f"May do now: {role_name(self.frmWindow, strRole)}")
        self.show_managers()

    def _stop(self, objHost: Host, objOne: Manager) -> None:
        """Keeps one out for now, or lets it in again."""
        blnStopped = not objOne.blnStopped
        if self.objBridge.attempt(lambda: objHost.objManagers.stop(objOne.strId, blnStopped)):
            if blnStopped:
                self.pnlSite.note(f"{objOne.strName} is kept out for now")
            else:
                self.pnlSite.note(f"{objOne.strName} may use this manager again")
        self.show_managers()

    def _remove(self, objHost: Host, objOne: Manager) -> None:
        """Ends a link after asking."""
        strText = "It cannot see or do anything here any more. To link it again, make a new code."
        if not Ask.sure(self.frmWindow, f"End the link to {objOne.strName}?", strText, "End the link", blnDanger=True):
            return
        if self.objBridge.attempt(lambda: objHost.objManagers.remove(objOne.strId)):
            self.pnlSite.note(f"{objOne.strName} is no longer linked to this manager")
        self.show_managers()
