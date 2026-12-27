"""Remote control from the website, which is off until a product key or a pair code is entered and allowed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..forms import FeatureForm
from ..signin import SignInPanel
from ..widgets import EDGE, Ask, Card, Group, Icon, Page, Panel, Section, button, label, row, set_role

if TYPE_CHECKING:
    from ..window import Window


CAN = (
    "See the server's name, version, and whether it is running",
    "See how many people are playing",
    "Start, stop, restart, save, update and back up the server",
    "Send players a message",
)
NEVER = ("Your admin password", "Players' addresses", "Folder names on this computer", "The settings file")


def listed(strTitle: str, strIcon: str, strShade: str, tupItems: tuple[str, ...]) -> QVBoxLayout:
    """A short list with an icon before every line."""
    layColumn = QVBoxLayout()
    layColumn.setSpacing(9)
    layColumn.addWidget(label(strTitle, "name"))
    for strWords in tupItems:
        layLine = row(Icon(strIcon, strShade, 17), label(strWords), intSpacing=10)
        layLine.setStretch(1, 1)
        layColumn.addLayout(layLine)
    layColumn.addStretch(1)
    return layColumn


class Remote(Page):
    """The page for remote control from the website."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__(
            "Remote control",
            "Everything in this app is free and works without an account. Signing in only lets your xKiller Clan account "
            "look after this server from the website.",
        )
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objRemote

        self.pnlSign = SignInPanel(frmWindow, self._signed)
        self.add(self.pnlSign)
        self.pnlEnter = Group(
            "Or use a product key or a pair code",
            "Get one from your account on the website. Both do the same, and each is for one computer.",
        )
        self.txtCode = QLineEdit()
        self.txtCode.setPlaceholderText("Product key or pair code")
        self.txtCode.setAccessibleName("Product key or pair code")
        self.txtCode.setMaxLength(64)
        self.txtCode.textChanged.connect(lambda strWords: self.btnGo.setEnabled(bool(strWords.strip())))
        self.txtCode.returnPressed.connect(self._pair)
        self.btnGo = button("Connect", self._pair)
        self.btnGo.setEnabled(False)
        self.pnlEnter.add_row(self.txtCode, self.btnGo, blnJoined=False)
        self.add(self.pnlEnter)

        self.pnlForm = FeatureForm(self.objBridge, "remote", lambda _blnOn: self.refresh())
        self.lblState = label("")
        self.pnlForm.pnlInside.add(self.lblState)
        self.pnlForm.pnlInside.number(
            "Warn players",
            "Used when the website stops, restarts or updates the server.",
            self.objOptions,
            "intWarnMinutes",
            "minutes before",
            strZero="No warning",
        )
        self.add(self.pnlForm)

        self.wgtAbout = Section("What the website can see and do")
        pnlLists = Panel()
        wgtHolder = QWidget()
        layAcross = QHBoxLayout(wgtHolder)
        layAcross.setSpacing(36)
        layAcross.addLayout(listed("It can", "check", "good", CAN), 3)
        layAcross.addLayout(listed("It never gets", "lock", "soft", NEVER), 2)
        layAcross.setContentsMargins(EDGE[0], EDGE[1] + 2, EDGE[2], EDGE[3] + 4)
        pnlLists.add(wgtHolder)
        self.wgtAbout.layOuter.addSpacing(6)
        self.wgtAbout.add(pnlLists)
        self.add(self.wgtAbout)
        self.pnlLeave = Card("Your account", "Signing out also frees a product key or a pair code for another computer.")
        self.lblAccount = self.pnlLeave.add(label(""))
        self.pnlLeave.add_row(button("Sign out", self._leave, "danger"), 1)
        self.add(self.pnlLeave)
        self.finish()

    def refresh(self) -> None:
        """Shows if this computer is connected, and to whose account."""
        blnLinked = bool(self.objOptions.strAccount)
        self.pnlSign.setVisible(not blnLinked)
        self.pnlEnter.setVisible(not blnLinked)
        self.pnlForm.setVisible(blnLinked)
        self.pnlLeave.setVisible(blnLinked)
        self.pnlSign.show_ended(self.objOptions.strEnded)
        blnOn = bool(self.objEngine.settings.dicFeatures.get("remote"))
        self.lblAccount.setText(f"Signed in as {self.objOptions.strAccount}.")
        if self.pnlForm.chkPower.isChecked() != blnOn:
            self.pnlForm.chkPower.blockSignals(True)
            self.pnlForm.chkPower.setChecked(blnOn)
            self.pnlForm.chkPower.dblPlace = float(blnOn)
            self.pnlForm.chkPower.blockSignals(False)
            self.pnlForm.pnlInside.setVisible(blnOn)
        objRuntime = self.objEngine.objFeatures.get("remote")
        if objRuntime is not None and objRuntime.strProblem:
            strWords, strRole = objRuntime.strProblem, "warn"
        elif objRuntime is not None and objRuntime.blnConnected:
            strWords, strRole = f"Connected to the account {self.objOptions.strAccount}.", "good"
        else:
            strWords, strRole = f"Connecting to the account {self.objOptions.strAccount}.", "soft"
        self.lblState.setText(strWords)
        set_role(self.lblState, strRole)

    def _pair(self) -> None:
        """Sends the key or code. It is wiped from the field at once and never kept."""
        from ...core.parts import remote

        strCode = self.txtCode.text().strip()
        if not strCode:
            return
        self.txtCode.clear()
        self.btnGo.setEnabled(False)
        self.objBridge.run(lambda: remote.pair(self.objEngine, strCode), self._ask)

    def _signed(self, varMade) -> None:
        """Signed in on the website. The account stays signed in even when it may not control the server."""
        from ...core.parts import remote

        blnRemote = self._sure(varMade.strAccount)
        strSaid = (
            "You are signed in, and remote control is on." if blnRemote else "You are signed in. Remote control stays off."
        )
        self.objBridge.run(
            lambda: remote.allow(self.objEngine, varMade, blnRemote=blnRemote), lambda _: self.refresh(), strSaid=strSaid
        )

    def _sure(self, strAccount: str) -> bool:
        """Asks if this account may control the server."""
        return Ask.sure(
            self.frmWindow,
            "Allow remote control?",
            f"This is the account of {strAccount}. That person will be able to see this server and start, stop, restart, save, "
            "update and back it up from the website, and send messages to its players. You can turn this off at any time.",
            "Allow",
        )

    def _ask(self, varMade) -> None:
        """A key or code was accepted. Without a yes, nothing is sent."""
        from ...core.parts import remote

        if self._sure(varMade.strAccount):
            self.objBridge.run(
                lambda: remote.allow(self.objEngine, varMade), lambda _: self.refresh(), strSaid="Remote control is on."
            )
        else:
            self.objBridge.run(lambda: remote.refuse(varMade), strSaid="Nothing was sent, and remote control stays off.")

    def _leave(self) -> None:
        """Disconnects, after asking."""
        from ...core.parts import remote

        if not Ask.sure(
            self.frmWindow,
            "Sign out?",
            "The website can no longer see or control this server until you sign in again.",
            "Sign out",
            blnDanger=True,
        ):
            return

        def done(blnTold: bool) -> None:
            """Says if the website knows about it too."""
            self.refresh()
            if blnTold:
                self.frmWindow.say("Signed out.", "good")
            else:
                self.frmWindow.say(
                    "Signed out here, but the website did not answer. Remove this computer on the website too.", "warn"
                )

        self.objBridge.run(lambda: remote.disconnect(self.objEngine), done)


create = Remote
