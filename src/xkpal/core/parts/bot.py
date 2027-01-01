"""Optional Discord bot. The discord.py library loads only when this is switched on."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import threading
import time
from collections.abc import Callable, Coroutine
from functools import partial
from typing import Any

import discord
from discord import app_commands

from .. import access, account, actions, chat, presets, text
from ..access import NotAllowed, Person
from ..actions import LABELS, Action
from ..catalog import SECRET_KEYS, SETTINGS
from ..engine import Engine, Link, State
from ..features import BaseRuntime
from ..games.server import GameServer
from ..rest import MESSAGE_LIMIT
from ..tasks import Task
from .games import Games

logApp = logging.getLogger(__name__)

GREEN, AMBER, GRAY = 0x3E9B6E, 0xC98A1B, 0x6B7280
# The website's limit for one message is 2000 letters.
LONGEST = 1900
# An answer can be changed for 15 minutes. A job that takes longer is only started.
WAIT_FOR_JOB = 14 * 60
# What throws players out of the game. The bot asks once more before these.
RISKY = ("stop", "restart", "kill")
QUESTIONS = {"stop": "Stop the server?", "restart": "Restart the server?"}
# Discord lets a bot rename a channel twice in ten minutes.
RENAME_EVERY = 330
# The chat is read this often, and one person on Discord gets so many messages into the game in so many seconds.
CHAT_EVERY = 2.0
MOST_SAID, SAID_IN = 4, 15.0
BUTTONS = (
    ("start", "Start", discord.ButtonStyle.success),
    ("restart", "Restart", discord.ButtonStyle.secondary),
    ("stop", "Stop", discord.ButtonStyle.danger),
    ("save", "Save", discord.ButtonStyle.secondary),
    ("backup", "Back up", discord.ButtonStyle.secondary),
)


def describe(objEngine: Engine) -> discord.Embed:
    """How the server is doing, as a card."""
    objNow, fncTold = objEngine.objSnapshot, objEngine.told
    intColor = GREEN if objNow.enmState is State.RUNNING else GRAY if objNow.enmState is State.STOPPED else AMBER
    strName = objNow.objInfo.strName if objNow.objInfo else "Palworld server"
    objCard = discord.Embed(
        title=discord.utils.escape_markdown(strName)[:256], description=fncTold(LABELS[objNow.enmState]), color=intColor
    )
    if objNow.objMetrics:
        strPlayers = f"{objNow.objMetrics.intPlayers} of {objNow.objMetrics.intMaxPlayers}"
        objCard.add_field(name=fncTold("Players"), value=fncTold(strPlayers))
        objCard.add_field(name=fncTold("In-game day"), value=str(objNow.objMetrics.intDays))
        objCard.add_field(name=fncTold("Frames each second"), value=str(objNow.objMetrics.intFps))
    if objNow.dblStartedAt:
        objCard.add_field(name=fncTold("Up for"), value=fncTold(text.duration(time.time() - objNow.dblStartedAt)))
    return objCard


def plain(strText: str) -> str:
    """Words of a player, so that no sign in them changes how Discord shows them or leads somewhere."""
    return discord.utils.escape_markdown(strText).replace("://", ":\N{ZERO WIDTH SPACE}//")


def reads_back(objEngine: Engine) -> bool:
    """Says if what is written in a channel goes into a game. Only then the bot may read messages at all."""
    objOptions = objEngine.settings.objBot
    return (objOptions.blnChatBack and objOptions.strChatChannel.strip().isdigit()) or any(
        objOwn.blnChannelBack and objOwn.strChannel.strip().isdigit() for objOwn in objEngine.settings.objGames.lstServers
    )


class _Buttons(discord.ui.View):
    """The buttons under the message that keeps itself up to date. They still work after the app was closed."""

    def __init__(self, objClient: _Client) -> None:
        """Adds one button for each thing."""
        super().__init__(timeout=None)
        for strId, strTitle, enmStyle in BUTTONS:
            btnOne: discord.ui.Button[_Buttons] = discord.ui.Button(
                label=objClient.objEngine.told(strTitle), style=enmStyle, custom_id=f"xkpal:{strId}"
            )
            btnOne.callback = self._pressed(objClient, strId)  # type: ignore[method-assign]
            self.add_item(btnOne)

    @staticmethod
    def _pressed(objClient: _Client, strId: str) -> Callable[[discord.Interaction], Coroutine[Any, Any, None]]:
        """What one button does."""

        async def press(objInteraction: discord.Interaction) -> None:
            """Does it, or asks once more before something the players would notice."""
            await objClient.wanted(objInteraction, actions.BY_ID[strId], {}, blnQuiet=True)

        return press


class _Sure(discord.ui.View):
    """One button that says yes. Doing nothing says no."""

    def __init__(self, objClient: _Client, strId: str, dicWith: dict[str, Any]) -> None:
        """Shows the button for a minute."""
        super().__init__(timeout=60)
        strYes = objClient.objEngine.told(f"Yes, {strId}")
        btnYes: discord.ui.Button[_Sure] = discord.ui.Button(label=strYes, style=discord.ButtonStyle.danger)

        async def press(objInteraction: discord.Interaction) -> None:
            """Goes on. The permission is checked again."""
            self.stop()
            await objClient.answer(objInteraction, actions.BY_ID[strId], dicWith, blnQuiet=True)

        btnYes.callback = press  # type: ignore[method-assign]
        self.add_item(btnYes)


class _Client(discord.Client):
    """The bot itself. It lives on its own thread."""

    def __init__(self, objEngine: Engine, fncReport: Callable[..., None]) -> None:
        """Asks Discord for as little as possible: no member list, and messages only when the game is to show them."""
        blnBack = reads_back(objEngine)
        super().__init__(
            intents=discord.Intents(guilds=True, guild_messages=blnBack, message_content=blnBack),
            allowed_mentions=discord.AllowedMentions.none(),
            max_messages=None,
            member_cache_flags=discord.MemberCacheFlags.none(),
        )
        self.objEngine = objEngine
        self.fncReport = fncReport
        self.objTree = app_commands.CommandTree(self)
        self.objHome = discord.Object(int(objEngine.settings.objBot.strServerId))
        self._objPresence: asyncio.Task[None] | None = None
        self._tupShown: tuple[object, ...] = ()
        # The channel with the number of players: its last name, and when it may get another one.
        self._strCounted = ""
        self._dblCount = 0.0
        # The chat of the game, and when each person on Discord wrote something for it.
        self._objEar = chat.Ear(objEngine)
        self._objChat: asyncio.Task[None] | None = None
        self._dicWrote: dict[int, list[float]] = {}
        for objAction in actions.ACTIONS:
            self.objTree.add_command(self._command(objAction), guild=self.objHome)
        self._add_panel()

    # Who may do what

    def person(self, objInteraction: discord.Interaction) -> Person:
        """Who this is, and what their Discord roles allow here."""
        objOptions, objUser = self.objEngine.settings.objBot, objInteraction.user
        setRights: frozenset[str] = frozenset({"view"}) if objOptions.blnAnyoneCanView else frozenset()
        if isinstance(objUser, discord.Member) and objInteraction.guild_id == self.objHome.id:
            lstOwn = self.objEngine.settings.objAccess.lstRoles
            # Whoever manages the Discord server counts as an admin here too.
            if objUser.guild_permissions.manage_guild:
                setRights |= access.rights("admin", lstOwn)
            for objRole in objUser.roles:
                setRights |= access.rights(objOptions.dicRoles.get(str(objRole.id), ""), lstOwn)
        return Person(f"{objUser.display_name}, on Discord", setRights)

    # Commands

    def _command(self, objAction: Action) -> app_commands.Command[Any, ..., None]:
        """Turns one action into a command with its own fields."""

        async def call(objInteraction: discord.Interaction, **dicWith: Any) -> None:
            """Somebody used the command."""
            await self.wanted(objInteraction, objAction, dicWith)

        lstFields = [
            inspect.Parameter(
                objAsk.strName,
                inspect.Parameter.KEYWORD_ONLY,
                default=inspect.Parameter.empty if objAsk.needed else objAsk.varUsual,
                annotation=app_commands.Range[int, 0, objAsk.intMost]
                if objAsk.strKind == "number"
                else app_commands.Range[str, 1, objAsk.intMost or 500],
            )
            for objAsk in objAction.tupAsks
        ]
        objFirst = inspect.Parameter(
            "objInteraction", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=discord.Interaction
        )
        call.__signature__ = inspect.Signature([objFirst, *lstFields])  # type: ignore[attr-defined]
        if objAction.tupAsks:
            app_commands.describe(
                **{objAsk.strName: self.objEngine.told(objAsk.strHelp)[:100] for objAsk in objAction.tupAsks}
            )(call)
        objCommand: app_commands.Command[Any, ..., None] = app_commands.Command(
            name=objAction.strId, description=self.objEngine.told(objAction.strHelp)[:100], callback=call
        )
        for objAsk in objAction.tupAsks:
            if fncHelp := self._helper(objAction, objAsk):
                objCommand.autocomplete(objAsk.strName)(fncHelp)
        return objCommand

    def _helper(self, objAction: Action, objAsk: actions.Ask) -> Any | None:
        """Suggests players, presets and settings while somebody types."""
        fncWords: Callable[[], list[str]]
        if objAsk.strKind == "player":
            fncWords = self._online
        elif objAction.strId == "preset":
            fncWords = self._presets
        elif objAction.strId == "setting" and objAsk.strName == "name":
            fncWords = self._settings
        elif objAsk.strName == "server":
            fncWords = self._games
        elif objAction.strId == "game":
            fncWords = partial(list, actions.GAME_DO)
        else:
            return None

        async def suggest(objInteraction: discord.Interaction, strTyped: str) -> list[app_commands.Choice[str]]:
            """The words that fit what was typed so far, only for people who may use the command."""
            if not self.person(objInteraction).may(objAction.strRight):
                return []
            strTyped = strTyped.casefold()
            lstFits = [strWord for strWord in fncWords() if strTyped in strWord.casefold()]
            return [app_commands.Choice(name=strWord[:100], value=strWord[:100]) for strWord in lstFits[:25]]

        return suggest

    def _online(self) -> list[str]:
        """The names of who is playing."""
        return [objItem.strName for objItem in self.objEngine.objSnapshot.tupPlayers or () if objItem.strName]

    def _presets(self) -> list[str]:
        """The names of the sets of settings."""
        return [objItem.strName for objItem in (*presets.BUILT_IN, *presets.saved(self.objEngine.objPaths.presets))]

    def _games(self) -> list[str]:
        """The names of the servers of other games."""
        return [objOne.strName for objOne in self.objEngine.settings.objGames.lstServers]

    @staticmethod
    def _settings() -> list[str]:
        """The names of the settings that can be changed from here."""
        setLeftOut = SECRET_KEYS | presets.PERSONAL
        return [objItem.strLabel for objItem in SETTINGS if objItem.strKey not in setLeftOut]

    def question(self, objAction: Action, dicWith: dict[str, Any]) -> str:
        """What to ask before something that throws players out. Nothing for everything else."""
        objNow = self.objEngine.objSnapshot
        if objAction.strId not in RISKY or not objNow.running:
            return ""
        strWho = text.count(objNow.objMetrics.intPlayers if objNow.objMetrics else 0, "player")
        if objAction.strId == "kill":
            return " ".join(("End the server without saving?", f"{strWho} online."))
        varMinutes = dicWith.get("minutes")
        intMinutes = 1 if varMinutes is None else int(varMinutes)
        return " ".join((QUESTIONS[objAction.strId], f"{strWho} online.", f"Warning time in minutes: {intMinutes}."))

    async def wanted(
        self, objInteraction: discord.Interaction, objAction: Action, dicWith: dict[str, Any], *, blnQuiet: bool = False
    ) -> None:
        """Somebody asked for something. Who may do it is asked once more when players would lose their game."""
        strQuestion = self.question(objAction, dicWith)
        if strQuestion and self.person(objInteraction).may(objAction.strRight):
            objView = _Sure(self, objAction.strId, dicWith)
            await objInteraction.response.send_message(self.objEngine.told(strQuestion), view=objView, ephemeral=True)
            return
        await self.answer(objInteraction, objAction, dicWith, blnQuiet=blnQuiet)

    async def answer(
        self, objInteraction: discord.Interaction, objAction: Action, dicWith: dict[str, Any], *, blnQuiet: bool = False
    ) -> None:
        """Checks the person, does what they asked for and says how it went."""
        objPerson = self.person(objInteraction)
        strRefusal = account.refusal(self.objEngine, objAction.strSwitch)
        if not strRefusal and not objPerson.may(objAction.strRight):
            strRefusal = "You do not have permission to do that."
        if strRefusal:
            await objInteraction.response.send_message(self.objEngine.told(strRefusal), ephemeral=True)
            return
        if objAction.strId == "status":
            await objInteraction.response.send_message(embed=describe(self.objEngine), ephemeral=blnQuiet)
            return
        # Typed commands can show things that are nobody else's business.
        blnQuiet = blnQuiet or objAction.strRight in ("command", "settings", "events")
        await objInteraction.response.defer(ephemeral=blnQuiet, thinking=True)
        try:
            varResult = await asyncio.to_thread(actions.perform, self.objEngine, objPerson, objAction.strId, dicWith)
        except (*actions.TROUBLE, NotAllowed) as excError:
            await self._say(objInteraction, self.objEngine.told(str(excError)))
            return
        logApp.info("%s used /%s", objPerson.strName, objAction.strId)
        strBegun = actions.answer(objAction, varResult)
        strWords = self.objEngine.told(strBegun)
        if objAction.strId == "graph":
            strWords = f"```\n{strWords}\n```"
        elif isinstance(varResult, str):
            strWords = discord.utils.escape_markdown(strWords)
        await self._say(objInteraction, strWords)
        if isinstance(varResult, Task):
            await self._say(objInteraction, self.objEngine.told(await self._ended(varResult, strBegun)))

    @staticmethod
    async def _ended(objTask: Task, strBegun: str) -> str:
        """Waits for a job and says how it ended."""
        dblUntil = time.monotonic() + WAIT_FOR_JOB
        while not objTask.objFinished.is_set() and time.monotonic() < dblUntil:
            await asyncio.sleep(1)
        if not objTask.objFinished.is_set():
            return strBegun
        return objTask.strProblem or f"{strBegun.rstrip('.')}: done."

    @staticmethod
    async def _say(objInteraction: discord.Interaction, strWords: str) -> None:
        """Writes the answer, or changes the one that is there."""
        with contextlib.suppress(discord.HTTPException):
            await objInteraction.edit_original_response(content=strWords[:LONGEST])

    # The message that keeps itself up to date

    def _add_panel(self) -> None:
        """Adds the command that posts the message with buttons."""

        async def post(objInteraction: discord.Interaction) -> None:
            """Posts it here. The earlier one is forgotten."""
            if not self.person(objInteraction).may("power"):
                strRefusal = self.objEngine.told("You do not have permission to do that.")
                await objInteraction.response.send_message(strRefusal, ephemeral=True)
                return
            await objInteraction.response.send_message(embed=describe(self.objEngine), view=_Buttons(self))
            objMessage = await objInteraction.original_response()
            objOptions = self.objEngine.settings.objBot
            objOptions.strPanelChannel, objOptions.strPanelMessage = str(objMessage.channel.id), str(objMessage.id)
            await asyncio.to_thread(self.objEngine.objStore.save)

        self.objTree.add_command(
            app_commands.Command(
                name="panel",
                description=self.objEngine.told("Post a card with buttons that stays up to date")[:100],
                callback=post,
            ),
            guild=self.objHome,
        )

    async def _freshen_panel(self) -> None:
        """Changes the card when something on it changed. A deleted card is forgotten."""
        objOptions, objNow = self.objEngine.settings.objBot, self.objEngine.objSnapshot
        if not objOptions.strPanelMessage.isdigit() or not objOptions.strPanelChannel.isdigit():
            return
        tupNow = (
            objNow.enmState,
            objNow.objMetrics and (objNow.objMetrics.intPlayers, objNow.objMetrics.intDays),
            # The time it is up changes the card once in five minutes.
            int((time.time() - objNow.dblStartedAt) // 300) if objNow.dblStartedAt else 0,
        )
        if tupNow == self._tupShown:
            return
        objChannel = self.get_partial_messageable(int(objOptions.strPanelChannel))
        try:
            await objChannel.get_partial_message(int(objOptions.strPanelMessage)).edit(embed=describe(self.objEngine))
            self._tupShown = tupNow
        except discord.NotFound:
            objOptions.strPanelMessage = objOptions.strPanelChannel = ""
            await asyncio.to_thread(self.objEngine.objStore.save)

    # The channel that counts

    async def _name_channel(self) -> None:
        """Writes the number of players into the name of a channel, as often as Discord allows it."""
        strChannel, objNow = self.objEngine.settings.objBot.strCountChannel.strip(), self.objEngine.objSnapshot
        if not strChannel.isdigit() or time.monotonic() < self._dblCount:
            return
        strName = LABELS[objNow.enmState]
        if objNow.objMetrics:
            strName = f"Players: {objNow.objMetrics.intPlayers} of {objNow.objMetrics.intMaxPlayers}"
        strName = self.objEngine.told(strName)
        if f"{strChannel} {strName}" == self._strCounted:
            return
        self._dblCount = time.monotonic() + RENAME_EVERY
        try:
            objChannel = await self.fetch_channel(int(strChannel))
            if getattr(getattr(objChannel, "guild", None), "id", 0) != self.objHome.id:
                self.fncReport("That channel is not in your Discord server.", blnStays=True)
                return
            if getattr(objChannel, "name", "") != strName:
                await objChannel.edit(name=strName)  # type: ignore[union-attr]
        except discord.NotFound:
            self.fncReport("There is no channel with that ID.", blnStays=True)
        except discord.Forbidden:
            self.fncReport("The bot needs the permission Manage Channels to show the number of players.", blnStays=True)
        else:
            self._strCounted = f"{strChannel} {strName}"
            self.fncReport("")

    # The chat of the game

    def _chat_id(self) -> int:
        """The number of the channel for the chat, or 0 when there is none."""
        strChannel = self.objEngine.settings.objBot.strChatChannel.strip()
        return int(strChannel) if strChannel.isdigit() and account.works(self.objEngine, "discord.status") else 0

    async def _keep_chat(self) -> None:
        """Shows what players write in the game, a moment later and several lines at once."""
        await self.wait_until_ready()
        while not self.is_closed():
            with contextlib.suppress(discord.DiscordException, OSError):
                await self._show_chat()
                await self._show_games()
            await asyncio.sleep(CHAT_EVERY)

    async def _show_chat(self) -> None:
        """Passes on what is new. Commands stay in the game, because there can be a code in them."""
        lstSaid = await asyncio.to_thread(self._objEar.heard)
        objOptions, strMark = self.objEngine.settings, self.objEngine.settings.objChat.strMark or "!"
        blnCommands = bool(objOptions.dicFeatures.get("chat_commands"))
        lstLines = [
            f"**{plain(objSaid.objPlayer.strName)}**: {plain(objSaid.strText)}"
            for objSaid in lstSaid
            if objSaid.strText and not (blnCommands and objSaid.strText.startswith(strMark))
        ]
        if intChannel := self._chat_id():
            await self._write(intChannel, lstLines)

    def _game_servers(self) -> list[GameServer]:
        """The servers of other games that have a channel of their own."""
        objGames = self.objEngine.objFeatures.get("games")
        if not isinstance(objGames, Games) or not account.works(self.objEngine, "discord.status"):
            return []
        return [objOne for objOne in list(objGames.dicServers.values()) if objOne.objOwn.strChannel.strip().isdigit()]

    async def _show_games(self) -> None:
        """The same for other games, each in its own channel, and beside the chat what happens there."""
        for objServer in self._game_servers():
            lstLines = [
                f"**{plain(strWho)}**: {plain(strText)}" if strWho else plain(self.objEngine.told(strText))
                for strWho, strText in objServer.news()
            ]
            await self._write(int(objServer.objOwn.strChannel), lstLines)

    async def _write(self, intChannel: int, lstLines: list[str]) -> None:
        """Writes some lines into a channel of this Discord server."""
        if not lstLines:
            return
        try:
            objChannel = self.get_channel(intChannel) or await self.fetch_channel(intChannel)
            if getattr(getattr(objChannel, "guild", None), "id", 0) != self.objHome.id:
                self.fncReport("That channel is not in your Discord server.", blnStays=True)
                return
            await objChannel.send("\n".join(lstLines)[:LONGEST])  # type: ignore[union-attr]
        except discord.NotFound:
            self.fncReport("There is no channel with that ID.", blnStays=True)
        except discord.Forbidden:
            self.fncReport("The bot may not write in the channel for the chat.", blnStays=True)

    async def on_message(self, objMessage: discord.Message) -> None:
        """Somebody wrote in a channel for the chat: everybody in the game sees it, with the name."""
        intChannel, objWho = objMessage.channel.id, objMessage.author
        if objWho.bot or getattr(objMessage.guild, "id", 0) != self.objHome.id:
            return
        blnOwn = intChannel == self._chat_id() and self.objEngine.settings.objBot.blnChatBack
        blnOwn = blnOwn and self.objEngine.objSnapshot.enmLink is Link.READY
        lstServers = [
            objOne
            for objOne in self._game_servers()
            if objOne.objOwn.blnChannelBack and int(objOne.objOwn.strChannel) == intChannel
        ]
        if not blnOwn and not lstServers:
            return
        strText = " ".join(objMessage.clean_content.split())
        dblNow = time.monotonic()
        lstWrote = [dblAt for dblAt in self._dicWrote.get(objWho.id, []) if dblNow - dblAt < SAID_IN]
        if not strText or len(lstWrote) >= MOST_SAID:
            return
        if len(self._dicWrote) > 500:
            self._dicWrote.clear()
        self._dicWrote[objWho.id] = [*lstWrote, dblNow]
        if blnOwn:
            with contextlib.suppress(*actions.TROUBLE, ValueError):
                await asyncio.to_thread(self.objEngine.say, f"{objWho.display_name}: {strText}"[:MESSAGE_LIMIT])
        for objServer in lstServers:
            with contextlib.suppress(*actions.TROUBLE, ValueError):
                await asyncio.to_thread(objServer.say_for, objWho.display_name, strText)

    # Being there

    async def setup_hook(self) -> None:
        """Tells Discord which commands there are."""
        self.add_view(_Buttons(self))
        await self.objTree.sync(guild=self.objHome)
        self._objPresence = asyncio.create_task(self._keep_presence())
        self._objChat = asyncio.create_task(self._keep_chat())

    async def on_ready(self) -> None:
        """The connection works, so the last problem is over."""
        self.fncReport("")

    async def _keep_presence(self) -> None:
        """Shows the number of players under the bot's name, and keeps the card up to date."""
        await self.wait_until_ready()
        strShown = ""
        while not self.is_closed():
            objSnapshot = self.objEngine.objSnapshot
            strLabel = LABELS[objSnapshot.enmState]
            if objSnapshot.objMetrics:
                strLabel = f"{objSnapshot.objMetrics.intPlayers} of {objSnapshot.objMetrics.intMaxPlayers} playing"
            blnOpen = account.works(self.objEngine, "discord.status")
            strLabel = self.objEngine.told(strLabel) if blnOpen else ""
            with contextlib.suppress(discord.DiscordException, OSError):
                if strLabel != strShown:
                    await self.change_presence(activity=discord.CustomActivity(name=strLabel) if strLabel else None)
                    strShown = strLabel
                if blnOpen:
                    await self._freshen_panel()
                    await self._name_channel()
            await asyncio.sleep(30)

    async def close(self) -> None:
        """Leaves Discord."""
        for objWork in (self._objPresence, self._objChat):
            if objWork is not None:
                objWork.cancel()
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
        self._tupUsing: tuple[str, ...] = ()

    def _choice(self) -> tuple[str, ...]:
        """The token, the Discord server, the language and what the bot asks Discord for."""
        objOptions = self.objEngine.settings
        return (
            self.objEngine.objSecrets.get("discord_bot_token"),
            objOptions.objBot.strServerId.strip(),
            objOptions.objInterface.strTold,
            objOptions.objInterface.strLanguage,
            str(reads_back(self.objEngine)),
        )

    def start(self) -> None:
        """Connects, if everything needed is filled in."""
        self._tupUsing = self._choice()
        strToken, strServer = self._tupUsing[:2]
        self.strProblem = ""
        if not strToken or not strServer.isdigit():
            self.strProblem = "Add the bot token and your Discord server ID to connect."
            return
        # A name alone proves nothing, so the chat needs the player list.
        self.objEngine.watch_players("discord", bool(self.objEngine.settings.objBot.strChatChannel.strip()))
        self._thrWorker = threading.Thread(target=self._run, args=(strToken,), name="discord-bot", daemon=True)
        self._thrWorker.start()

    def _report(self, strProblem: str, *, blnStays: bool = False) -> None:
        """Remembers the last problem for the page. The bot can stay connected although one thing does not work."""
        self.strProblem = strProblem
        self.blnConnected = blnStays or not strProblem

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
        except discord.PrivilegedIntentsRequired:
            self._report(
                "Turn on Message Content Intent under Bot on the Discord developer page, then turn the bot off and on."
            )
        except discord.Forbidden:
            self._report("The bot is not in that Discord server yet. Invite it, then turn the bot off and on.")
        except (discord.DiscordException, OSError) as excError:
            self._report(f"The bot stopped: {excError}")
        finally:
            self.blnConnected = False
            self._objClient = None
            self._objLoop = None

    def reload(self) -> None:
        """Connects again only when something changed that Discord is told at the start."""
        self.objEngine.watch_players("discord", bool(self.objEngine.settings.objBot.strChatChannel.strip()))
        if self._choice() != self._tupUsing:
            self.stop()
            self.start()

    def stop(self) -> None:
        """Disconnects and waits for the thread to end."""
        self.objEngine.watch_players("discord", False)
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
