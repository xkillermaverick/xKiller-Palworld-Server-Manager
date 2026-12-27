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

from .. import account, text
from ..engine import Busy, Engine, State
from ..features import BaseRuntime
from ..rest import RestError

logApp = logging.getLogger(__name__)

LABELS = {
    State.RUNNING: "Online",
    State.STARTING: "Starting",
    State.STOPPING: "Closing",
    State.INSTALLING: "Updating",
    State.STOPPED: "Offline",
    State.NO_SERVER: "Not set up",
}


class _Client(discord.Client):
    """The bot itself. It lives on its own thread."""

    def __init__(self, objEngine: Engine, fncReport: Callable[[str], None]) -> None:
        """Asks Discord for as little as possible: no messages and no member list."""
        super().__init__(
            intents=discord.Intents(guilds=True),
            allowed_mentions=discord.AllowedMentions.none(),
            max_messages=None,
            member_cache_flags=discord.MemberCacheFlags.none(),
        )
        self.objEngine = objEngine
        self.fncReport = fncReport
        self.objTree = app_commands.CommandTree(self)
        self.objHome = discord.Object(int(objEngine.settings.objBot.strServerId))
        self._objPresence: asyncio.Task[None] | None = None
        self._add_commands()

    def _refusal(self, objInteraction: discord.Interaction, strPart: str) -> str:
        """Why this person may not do this now, or nothing. ``strPart`` is a name from the website's switches."""
        blnLook = strPart == "discord.status" and self.objEngine.settings.objBot.blnAnyoneCanView
        if not blnLook and not self._may_control(objInteraction):
            return "You do not have permission to do that."
        return "" if account.works(self.objEngine, strPart) else "The owner of this server has to activate the app for this."

    def _may_control(self, objInteraction: discord.Interaction) -> bool:
        """Says if this person may control the server."""
        strRole = self.objEngine.settings.objBot.strControlRoleId.strip()
        objUser = objInteraction.user
        if not isinstance(objUser, discord.Member) or objInteraction.guild_id != self.objHome.id:
            return False
        if objUser.guild_permissions.manage_guild:
            return True
        return bool(strRole) and any(str(objItem.id) == strRole for objItem in objUser.roles)

    def _add_commands(self) -> None:
        """Describes every command the bot knows."""
        objEngine = self.objEngine
        objTree = self.objTree

        async def control(objInteraction: discord.Interaction, fncAction: Callable[[], None], strDone: str) -> None:
            """Checks the person, does the action and answers in words."""
            if strRefusal := self._refusal(objInteraction, "discord.commands"):
                await objInteraction.response.send_message(strRefusal, ephemeral=True)
                return
            await objInteraction.response.defer()
            try:
                await asyncio.to_thread(fncAction)
            except (Busy, RestError, OSError, ValueError, RuntimeError) as excError:
                await objInteraction.followup.send(str(excError))
                return
            logApp.info(
                "Discord user %s used /%s",
                objInteraction.user,
                objInteraction.command.name if objInteraction.command else "",
            )
            await objInteraction.followup.send(strDone)

        @objTree.command(name="status", description="Show whether the Palworld server is up", guild=self.objHome)
        async def status(objInteraction: discord.Interaction) -> None:
            """Shows how the server is doing."""
            if strRefusal := self._refusal(objInteraction, "discord.status"):
                await objInteraction.response.send_message(strRefusal, ephemeral=True)
                return
            objSnapshot = objEngine.objSnapshot
            objEmbed = discord.Embed(
                title=objSnapshot.objInfo.strName if objSnapshot.objInfo else "Palworld server",
                description=LABELS[objSnapshot.enmState],
                color=0x3E9B6E if objSnapshot.enmState is State.RUNNING else 0xC98A1B,
            )
            if objSnapshot.objMetrics:
                objEmbed.add_field(
                    name="Players", value=f"{objSnapshot.objMetrics.intPlayers} of {objSnapshot.objMetrics.intMaxPlayers}"
                )
                objEmbed.add_field(name="In-game day", value=str(objSnapshot.objMetrics.intDays))
            if objSnapshot.dblStartedAt:
                objEmbed.add_field(name="Up for", value=text.duration(time.time() - objSnapshot.dblStartedAt))
            await objInteraction.response.send_message(embed=objEmbed)

        @objTree.command(name="players", description="List who is playing", guild=self.objHome)
        async def players(objInteraction: discord.Interaction) -> None:
            """Shows who is playing."""
            if strRefusal := self._refusal(objInteraction, "discord.status"):
                await objInteraction.response.send_message(strRefusal, ephemeral=True)
                return
            await objInteraction.response.defer()
            try:
                lstOnline = await asyncio.to_thread(lambda: objEngine.client().players())
            except RestError as excError:
                await objInteraction.followup.send(str(excError))
                return
            strNames = "\n".join(
                f"{discord.utils.escape_markdown(objItem.strName)}, level {objItem.intLevel}" for objItem in lstOnline
            )
            await objInteraction.followup.send(strNames[:1900] or "Nobody is playing right now.")

        @objTree.command(name="start", description="Start the server", guild=self.objHome)
        async def start(objInteraction: discord.Interaction) -> None:
            """Starts the server."""
            await control(objInteraction, objEngine.start_server, "Starting the server.")

        @objTree.command(name="stop", description="Save the world and stop the server", guild=self.objHome)
        @app_commands.rename(intMinutes="minutes")
        @app_commands.describe(intMinutes="Warn players for this many minutes first")
        async def stop(objInteraction: discord.Interaction, intMinutes: app_commands.Range[int, 0, 60] = 1) -> None:
            """Stops the server after a warning."""
            await control(
                objInteraction,
                lambda: objEngine.stop_server(intMinutes * 60, strReason="From Discord"),
                "Stopping the server.",
            )

        @objTree.command(name="restart", description="Save the world and restart the server", guild=self.objHome)
        @app_commands.rename(intMinutes="minutes")
        @app_commands.describe(intMinutes="Warn players for this many minutes first")
        async def restart(objInteraction: discord.Interaction, intMinutes: app_commands.Range[int, 0, 60] = 1) -> None:
            """Restarts the server after a warning."""
            await control(
                objInteraction,
                lambda: objEngine.restart_server(intMinutes * 60, strReason="From Discord"),
                "Restarting the server.",
            )

        @objTree.command(name="save", description="Save the world now", guild=self.objHome)
        async def save(objInteraction: discord.Interaction) -> None:
            """Saves the world."""
            await control(objInteraction, objEngine.save_world, "World saved.")

        @objTree.command(name="backup", description="Back up the world now", guild=self.objHome)
        async def make_backup(objInteraction: discord.Interaction) -> None:
            """Backs up the world."""
            await control(objInteraction, objEngine.back_up, "Backing up the world.")

        @objTree.command(name="say", description="Send a message to everyone in the game", guild=self.objHome)
        @app_commands.rename(strMessage="message")
        async def say(objInteraction: discord.Interaction, strMessage: app_commands.Range[str, 1, 200]) -> None:
            """Sends a message into the game."""
            await control(objInteraction, lambda: objEngine.say(strMessage), "Message sent.")

    async def setup_hook(self) -> None:
        """Tells Discord which commands there are."""
        await self.objTree.sync(guild=self.objHome)
        self._objPresence = asyncio.create_task(self._keep_presence())

    async def on_ready(self) -> None:
        """The connection works, so the last problem is over."""
        self.fncReport("")

    async def _keep_presence(self) -> None:
        """Shows the number of players under the bot's name."""
        await self.wait_until_ready()
        strShown = ""
        while not self.is_closed():
            objSnapshot = self.objEngine.objSnapshot
            strLabel = LABELS[objSnapshot.enmState]
            if objSnapshot.objMetrics:
                strLabel = f"{objSnapshot.objMetrics.intPlayers} of {objSnapshot.objMetrics.intMaxPlayers} playing"
            if not account.works(self.objEngine, "discord.status"):
                strLabel = ""
            if strLabel != strShown:
                strShown = strLabel
                with contextlib.suppress(discord.DiscordException, ConnectionError):
                    await self.change_presence(activity=discord.CustomActivity(name=strLabel) if strLabel else None)
            await asyncio.sleep(30)

    async def close(self) -> None:
        """Leaves Discord."""
        if self._objPresence is not None:
            self._objPresence.cancel()
        await super().close()


