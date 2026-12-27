"""Optional Discord bot. The discord.py library loads only when this is switched on."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections.abc import Callable

import discord
from discord import app_commands

from .. import text
from ..engine import Busy, Engine, State
from ..features import BaseRuntime
from ..rest import RestError

log = logging.getLogger(__name__)

LABELS = {
    State.RUNNING: "Online",
    State.STARTING: "Starting",
    State.STOPPING: "Closing",
    State.INSTALLING: "Updating",
    State.STOPPED: "Offline",
    State.NO_SERVER: "Not set up",
}


class _Client(discord.Client):
    def __init__(self, engine: Engine, report: Callable[[str], None]) -> None:
        super().__init__(
            intents=discord.Intents(guilds=True),
            allowed_mentions=discord.AllowedMentions.none(),
            max_messages=None,
            member_cache_flags=discord.MemberCacheFlags.none(),
        )
        self.engine = engine
        self.report = report
        self.tree = app_commands.CommandTree(self)
        self.home = discord.Object(int(engine.settings.bot.server_id))
        self._presence: asyncio.Task[None] | None = None
        self._add_commands()

    def _may_control(self, interaction: discord.Interaction) -> bool:
        role = self.engine.settings.bot.control_role_id.strip()
        user = interaction.user
        if not isinstance(user, discord.Member) or interaction.guild_id != self.home.id:
            return False
        if user.guild_permissions.manage_guild:
            return True
        return bool(role) and any(str(item.id) == role for item in user.roles)

    def _add_commands(self) -> None:
        engine = self.engine
        tree = self.tree

        async def control(interaction: discord.Interaction, action: Callable[[], None], done: str) -> None:
            if not self._may_control(interaction):
                await interaction.response.send_message("You do not have permission to do that.", ephemeral=True)
                return
            await interaction.response.defer()
            try:
                await asyncio.to_thread(action)
            except (Busy, RestError, OSError, ValueError, RuntimeError) as error:
                await interaction.followup.send(str(error))
                return
            log.info("Discord user %s used /%s", interaction.user, interaction.command.name if interaction.command else "")
            await interaction.followup.send(done)

        @tree.command(name="status", description="Show whether the Palworld server is up", guild=self.home)
        async def status(interaction: discord.Interaction) -> None:
            if not (engine.settings.bot.anyone_can_view or self._may_control(interaction)):
                await interaction.response.send_message("You do not have permission to do that.", ephemeral=True)
                return
            snapshot = engine.snapshot
            embed = discord.Embed(
                title=snapshot.info.name if snapshot.info else "Palworld server",
                description=LABELS[snapshot.state],
                color=0x3E9B6E if snapshot.state is State.RUNNING else 0xC98A1B,
            )
            if snapshot.metrics:
                embed.add_field(name="Players", value=f"{snapshot.metrics.players} of {snapshot.metrics.max_players}")
                embed.add_field(name="In-game day", value=str(snapshot.metrics.days))
            if snapshot.started_at:
                embed.add_field(name="Up for", value=text.duration(time.time() - snapshot.started_at))
            await interaction.response.send_message(embed=embed)

        @tree.command(name="players", description="List who is playing", guild=self.home)
        async def players(interaction: discord.Interaction) -> None:
            if not (engine.settings.bot.anyone_can_view or self._may_control(interaction)):
                await interaction.response.send_message("You do not have permission to do that.", ephemeral=True)
                return
            await interaction.response.defer()
            try:
                online = await asyncio.to_thread(lambda: engine.client().players())
            except RestError as error:
                await interaction.followup.send(str(error))
                return
            names = "\n".join(f"{discord.utils.escape_markdown(item.name)}, level {item.level}" for item in online)
            await interaction.followup.send(names[:1900] or "Nobody is playing right now.")

        @tree.command(name="start", description="Start the server", guild=self.home)
        async def start(interaction: discord.Interaction) -> None:
            await control(interaction, engine.start_server, "Starting the server.")

        @tree.command(name="stop", description="Save the world and stop the server", guild=self.home)
        @app_commands.describe(minutes="Warn players for this many minutes first")
        async def stop(interaction: discord.Interaction, minutes: app_commands.Range[int, 0, 60] = 1) -> None:
            await control(
                interaction, lambda: engine.stop_server(minutes * 60, reason="From Discord"), "Stopping the server."
            )

        @tree.command(name="restart", description="Save the world and restart the server", guild=self.home)
        @app_commands.describe(minutes="Warn players for this many minutes first")
        async def restart(interaction: discord.Interaction, minutes: app_commands.Range[int, 0, 60] = 1) -> None:
            await control(
                interaction, lambda: engine.restart_server(minutes * 60, reason="From Discord"), "Restarting the server."
            )

        @tree.command(name="save", description="Save the world now", guild=self.home)
        async def save(interaction: discord.Interaction) -> None:
            await control(interaction, engine.save_world, "World saved.")

        @tree.command(name="backup", description="Back up the world now", guild=self.home)
        async def make_backup(interaction: discord.Interaction) -> None:
            await control(interaction, engine.back_up, "Backing up the world.")

        @tree.command(name="say", description="Send a message to everyone in the game", guild=self.home)
        async def say(interaction: discord.Interaction, message: app_commands.Range[str, 1, 200]) -> None:
            await control(interaction, lambda: engine.say(message), "Message sent.")

    async def setup_hook(self) -> None:
        await self.tree.sync(guild=self.home)
        self._presence = asyncio.create_task(self._keep_presence())

    async def on_ready(self) -> None:
        self.report("")

    async def _keep_presence(self) -> None:
        await self.wait_until_ready()
        shown = ""
        while not self.is_closed():
            snapshot = self.engine.snapshot
            label = LABELS[snapshot.state]
            if snapshot.metrics:
                label = f"{snapshot.metrics.players} of {snapshot.metrics.max_players} playing"
            if label != shown:
                shown = label
                with contextlib.suppress(discord.DiscordException, ConnectionError):
                    await self.change_presence(activity=discord.CustomActivity(name=label))
            await asyncio.sleep(30)

    async def close(self) -> None:
        if self._presence is not None:
            self._presence.cancel()
        await super().close()


class DiscordBot(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.problem = ""
        self.connected = False
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: _Client | None = None
        self._using: tuple[str, str] = ("", "")

    def _choice(self) -> tuple[str, str]:
        return self.engine.secrets.get("discord_bot_token"), self.engine.settings.bot.server_id.strip()

    def start(self) -> None:
        self._using = self._choice()
        token, server = self._using
        self.problem = ""
        if not token or not server.isdigit():
            self.problem = "Add the bot token and your Discord server ID to connect."
            return
        self._thread = threading.Thread(target=self._run, args=(token,), name="discord-bot", daemon=True)
        self._thread.start()

    def _report(self, problem: str) -> None:
        self.problem = problem
        self.connected = not problem

    def _run(self, token: str) -> None:
        async def main() -> None:
            self._loop = asyncio.get_running_loop()
            self._client = _Client(self.engine, self._report)
            async with self._client:
                await self._client.start(token)

        try:
            asyncio.run(main())
        except discord.LoginFailure:
            self._report("Discord did not accept the bot token.")
        except discord.Forbidden:
            self._report("The bot is not in that Discord server yet. Invite it, then turn the bot off and on.")
        except (discord.DiscordException, OSError) as error:
            self._report(f"The bot stopped: {error}")
        finally:
            self.connected = False
            self._client = None
            self._loop = None

    def reload(self) -> None:
        if self._choice() != self._using:
            self.stop()
            self.start()

    def stop(self) -> None:
        loop, client, thread = self._loop, self._client, self._thread
        if loop is not None and client is not None:
            with contextlib.suppress(RuntimeError):
                asyncio.run_coroutine_threadsafe(client.close(), loop)
        if thread is not None:
            thread.join(timeout=10)
        self._thread = None


def create(engine: Engine) -> DiscordBot:
    return DiscordBot(engine)
