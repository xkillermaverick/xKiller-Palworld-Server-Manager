"""The Discord bot."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from ..forms import FeatureForm
from ..widgets import Page, Section, button, label, set_role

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
    def __init__(self, window: Window) -> None:
        super().__init__("Discord bot")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        form = FeatureForm(self.bridge, "discord_bot", lambda _on: self.refresh(), "Run the bot")
        inside, options = form.inside, self.engine.settings.bot
        self.state = label("")
        inside.add(self.state)
        inside.secret("Bot token", "", "discord_bot_token")
        inside.text("Discord server ID", "Commands appear only in this server.", options, "server_id", limit=20)
        inside.text(
            "Role that may control the server",
            "Start, stop, restart, save, back up and send messages.",
            options,
            "control_role_id",
            limit=20,
        )
        inside.switch(
            "Anyone can check on the server", "Lets everyone use /status and /players.", options, "anyone_can_view"
        )
        inside.add(label("After you turn the bot off, its memory is freed the next time the app opens.", "soft"))
        self.add(form)

        steps = Section("Set it up once")
        for number, words in enumerate(STEPS, 1):
            steps.add(label(f"{number}. {words}"))
        steps.outer.setSpacing(8)
        steps.add_row(
            button(
                "Open the Discord developer page",
                lambda: QDesktopServices.openUrl(QUrl("https://discord.com/developers/applications")),
            ),
            1,
        )
        self.add(steps)
        self.finish()

    def refresh(self) -> None:
        bot = self.engine.features.get("discord_bot")
        if bot is None:
            words, role = "Starting.", "soft"
        elif bot.problem:
            words, role = bot.problem, "bad"
        elif bot.connected:
            words, role = "Connected to Discord.", "good"
        else:
            words, role = "Connecting to Discord.", "soft"
        self.state.setText(words)
        set_role(self.state, role)


create = Bot