class DiscordBot(BaseRuntime):
    """Lets people look at and control the server from Discord."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a connection."""
        super().__init__(objEngine)
        self.strProblem = ""
        self.blnConnected = False
        self._thrWorker: threading.Thread | None = None
        self._objLoop: asyncio.AbstractEventLoop | None = None
        self._objClient: _Client | None = None
        self._tupUsing: tuple[str, str] = ("", "")

    def _choice(self) -> tuple[str, str]:
        """The token and the Discord server the bot should use now."""
        return self.objEngine.objSecrets.get("discord_bot_token"), self.objEngine.settings.objBot.strServerId.strip()

    def start(self) -> None:
        """Connects, if everything needed is filled in."""
        self._tupUsing = self._choice()
        strToken, strServer = self._tupUsing
        self.strProblem = ""
        if not strToken or not strServer.isdigit():
            self.strProblem = "Add the bot token and your Discord server ID to connect."
            return
        self._thrWorker = threading.Thread(target=self._run, args=(strToken,), name="discord-bot", daemon=True)
        self._thrWorker.start()

    def _report(self, strProblem: str) -> None:
        """Remembers the last problem for the page."""
        self.strProblem = strProblem
        self.blnConnected = not strProblem

    def _run(self, strToken: str) -> None:
        """The bot's thread: connects and explains what went wrong if that fails."""

        async def main() -> None:
            """Keeps the bot connected until it is closed."""
            self._objLoop = asyncio.get_running_loop()
            self._objClient = _Client(self.objEngine, self._report)
            async with self._objClient:
                await self._objClient.start(strToken)

        try:
            asyncio.run(main())
        except discord.LoginFailure:
            self._report("Discord did not accept the bot token.")
        except discord.Forbidden:
            self._report("The bot is not in that Discord server yet. Invite it, then turn the bot off and on.")
        except (discord.DiscordException, OSError) as excError:
            self._report(f"The bot stopped: {excError}")
        finally:
            self.blnConnected = False
            self._objClient = None
            self._objLoop = None

    def reload(self) -> None:
        """Connects again only when the token or the Discord server changed."""
        if self._choice() != self._tupUsing:
            self.stop()
            self.start()

    def stop(self) -> None:
        """Disconnects and waits for the thread to end."""
        objLoop, objClient, thrWorker = self._objLoop, self._objClient, self._thrWorker
        if objLoop is not None and objClient is not None:
            with contextlib.suppress(RuntimeError):
                asyncio.run_coroutine_threadsafe(objClient.close(), objLoop)
        if thrWorker is not None:
            thrWorker.join(timeout=10)
        self._thrWorker = None


def create(objEngine: Engine) -> DiscordBot:
    """Makes this feature for the engine."""
    return DiscordBot(objEngine)
