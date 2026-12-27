"""Remote control from the website, which is off until a product key is entered and allowed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..forms import FeatureForm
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
            "Everything in this app is free and works without a key. A product key only lets your xKiller Clan account "
            "look after this server from the website.",
        )
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objRemote

        self.pnlEnter = Group(
            "Connect with a product key", "Get a key from your account on the website. One key is for one computer."
        )
        self.lblEnded = label("", "warn")
        self.pnlEnter.add(self.lblEnded)
        self.txtKey = QLineEdit()
        self.txtKey.setPlaceholderText("Product key")
        self.txtKey.setAccessibleName("Product key")
        self.txtKey.setMaxLength(64)
        self.txtKey.textChanged.connect(lambda strWords: self.btnGo.setEnabled(bool(strWords.strip())))
        self.txtKey.returnPressed.connect(self._activate)
        self.btnGo = button("Connect", self._activate, "primary")
        self.btnGo.setEnabled(False)
        self.pnlEnter.add_row(self.txtKey, self.btnGo, blnJoined=False)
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
        self.pnlLeave = Card("Disconnect", "Takes the key off this computer, so it can be used on another one.")
        self.pnlLeave.add_row(button("Disconnect", self._leave, "danger"), 1)
        self.add(self.pnlLeave)
        self.finish()

    def refresh(self) -> None:
        """Shows if this computer is connected, and to whose account."""
        blnLinked = bool(self.objOptions.strAccount)
        self.pnlEnter.setVisible(not blnLinked)
        self.pnlForm.setVisible(blnLinked)
        self.pnlLeave.setVisible(blnLinked)
        self.lblEnded.setText(self.objOptions.strEnded)
        self.lblEnded.setVisible(bool(self.objOptions.strEnded) and not blnLinked)
        blnOn = bool(self.objEngine.settings.dicFeatures.get("remote"))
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

    def _activate(self) -> None:
        """Sends the product key. It is wiped from the field at once and never kept."""
        from ...core.parts import remote

        strKey = self.txtKey.text().strip()
        if not strKey:
            return
        self.txtKey.clear()
        self.btnGo.setEnabled(False)
        self.objBridge.run(lambda: remote.activate(self.objEngine, strKey), self._ask)

    def _ask(self, varMade) -> None:
        """Asks if this account may control the server. Without a yes, nothing is sent."""
        from ...core.parts import remote

        if Ask.sure(
            self.frmWindow,
            "Allow remote control?",
            f"This key belongs to {varMade.strAccount}. That person will be able to see this server and start, stop, restart, save, "
            "update and back it up from the website, and send messages to its players. You can turn this off at any time.",
            "Allow",
        ):
            self.objBridge.run(
                lambda: remote.allow(self.objEngine, varMade), lambda _: self.refresh(), strSaid="Remote control is on."
            )
        else:
            self.objBridge.run(lambda: remote.refuse(varMade), strSaid="Nothing was sent, and remote control stays off.")

    def _leave(self) -> None:
        """Disconnects, after asking."""
        from ...core.parts import remote

        if not Ask.sure(
            self.frmWindow, "Disconnect from the website?", "You need a key to connect again.", "Disconnect", blnDanger=True
        ):
            return

        def done(blnTold: bool) -> None:
            """Says if the website knows about it too."""
            self.refresh()
            if blnTold:
                self.frmWindow.say("Disconnected.", "good")
            else:
                self.frmWindow.say(
                    "Disconnected here, but the website did not answer. Remove this computer on the website too.", "warn"
                )

        self.objBridge.run(lambda: remote.disconnect(self.objEngine), done)


create = Remote
