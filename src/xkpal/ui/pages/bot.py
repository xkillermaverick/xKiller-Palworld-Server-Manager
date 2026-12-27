"""The Discord bot."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from ...core import account
from ..forms import FeatureForm, Steps
from ..widgets import Page, button, label, set_role

if TYPE_CHECKING:
    from ..window import Window

STEPS = (
    "Open the Discord developer page, make a new application, and give it your server's name.",
    "Under Bot, choose Reset Token and copy the token. Paste it here. It is kept where only your account can read it.",
    "Under OAuth2, tick bot and applications.commands, then open the link it makes and add the bot to your Discord server.",
    "In Discord, turn on Developer Mode under Advanced. Right-click your server and copy its ID, then do the same for the role "
    "that may control the game server.",
)


class Bot(Page):
    """The page for the Discord bot."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Discord bot")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        pnlForm = FeatureForm(self.objBridge, "discord_bot", lambda _blnOn: self.refresh(), "Run the bot")
        pnlInside, objOptions = pnlForm.pnlInside, self.objEngine.settings.objBot
        self.lblState = label("")
        pnlInside.add(self.lblState)
        self.lblFree = label("", "warn")
        pnlInside.add(self.lblFree, blnJoined=True)
        pnlInside.secret("Bot token", "", "discord_bot_token")
        pnlInside.text("Discord server ID", "Commands appear only in this server.", objOptions, "strServerId", intLimit=20)
        pnlInside.text(
            "Role that may control the server",
            "Start, stop, restart, save, back up and send messages.",
            objOptions,
            "strControlRoleId",
            intLimit=20,
        )
        pnlInside.switch(
            "Anyone can check on the server", "Lets everyone use /status and /players.", objOptions, "blnAnyoneCanView"
        )
        pnlInside.add(label("After you turn the bot off, its memory is freed the next time the app opens.", "soft"))
        self.add(pnlForm)

        pnlSteps = Steps("Set it up once", STEPS)
        pnlSteps.add_row(
            button(
                "Open the Discord developer page",
                lambda: QDesktopServices.openUrl(QUrl("https://discord.com/developers/applications")),
            ),
            1,
            blnJoined=False,
        )
        self.add(pnlSteps)
        self.finish()

    def refresh(self) -> None:
        """Shows if the bot is connected, and what the website keeps for activated apps."""
        lstClosed = [
            account.FREE[strName]
            for strName in ("discord.status", "discord.commands")
            if not account.works(self.objEngine, strName)
        ]
        self.lblFree.setText(f"Off until this app is activated, under Remote control: {', '.join(lstClosed)}.")
        self.lblFree.setVisible(bool(lstClosed))
        objBot = self.objEngine.objFeatures.get("discord_bot")
        if objBot is None:
            strWords, strRole = "Starting.", "soft"
        elif objBot.strProblem:
            strWords, strRole = objBot.strProblem, "bad"
        elif objBot.blnConnected:
            strWords, strRole = "Connected to Discord.", "good"
        else:
            strWords, strRole = "Connecting to Discord.", "soft"
        self.lblState.setText(strWords)
        set_role(self.lblState, strRole)


create = Bot
