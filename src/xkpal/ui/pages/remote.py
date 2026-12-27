"""Two ways to look after this server from elsewhere: the xKiller Clan website, and a control site of the app's own.

Both are off until somebody at this computer turns them on.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ...core import account
from ...core.account import KEY, SIGN_IN
from ...core.language import shown
from ...core.settings import StandingSettings
from ..forms import FeatureForm, Form
from ..signin import KeyEntry, SignInPanel
from ..widgets import EDGE, Ask, Card, Icon, Page, Pane, Panel, Panes, Section, Tabs, button, label, row, set_role

if TYPE_CHECKING:
    from ..ownsite import OwnSite
    from ..window import Window


TABS = ("xKiller Clan website", "Your own site")
CAN = (
    "See the server's name, version, and whether it is running",
    "See how many people are playing",
    "Start, stop, restart, save, update and back up the server",
    "Send players a message",
)
# The orders of the website, as they are called in core/parts/remote.py.
ORDERS = (
    ("start", "Start the server"),
    ("stop", "Stop the server"),
    ("restart", "Restart the server"),
    ("save", "Save the world"),
    ("backup", "Back up the world"),
    ("update", "Update the server"),
    ("announce", "Send players a message"),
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
    """The page for remote control, with a tab for each way."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Remote control")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objRemote
        self.pnlOwn: OwnSite | None = None
        self.wgtTabs = Tabs(TABS)
        self.add(self.wgtTabs)
        self.add(Panes(self.wgtTabs, (self._website, self._own)))
        self.wgtTabs.sigChosen.connect(self._tab)
        self.finish()

    # The control site of the app

    def _own(self, wgtPane: Pane) -> None:
        """The app's own site. It is built when somebody looks at it, because most people never do."""
        self.layOwn = wgtPane.layColumn

    def _tab(self, intIndex: int) -> None:
        """A tab was opened."""
        if intIndex == 1 and self.pnlOwn is None:
            from ..ownsite import OwnSite

            self.pnlOwn = OwnSite(self.frmWindow)
            self.layOwn.insertWidget(0, self.pnlOwn)
        self.refresh()

    def show_detail(self, strName: str) -> None:
        """Opens the tab that has what was searched for."""
        self.wgtTabs.pick(1 if strName in ("own", "Control site") else 0)
        super().show_detail(strName)

    # The website

    def _website(self, wgtPane: Pane) -> None:
        """The account, the product key and remote control from the website."""
        layPane = wgtPane.layColumn
        layPane.addWidget(
            label(
                "Everything on this computer works without an account. Signing in lets your xKiller Clan account look after "
                "this server from the website.",
                "soft",
            )
        )
        self.lblEnded = label("", "warn")
        layPane.addWidget(self.lblEnded)
        self.pnlSign = SignInPanel(self.frmWindow, self._signed, self.refresh)
        layPane.addWidget(self.pnlSign)
        self.pnlAccount = Standing("Your account", "Sign out", lambda: self._leave(SIGN_IN), self._ask_again)
        layPane.addWidget(self.pnlAccount)
        self.pnlKey = Standing("Product key", "Take it off this computer", lambda: self._leave(KEY), self._ask_again)
        layPane.addWidget(self.pnlKey)
        self.pnlType = Card("Product key")
        self.wgtType = KeyEntry(self.frmWindow, self.refresh, blnOpen=True)
        self.pnlType.add(self.wgtType)
        layPane.addWidget(self.pnlType)
        self.lblFile = label(
            "This computer has no password store, so the sign-in is kept in a file that only your user can read.", "soft"
        )
        layPane.addWidget(self.lblFile)

        self.pnlForm = FeatureForm(self.objBridge, "remote", self._turned)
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
        self.pnlForm.pnlInside.add(label("What the website may ask for", "name"))
        wgtOrders = QWidget()
        layGrid = QGridLayout(wgtOrders)
        layGrid.setContentsMargins(EDGE[0], 0, EDGE[2], EDGE[3])
        layGrid.setVerticalSpacing(8)
        for intIndex, (strOrder, strWords) in enumerate(ORDERS):
            chkOrder = QCheckBox(shown(strWords))
            chkOrder.setChecked(strOrder not in self.objOptions.lstRefused)
            chkOrder.toggled.connect(lambda blnOn, strOrder=strOrder: self._order(strOrder, blnOn))
            layGrid.addWidget(chkOrder, intIndex // 2, intIndex % 2)
        self.pnlForm.pnlInside.add(wgtOrders, blnJoined=True)
        layPane.addWidget(self.pnlForm)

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
        layPane.addWidget(self.wgtAbout)

        pnlOffline = Form(self.objBridge)
        pnlOffline.switch(
            "Offline mode",
            "This app never contacts xkillerclan.com. App updates then come from GitHub, and everything on this computer "
            "keeps working. A license for good stays active, and one with a limit says in time when it needs the website.",
            self.objOptions,
            "blnOffline",
            fncAfter=self._offline,
        )
        layPane.addWidget(pnlOffline)

    def _order(self, strOrder: str, blnOn: bool) -> None:
        """Allows or refuses one thing the website can ask for."""
        self.objOptions.lstRefused = [strOne for strOne in self.objOptions.lstRefused if strOne != strOrder] + (
            [] if blnOn else [strOrder]
        )
        self.objBridge.save_soon()

    def refresh(self) -> None:
        """Shows how the open tab is doing."""
        if self.pnlOwn is not None and self.wgtTabs.current == 1:
            self.pnlOwn.refresh()
        else:
            self._show_website()

    def _show_website(self) -> None:
        """Shows who is signed in, if a product key is used, and how remote control is doing."""
        blnSigned, blnKeyed = account.signed_in(self.objEngine), account.has_key(self.objEngine)
        blnOffline = self.objOptions.blnOffline
        self.lblEnded.setText(shown(self.objOptions.strEnded))
        self.lblEnded.setVisible(bool(self.objOptions.strEnded))
        self.pnlSign.setVisible(not blnSigned)
        self.pnlSign.hold(blnOffline=blnOffline, blnKeyed=blnKeyed)
        self.pnlAccount.setVisible(blnSigned)
        self.pnlKey.setVisible(blnKeyed)
        # An account that is not activated yet can be helped with a key.
        self.pnlType.setVisible(blnSigned and not blnKeyed and not account.activated(self.objEngine))
        self.wgtType.setEnabled(not blnOffline)
        self.pnlAccount.show_standing(self.objOptions.objAccount, blnOffline=blnOffline)
        self.pnlKey.show_standing(self.objOptions.objKey, blnOffline=blnOffline)
        self.lblFile.setVisible((blnSigned or blnKeyed) and account.kept_in_file(self.objEngine))
        self.pnlForm.setVisible(blnSigned)
        blnOn = bool(self.objEngine.settings.dicFeatures.get("remote"))
        self.pnlForm.show_as(blnOn)
        objRuntime = self.objEngine.objFeatures.get("remote")
        if objRuntime is not None and objRuntime.strProblem:
            strWords, strRole = objRuntime.strProblem, "warn"
        elif objRuntime is not None and objRuntime.blnConnected:
            strWords, strRole = "Connected to the website.", "good"
        else:
            strWords, strRole = "Connecting to the website.", "soft"
        self.lblState.setText(shown(strWords))
        set_role(self.lblState, strRole)

    def _signed(self, varSaid: Any) -> None:
        """Somebody signed in. Asks about remote control only when the website is ready for it."""
        self.refresh()
        self.frmWindow.say(f"You are signed in as {varSaid.strAccount}.", "good")
        if varSaid.blnRemote and self._sure():
            account.allow(self.objEngine, blnAllowed=True)
            self.refresh()

    def _turned(self, blnOn: bool) -> None:
        """The switch was used. Turning it on needs a yes first, and without one nothing is ever sent."""
        blnAllowed = blnOn and self._sure()
        account.allow(self.objEngine, blnAllowed=blnAllowed)
        # The switch finishes its own work first.
        QTimer.singleShot(0, self.refresh)

    def _offline(self, _blnOn: bool) -> None:
        """Closes or opens the website at once, before the settings are even saved."""
        self.objEngine.objWebsite.apply()
        self.refresh()

    def _sure(self) -> bool:
        """Asks if this account may control the server."""
        return Ask.sure(
            self.frmWindow,
            "Allow remote control?",
            f"{self.objOptions.objAccount.strAccount} is signed in on this computer. That person will be able to control this "
            "program from the website: see the server, start, stop, restart, save, update and back it up, and send messages "
            "to its players. You can turn this off at any time.",
            "Allow",
        )

    def _ask_again(self) -> None:
        """Asks the website now, for example right after the owner activated the account."""

        def done(blnAnswered: bool) -> None:
            """Says if there was an answer."""
            self.refresh()
            if blnAnswered:
                self.frmWindow.say("The website answered.", "good")
            else:
                self.frmWindow.say("The website is not answering. What it said last still counts.", "warn")

        self.objBridge.run(lambda: account.look(self.objEngine, blnAll=True), done)

    def _leave(self, strKind: str) -> None:
        """Signs out, or takes the product key off, after asking."""
        if strKind == SIGN_IN:
            tupWords = (
                "Sign out?",
                "The website can no longer see or control this server until you sign in again.",
                "Sign out",
            )
            strDone = "Signed out."
        else:
            tupWords = "Take the product key off?", "It can then be used on another computer.", "Take it off"
            strDone = "The product key was taken off."
        if not Ask.sure(self.frmWindow, *tupWords, blnDanger=True):
            return

        def done(blnTold: bool) -> None:
            """Says if the website knows about it too."""
            self.refresh()
            if blnTold:
                self.frmWindow.say(strDone, "good")
            else:
                self.frmWindow.say(f"{strDone} The website was not reached, so remove this computer there too.", "warn")

        self.objBridge.run(lambda: account.leave(self.objEngine, strKind), done)


class Standing(Card):
    """Who is signed in or that a key is used, if it activates the app, and until when."""

    def __init__(self, strTitle: str, strLeave: str, fncLeave: Callable[[], None], fncAsk: Callable[[], None]) -> None:
        """Starts empty. ``show_standing`` fills it in."""
        super().__init__(strTitle)
        self.lblName = label("", "fold")
        self.add(self.lblName)
        self.lblSays = label("")
        self.add(self.lblSays)
        self.btnAsk = button("Check now", fncAsk)
        self.add_row(self.btnAsk, button(strLeave, fncLeave, "danger"), 1)

    def show_standing(self, objSaid: StandingSettings, *, blnOffline: bool) -> None:
        """Shows what the website said last."""
        self.lblName.setText(objSaid.strAccount)
        self.lblName.setVisible(bool(objSaid.strAccount))
        self.btnAsk.setVisible(not blnOffline)
        strWords, strRole = account.describe(objSaid)
        self.lblSays.setText(shown(strWords))
        set_role(self.lblSays, strRole)


create = Remote
