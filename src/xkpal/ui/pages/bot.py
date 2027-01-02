"""Who may control the server from Discord, from Telegram and from the game's own chat, and the assistant there."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from ...core import actions
from ...core.language import shown
from ..assistant import AssistantTab
from ..closed import Closed
from ..folds import FeatureForm
from ..forms import Steps
from ..links import go
from ..people import People, RoleLists
from ..widgets import EDGE, Group, Page, Pane, Panes, button, label, set_role

if TYPE_CHECKING:
    from ..window import Window

TABS = ("Discord", "Telegram", "In the game", "Assistant", "Roles")
DISCORD_STEPS = (
    "Open the Discord developer page, make a new application, and give it your server's name.",
    "Under Bot, choose Reset Token and copy the token. Paste it here.",
    "Under OAuth2, tick bot and applications.commands, then open the link it makes and add the bot to your Discord server.",
    "In Discord, turn on Developer Mode under Advanced. Right-click your server and copy its ID.",
    "Type /panel in a channel for a card with buttons that keeps itself up to date.",
)
TELEGRAM_STEPS = (
    "In Telegram, write to @BotFather, send /newbot and choose a name.",
    "BotFather answers with a token. Paste it here.",
    "Open your new bot in Telegram and send it /start. You then appear here, and one click lets you in.",
)


class Bot(Page):
    """The page for everything that takes commands from chats."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Bots and commands")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.wgtTabs = self.add_tabs(TABS)
        self._lstPeople: list[People] = []
        self.add(Panes(self.wgtTabs, (self._discord, self._telegram, self._game, self._assistant, self._lists)))
        self.finish()

    def show_detail(self, strName: str) -> None:
        """Opens the tab that has what was searched for."""
        dicTabs = {"Discord bot": 0, "Telegram bot": 1, "Chat commands": 2, "Assistant in the game": 3}
        self.wgtTabs.pick(dicTabs.get(strName, self.wgtTabs.current))

    # Discord

    def _discord(self, wgtPane: Pane) -> None:
        """The Discord bot: its token, its server and the roles that may use it."""
        pnlForm = FeatureForm(self.objBridge, "discord_bot", lambda _blnOn: self.refresh(), "Run the Discord bot")
        pnlInside, objOptions = pnlForm.pnlInside, self.objEngine.settings.objBot
        self.lblDiscord = label("")
        pnlInside.add(self.lblDiscord)
        self.lstClosed = [
            Closed(self.objBridge, strName, blnNamed=True) for strName in ("discord.status", "discord.commands")
        ]
        for wgtClosed in self.lstClosed:
            pnlInside.add(wgtClosed, blnJoined=True)
        pnlInside.secret("Bot token", "", "discord_bot_token")
        pnlInside.text("Discord server ID", "Commands appear only in this server.", objOptions, "strServerId", intLimit=20)
        pnlInside.switch(
            "Anyone can check on the server",
            "",
            objOptions,
            "blnAnyoneCanView",
        )
        pnlInside.text(
            "Channel for the player count",
            "The ID of a channel. Its name then says how many people play. The bot needs Manage Channels.",
            objOptions,
            "strCountChannel",
            intLimit=20,
        )
        pnlInside.text(
            "Channel for the game's chat",
            "The ID of a channel that shows what players write in the game.",
            objOptions,
            "strChatChannel",
            intLimit=20,
        )
        pnlInside.switch(
            "Also from Discord into the game",
            "Turn on Message Content Intent under Bot on the Discord developer page first.",
            objOptions,
            "blnChatBack",
        )
        pnlInside.add(label("", "soft"))
        wgtPane.layColumn.addWidget(pnlForm)
        pnlRoles = People(
            self.frmWindow,
            "Discord roles",
            "Whoever manages your Discord server is an admin already.",
            objOptions.dicRoles,
            objOptions.dicRoleNames,
            strNobody="No roles yet.",
            strIdName="role ID",
            strIdHint="1144332211009988776",
            strAdd="Add role",
            fncFits=lambda strId: strId.isascii() and strId.isdigit() and 15 <= len(strId) <= 20,
            strWrong="A role ID is a number with 17 to 19 digits.",
        )
        self._lstPeople.append(pnlRoles)
        wgtPane.layColumn.addWidget(pnlRoles)
        pnlSteps = Steps("Setup", DISCORD_STEPS)
        pnlSteps.add_row(
            button("Open Discord developer page", lambda: go("https://discord.com/developers/applications")),
            1,
            blnJoined=False,
        )
        wgtPane.layColumn.addWidget(pnlSteps)

    # Telegram

    def _telegram(self, wgtPane: Pane) -> None:
        """The Telegram bot: its token and the people who may use it."""
        pnlForm = FeatureForm(self.objBridge, "telegram_bot", lambda _blnOn: self.refresh(), "Run the Telegram bot")
        self.lblTelegram = label("")
        pnlForm.pnlInside.add(self.lblTelegram)
        pnlForm.pnlInside.secret("Bot token", "", "telegram_token")
        wgtPane.layColumn.addWidget(pnlForm)
        objOptions = self.objEngine.settings.objTelegram
        pnlPeople = People(
            self.frmWindow,
            "People on Telegram",
            "The bot only answers people on this list.",
            objOptions.dicPeople,
            objOptions.dicNames,
            strNobody="Send your bot /start, and you appear here.",
            strIdName="Telegram ID",
            strIdHint="123456789",
            fncFits=lambda strId: strId.isascii() and strId.isdigit() and 4 < len(strId) < 16,
            strWrong="The bot tells people theirs when they write to it.",
            fncOffers=self._asked,
        )
        self._lstPeople.append(pnlPeople)
        wgtPane.layColumn.addWidget(pnlPeople)
        pnlSteps = Steps("Setup", TELEGRAM_STEPS)
        pnlSteps.add_row(button("Open BotFather", lambda: go("https://t.me/BotFather")), 1, blnJoined=False)
        wgtPane.layColumn.addWidget(pnlSteps)

    def _asked(self) -> Mapping[str, str]:
        """People who wrote to the Telegram bot and are not allowed yet."""
        objBot = self.objEngine.objFeatures.get("telegram_bot")
        return dict(objBot.dicAsked) if objBot is not None else {}

    # In the game

    def _game(self, wgtPane: Pane) -> None:
        """Commands typed in the game's own chat."""
        objOptions = self.objEngine.settings.objChat
        if self.objEngine.distant:
            wgtPane.layColumn.addWidget(label("Only works on the server's computer.", "soft"))
            return
        pnlForm = FeatureForm(self.objBridge, "chat_commands", lambda _blnOn: self.refresh(), "Chat commands")
        pnlInside = pnlForm.pnlInside
        self.lblGame = label("", "soft")
        pnlInside.add(self.lblGame)
        pnlInside.choice(
            "Command prefix",
            "",
            objOptions,
            "strMark",
            [(strMark, f"{strMark}status") for strMark in ("!", ".", "#", "?")],
        )
        pnlInside.switch(
            "Anyone can ask how the server is doing",
            "",
            objOptions,
            "blnAnyoneCanView",
        )
        pnlInside.switch(
            "Confirm risky commands",
            "Needs PalDefender.",
            objOptions,
            "blnCheckTwice",
        )
        strHelp = "With !votekick and a name, and !yes to agree. At least three have to play."
        pnlInside.switch("Players vote somebody out", strHelp, objOptions, "blnVotes")
        pnlInside.number("Votes that are needed", "Of everybody who plays.", objOptions, "intVotePart", "%")
        wgtPane.layColumn.addWidget(pnlForm)
        pnlPeople = People(
            self.frmWindow,
            "Player permissions",
            "",
            objOptions.dicPeople,
            objOptions.dicNames,
            strNobody="No players yet.",
            strIdName="player ID",
            strIdHint="steam_76561190000000000",
            strAdd="Add player",
            fncFits=lambda strId: "_" in strId and strId.isascii() and " " not in strId,
            strWrong="A player ID looks like steam_7656119... It is on the Players page.",
        )
        self._lstPeople.append(pnlPeople)
        wgtPane.layColumn.addWidget(pnlPeople)
        pnlList = Group("Commands")
        wgtList = QWidget()
        layGrid = QGridLayout(wgtList)
        layGrid.setContentsMargins(EDGE[0], 6, EDGE[2], 8)
        layGrid.setHorizontalSpacing(28)
        layGrid.setVerticalSpacing(9)
        layGrid.setColumnStretch(1, 1)
        for intRow, objAction in enumerate(actions.ACTIONS):
            layGrid.addWidget(label(actions.usage(objAction, objOptions.strMark), "name", blnWrap=False), intRow, 0)
            layGrid.addWidget(label(f"{objAction.strHelp}.", "soft"), intRow, 1)
        pnlList.add(wgtList)
        wgtPane.layColumn.addWidget(pnlList)

    # The assistant

    def _assistant(self, wgtPane: Pane) -> None:
        """Who answers the questions of players."""
        self.wgtAssistant = AssistantTab(self.frmWindow)
        wgtPane.layColumn.addWidget(self.wgtAssistant)

    # Roles

    def _lists(self, wgtPane: Pane) -> None:
        """What each role allows."""

        def after() -> None:
            """The lists of people show the new names."""
            for pnlPeople in self._lstPeople:
                pnlPeople.show_people()

        wgtPane.layColumn.addWidget(RoleLists(self.frmWindow, after))

    # News

    def refresh(self) -> None:
        """Shows if the bots are connected, and what does not work at the moment."""
        for wgtClosed in self.lstClosed:
            wgtClosed.refresh()
        self._tell(self.lblDiscord, self.objEngine.objFeatures.get("discord_bot"), "Discord")
        self._tell(self.lblTelegram, self.objEngine.objFeatures.get("telegram_bot"), "Telegram")
        if not self.objEngine.distant:
            if self.objEngine.guard_on_duty() is not None:
                strWords = "PalDefender is running, so answers go only to the player who asked."
            else:
                strWords = "Without PalDefender, everybody in the game sees the answers."
            self.lblGame.setText(shown(strWords))
        self.wgtAssistant.refresh()
        for pnlPeople in self._lstPeople:
            pnlPeople.show_people()

    @staticmethod
    def _tell(lblState: QLabel, objBot: Any | None, strWhere: str) -> None:
        """Shows how one bot is doing."""
        if objBot is None:
            strWords, strRole = "Starting.", "soft"
        elif objBot.strProblem:
            strWords, strRole = objBot.strProblem, "bad"
        elif objBot.blnConnected:
            strWords, strRole = f"Connected to {strWhere}.", "good"
        else:
            strWords, strRole = f"Connecting to {strWhere}.", "soft"
        lblState.setText(shown(strWords))
        set_role(lblState, strRole)


create = Bot
