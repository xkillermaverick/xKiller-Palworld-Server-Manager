"""Everything that can be asked of the server from outside the app, in one list.

The bots, the game chat, the control panel and linked managers only turn words into one of these. What an action needs,
who may ask for it and how it answers is described here once.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from . import catalog, presets, text
from .access import Person
from .engine import PROBLEMS, Busy, Engine, Link, State
from .events import Kind
from .features import BY_ID as FEATURES
from .games.talking import TalkError
from .giving import MOST_COUNT, MOST_EXP, Gift, find, give
from .rest import MESSAGE_LIMIT, Player
from .tasks import Task
from .whom import asked_by
from .worlds.game import MOST_LEVEL, objGame

if TYPE_CHECKING:
    from .games.server import GameServer

LABELS = {
    State.RUNNING: "Online",
    State.STARTING: "Starting",
    State.STOPPING: "Closing",
    State.INSTALLING: "Updating",
    State.STOPPED: "Offline",
    State.NO_SERVER: "Not set up",
}
_BARS = "▁▂▃▄▅▆▇█"


# The world setting that says how many can play at once.
PLAYERS = "ServerPlayerMaxNum"


class ActionError(ValueError):
    """What was asked for cannot be done, in words for the person who asked."""


# Everything that can go wrong while an action runs, and already has words for people.
TROUBLE = (Busy, *PROBLEMS, RuntimeError)


@dataclass(frozen=True, slots=True)
class Ask:
    """One thing an action needs to know."""

    strName: str
    strHelp: str
    # "text", "number" or "player".
    strKind: str = "text"
    varUsual: str | int | None = None
    intMost: int = 0

    @property
    def needed(self) -> bool:
        """Says if the action cannot go without it."""
        return self.varUsual is None


@dataclass(frozen=True, slots=True)
class Action:
    """One thing that can be asked for."""

    strId: str
    strHelp: str
    strRight: str
    fncDo: Callable[[Engine, dict[str, str | int]], str | Task]
    tupAsks: tuple[Ask, ...] = ()
    # What to answer while a longer job runs.
    strBegun: str = ""
    # The website can switch groups of these off before the app is activated.
    strSwitch: str = "discord.commands"


# Looking


def _status(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """How the server is doing, in a few lines."""
    objNow = objEngine.objSnapshot
    lstLines = [f"{objNow.objInfo.strName if objNow.objInfo else 'Palworld server'}: {LABELS[objNow.enmState]}"]
    if objNow.objMetrics:
        lstLines.append(f"Players: {objNow.objMetrics.intPlayers} of {objNow.objMetrics.intMaxPlayers}")
        lstLines.append(f"In-game day: {objNow.objMetrics.intDays}")
        lstLines.append(f"Server frames each second: {objNow.objMetrics.intFps}")
    if objNow.dblStartedAt:
        lstLines.append(f"Up for {text.duration(time.time() - objNow.dblStartedAt)}")
    return "\n".join(lstLines)


def _players(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """Who is playing."""
    lstNames = [f"{objItem.strName}, level {objItem.intLevel}" for objItem in objEngine.client().players()]
    return "\n".join(lstNames) or "Nobody is playing right now."


def _uptime(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """How long the server is up."""
    dblStarted = objEngine.objSnapshot.dblStartedAt
    return f"Up for {text.duration(time.time() - dblStarted)}." if dblStarted else "The server is not running."


def _day(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """The day in the game."""
    objMetrics = objEngine.objSnapshot.objMetrics
    return f"It is day {objMetrics.intDays} in the world." if objMetrics else "The server is not running."


def _events(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """The last lines of the event log, the newest last. Who signs in and from where is left out here."""
    lstAll = [objOne for objOne in objEngine.objHistory.recent() if objOne.strKind not in (Kind.PERSON, Kind.SIGN_IN)]
    return (
        "\n".join(f"{text.when(objOne.dblAt)}: {objOne.strTitle}" for objOne in lstAll[-12:]) or "Nothing has happened yet."
    )


def _next(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """The next planned restart."""
    dblDue = _due(objEngine)
    if dblDue is None:
        return "No restart is planned."
    return f"The next restart is {text.when(dblDue, blnInside=True)}, in {text.duration(max(0, dblDue - time.time()))}."


def _due(objEngine: Engine) -> float | None:
    """When the next planned restart is, or nothing."""
    objRuntime = objEngine.objFeatures.get("scheduled_restart")
    return getattr(objRuntime, "dblDueAt", None) if objRuntime else None


def _top(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """Who played the longest."""
    objRuntime = objEngine.objFeatures.get("player_log")
    if objRuntime is None:
        raise ActionError(f"This needs {FEATURES['player_log'].strTitle}, which is off.")
    lstBest = sorted(objRuntime.dicVisitors.values(), key=lambda objItem: objItem.dblSeconds, reverse=True)[:10]
    return (
        "\n".join(
            f"{intPlace}. {objItem.strName}, {text.duration(objItem.dblSeconds)}, level {objItem.intLevel}"
            for intPlace, objItem in enumerate(lstBest, 1)
        )
        or "Nobody has played yet."
    )


def spark(lstValues: Sequence[float], intWide: int = 24) -> str:
    """A small graph made of letters, for places that only show text."""
    if not lstValues:
        return ""
    dblStep = max(1.0, len(lstValues) / intWide)
    intCount = min(intWide, len(lstValues))
    lstParts = [lstValues[int(intAt * dblStep) : int((intAt + 1) * dblStep)] or [lstValues[-1]] for intAt in range(intCount)]
    lstMeans = [sum(lstPart) / len(lstPart) for lstPart in lstParts]
    dblLow, dblHigh = min(lstMeans), max(lstMeans)
    dblSpan = dblHigh - dblLow
    return "".join(_BARS[round((dblMean - dblLow) / dblSpan * (len(_BARS) - 1)) if dblSpan else 0] for dblMean in lstMeans)


def _graph(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """The last hours as three small graphs."""
    lstSamples = objEngine.objMetrics.samples()
    if len(lstSamples) < 2:
        return "There is nothing to draw yet. Ask again in a few minutes."
    objLast = lstSamples[-1]
    return "\n".join(
        (
            f"The last {text.duration(objLast.dblAt - lstSamples[0].dblAt)}",
            f"{spark([objItem.intPlayers for objItem in lstSamples])}  {text.count(objLast.intPlayers, 'player')}",
            f"{spark([objItem.intFps for objItem in lstSamples])}  {objLast.intFps} frames each second",
            f"{spark([objItem.intMemory for objItem in lstSamples])}  {text.size(objLast.intMemory)} of memory",
        )
    )


def _check(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """Looks for mistakes in the settings files."""
    lstFound = objEngine.check_settings()
    return "\n".join(f"- {objItem.strTitle}" for objItem in lstFound) or "The settings look right."


# Running


def _seconds(dicWith: dict[str, str | int]) -> int:
    """How long to warn the players."""
    return int(dicWith["minutes"]) * 60


def _start(objEngine: Engine, _dicWith: dict[str, str | int]) -> str | Task:
    """Starts the server."""
    return "The server is already running." if objEngine.objSnapshot.running else objEngine.start_server()


def _stop(objEngine: Engine, dicWith: dict[str, str | int]) -> str | Task:
    """Stops the server after a warning."""
    if not objEngine.objSnapshot.running:
        return "The server is not running."
    return objEngine.stop_server(_seconds(dicWith), strReason="Server closing")


def _restart(objEngine: Engine, dicWith: dict[str, str | int]) -> Task:
    """Restarts the server after a warning."""
    if not objEngine.objSnapshot.running:
        return objEngine.start_server()
    return objEngine.restart_server(_seconds(dicWith), strReason="Server restarting")


def _kill(objEngine: Engine, _dicWith: dict[str, str | int]) -> str | Task:
    """Ends a server that hangs. What was not saved is lost."""
    return objEngine.stop_without_saving() if objEngine.objSnapshot.running else "The server is not running."


def _cancel(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """Ends a countdown before it is over."""
    objTask = objEngine.objSnapshot.objTask
    if objTask is None or not objTask.blnCanCancel:
        return "There is nothing to cancel."
    objEngine.cancel()
    return "Cancelled."


def _later(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Moves the next planned restart."""
    objRuntime = objEngine.objFeatures.get("scheduled_restart")
    if objRuntime is None or _due(objEngine) is None:
        raise ActionError("No restart is planned.")
    dblDue = objRuntime.postpone(int(dicWith["minutes"]))
    return f"The restart moved to {text.when(dblDue, blnInside=True)}."


def _save(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """Saves the world."""
    objEngine.save_world()
    return "The world is saved."


def _back_up(objEngine: Engine, _dicWith: dict[str, str | int]) -> Task:
    """Makes a backup."""
    return objEngine.back_up()


def _update(objEngine: Engine, dicWith: dict[str, str | int]) -> Task:
    """Updates the server."""
    intSeconds = _seconds(dicWith) if objEngine.objSnapshot.running else 0
    return objEngine.install_server(intSeconds=intSeconds, blnTry=not dicWith["untested"])


def _undo_update(objEngine: Engine, _dicWith: dict[str, str | int]) -> Task:
    """Goes back to the version from before the last update."""
    return objEngine.undo_update()


def _test(objEngine: Engine, _dicWith: dict[str, str | int]) -> Task:
    """Tries the newest version on a copy."""
    return objEngine.try_update()


def _command(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Sends a typed server command."""
    return objEngine.run_command(str(dicWith["text"])).strip() or "Sent."


# Players


def find_player(objEngine: Engine, strWho: str) -> Player:
    """The one player online with this name or ID. A doubt is never settled by guessing."""
    strWanted = strWho.strip().casefold()
    lstOnline = objEngine.client().players()
    for fncFits in (
        lambda objItem: strWanted == objItem.strUserId.casefold(),
        lambda objItem: strWanted == objItem.strName.casefold(),
        lambda objItem: strWanted in objItem.strName.casefold(),
    ):
        lstFound = [objItem for objItem in lstOnline if fncFits(objItem)]
        if len(lstFound) == 1:
            return lstFound[0]
        if lstFound:
            raise ActionError(f"{text.count(len(lstFound), 'player')} fit that name. Use the player's ID instead.")
    raise ActionError(f"{strWho} is not online.")


def _say(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Shows a message to everyone in the game."""
    objEngine.say(str(dicWith["message"]))
    return "Message sent."


def _kick(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Removes a player."""
    objPlayer = find_player(objEngine, str(dicWith["player"]))
    objEngine.kick(objPlayer, str(dicWith["reason"]))
    return f"{objPlayer.strName} was removed."


def _teleport(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Puts a player beside another one."""
    objPlayer, objThere = (find_player(objEngine, str(dicWith[strWho])) for strWho in ("player", "to"))
    if objPlayer.strUserId == objThere.strUserId:
        raise ActionError("Choose two different players.")
    objEngine.bring(objPlayer.strUserId, objThere.strUserId)
    return f"{objPlayer.strName} was sent to {objThere.strName}."


def _clear(objEngine: Engine, dicWith: dict[str, str | int]) -> Task:
    """Removes everything a player built."""
    return objEngine.clear_buildings(str(dicWith["id"]), str(dicWith["name"]))


def _ban(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Bans a player, for a time or for good."""
    objPlayer = find_player(objEngine, str(dicWith["player"]))
    intHours = int(dicWith["hours"])
    objEngine.ban(objPlayer, str(dicWith["reason"]), intHours)
    return f"{objPlayer.strName} was banned{f' for {text.duration(intHours * 3600)}' if intHours else ''}."


def _unban(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Lifts a ban."""
    strUserId = str(dicWith["id"]).strip()
    objEngine.unban(strUserId)
    return f"{strUserId} may join again."


def _given(objEngine: Engine, strWho: str, objGift: Gift) -> str:
    """Gives something to one player who is online, or to everybody with "all"."""
    if strWho.strip().casefold() in ("all", "everyone", "*"):
        lstWho = [(objItem.strUserId, objItem.strName) for objItem in objEngine.client().players()]
    else:
        objPlayer = find_player(objEngine, strWho)
        lstWho = [(objPlayer.strUserId, objPlayer.strName)]
    return give(objEngine, lstWho, objGift)


def _give(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Gives so many of an item."""
    strItem = find(objGame.dicAll["items"], str(dicWith["item"]))
    return _given(objEngine, str(dicWith["player"]), Gift(dicItems={strItem: int(dicWith["count"])}))


def _give_pal(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Gives a Pal of a level."""
    strPal = find(objGame.dicAll["pals"], str(dicWith["pal"]))
    return _given(objEngine, str(dicWith["player"]), Gift(lstPals=[(strPal, int(dicWith["level"]))]))


def _give_xp(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Gives experience."""
    return _given(objEngine, str(dicWith["player"]), Gift(intExp=int(dicWith["amount"])))


def _reward(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Adds points that a player can spend in the shop."""
    objRewards = objEngine.objFeatures.get("rewards")
    if objRewards is None:
        raise ActionError(f"This needs {FEATURES['rewards'].strTitle}, which is off.")
    objPlayer = find_player(objEngine, str(dicWith["player"]))
    intPoints = objRewards.add_points(objPlayer.strUserId, objPlayer.strName, int(dicWith["points"]))
    return f"{objPlayer.strName} has {text.count(intPoints, 'point')}."


# Settings


def _presets(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """The sets of settings there are."""
    return "\n".join(f"{objItem.strName}: {objItem.strHelp}" for objItem in _all_presets(objEngine))


def _all_presets(objEngine: Engine) -> list[presets.Preset]:
    """The app's own sets and the ones saved here."""
    return [*presets.BUILT_IN, *presets.saved(objEngine.objPaths.presets)]


def _in_place(blnNow: bool) -> str:
    """Says when a change counts."""
    return "It counts now." if blnNow else "It counts after the next restart."


def _find_preset(objEngine: Engine, strName: str) -> presets.Preset:
    """A set of settings by its name."""
    strWanted = strName.strip().casefold()
    for objPreset in _all_presets(objEngine):
        if objPreset.strName.casefold() == strWanted:
            return objPreset
    raise ActionError("There is no preset with that name.")


def _preset(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Uses a set of settings."""
    objPreset = _find_preset(objEngine, str(dicWith["name"]))
    return f"{objPreset.strName} is chosen. {_in_place(objEngine.change_world_settings(objPreset.dicValues))}"


def find_setting(strName: str) -> catalog.Setting:
    """A world setting by its own name or by its words. Passwords cannot be reached this way."""
    strWanted = strName.strip().casefold()
    for objSetting in catalog.SETTINGS:
        if strWanted in (objSetting.strKey.casefold(), objSetting.strLabel.casefold()):
            if objSetting.strKey in catalog.SECRET_KEYS or objSetting.strKey in presets.PERSONAL:
                raise ActionError("That one can only be changed in the app.")
            return objSetting
    raise ActionError(f"There is no setting called {strName}.")


def _setting(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Shows a world setting, or changes it when a value is given."""
    objSetting = find_setting(str(dicWith["name"]))
    if objEngine.objWorld is None:
        raise ActionError("There is no server on this computer.")
    strValue = str(dicWith["value"]).strip()
    if not strValue:
        return f"{objSetting.strLabel}: {objEngine.objWorld.raw().get(objSetting.strKey, objSetting.strDefault)}"
    varValue = catalog.to_python(objSetting, strValue)
    blnNow = objEngine.change_world_settings({objSetting.strKey: catalog.to_raw(objSetting, varValue)})
    return f"{objSetting.strLabel} is now {strValue}. {_in_place(blnNow)}"


# Servers of other games

GAME_DO = ("start", "stop", "restart", "update", "backup")


def _games(objEngine: Engine, _dicWith: dict[str, str | int]) -> str:
    """How the servers of other games are doing, a line for each."""
    lstLines = [
        f"{objServer.objOwn.strName}: {objServer.state}"
        + (f", {text.count(objServer.players, 'player')}" if objServer.objRunner.running else "")
        for objServer in _all_games(objEngine)
    ]
    return "\n".join(lstLines) or "There is no server of another game."


def _all_games(objEngine: Engine) -> list[GameServer]:
    """Every server of another game."""
    objPart = objEngine.objFeatures.get("games")
    return list(objPart.dicServers.values()) if objPart is not None else []


def find_game(objEngine: Engine, strName: str) -> GameServer:
    """The one server with this name, or with this in its name."""
    strWanted, lstAll = strName.strip().casefold(), _all_games(objEngine)
    lstFound = [objOne for objOne in lstAll if objOne.objOwn.strName.casefold() == strWanted] or [
        objOne for objOne in lstAll if strWanted in objOne.objOwn.strName.casefold()
    ]
    if not lstFound:
        raise ActionError(f"There is no server called {strName}.")
    if len(lstFound) > 1:
        raise ActionError(f"More than one server is called {strName}. Write the whole name.")
    return lstFound[0]


def _game(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Starts, stops, restarts, updates or backs up the one that is named."""
    return do_with(find_game(objEngine, str(dicWith["server"])), str(dicWith["do"]).casefold())


def do_with(objServer: GameServer, strDo: str) -> str:
    """Starts, stops, restarts, updates or backs up one of them. Players get a minute."""
    blnRuns = objServer.objRunner.running
    if strDo not in GAME_DO:
        raise ActionError(f"Choose one of these: {', '.join(GAME_DO)}.")
    if objServer.objTask is not None:
        raise ActionError("Something else is being done.")
    if strDo == "start" and blnRuns:
        return "The server is already running."
    if strDo in ("stop", "restart") and not blnRuns:
        return "The server is not running."
    if strDo == "start":
        objServer.want(True)
    elif strDo == "backup":
        objServer.begin("Backing up", lambda objTask: objServer.copy_now(objTask))
    elif blnRuns:
        objServer.close_at(time.time() + (60 if objServer.players else 0), strDo)
    else:
        objServer.update()
    return "Started."


def _game_say(objEngine: Engine, dicWith: dict[str, str | int]) -> str:
    """Says something to everybody on one of them."""
    objServer = find_game(objEngine, str(dicWith["server"]))
    if not objServer.objRunner.running:
        return "The server is not running."
    try:
        objServer.say(str(dicWith["message"]))
    except TalkError as excError:
        raise ActionError(str(excError)) from excError
    return "Message sent."


_SERVER = Ask("server", "Name of the server")
_MINUTES = Ask("minutes", "Warn the players for this many minutes first", "number", 1, 60)
_WHO = Ask("player", "Name or ID. all means everybody who plays", "player")
_REASON = Ask("reason", "Reason shown to the player", varUsual="")

ACTIONS: tuple[Action, ...] = (
    Action("status", "Show how the server is doing", "view", _status, strSwitch="discord.status"),
    Action("players", "List who is playing", "view", _players, strSwitch="discord.status"),
    Action("uptime", "Show how long the server is up", "view", _uptime, strSwitch="discord.status"),
    Action("day", "Show which day it is in the world", "view", _day, strSwitch="discord.status"),
    Action("next", "Show when the next restart is", "view", _next, strSwitch="discord.status"),
    Action("top", "Show who played the longest", "view", _top, strSwitch="discord.status"),
    Action("graph", "Draw the last hours", "view", _graph, strSwitch="discord.status"),
    Action("start", "Start the server", "power", _start, strBegun="Starting the server."),
    Action("events", "Show what happened last", "events", _events),
    Action("stop", "Save the world and stop the server", "power", _stop, (_MINUTES,), "Stopping the server."),
    Action("restart", "Save the world and restart the server", "power", _restart, (_MINUTES,), "Restarting the server."),
    Action("cancel", "Cancel a countdown", "power", _cancel),
    Action("kill", "End the server without saving", "force", _kill, strBegun="Ending the server."),
    Action(
        "later",
        "Move the next planned restart",
        "power",
        _later,
        (Ask("minutes", "How many minutes later", "number", 30, 1440),),
    ),
    Action("save", "Save the world now", "save", _save),
    Action("backup", "Back up the world now", "save", _back_up, strBegun="Backing up the world."),
    Action(
        "update",
        "Update the server",
        "update",
        _update,
        (_MINUTES, Ask("untested", "1 updates even when the test failed", "number", 0, 1)),
        "Updating the server.",
    ),
    Action(
        "undo_update",
        "Undo the last update, and go back to the world before it",
        "update",
        _undo_update,
        strBegun="Going back.",
    ),
    Action("test", "Test the update on a copy", "update", _test, strBegun="Testing the update."),
    Action(
        "say",
        "Send a message to everyone in the game",
        "talk",
        _say,
        (Ask("message", "The message", intMost=MESSAGE_LIMIT),),
    ),
    Action("kick", "Remove a player", "kick", _kick, (Ask("player", "Name or ID", "player"), _REASON)),
    Action(
        "ban",
        "Ban a player",
        "ban",
        _ban,
        (
            Ask("player", "Name or ID", "player"),
            Ask("hours", "Hours. 0 means permanent", "number", 0, 8760),
            _REASON,
        ),
    ),
    Action(
        "teleport",
        "Send a player to another one",
        "kick",
        _teleport,
        (Ask("player", "Name or ID of a player", "player"), Ask("to", "Name or ID of the other player", "player")),
    ),
    Action(
        "clear_buildings",
        "Remove everything a player built",
        "edit",
        _clear,
        (Ask("id", "Player ID, such as steam_7656119..."), Ask("name", "Name", varUsual="")),
        strBegun="A backup is made first.",
    ),
    Action("unban", "Unban a player", "ban", _unban, (Ask("id", "Player ID, such as steam_7656119..."),)),
    Action(
        "give",
        "Give a player an item",
        "give",
        _give,
        (_WHO, Ask("count", "How many", "number", 1, MOST_COUNT), Ask("item", "The item")),
    ),
    Action(
        "give_pal",
        "Give a player a Pal",
        "give",
        _give_pal,
        (_WHO, Ask("level", "Its level", "number", 1, MOST_LEVEL), Ask("pal", "The Pal")),
    ),
    Action(
        "give_xp", "Give a player experience", "give", _give_xp, (_WHO, Ask("amount", "How much", "number", 1000, MOST_EXP))
    ),
    Action(
        "reward",
        "Give a player points for the shop",
        "give",
        _reward,
        (Ask("player", "Name or ID of a player", "player"), Ask("points", "How much", "number", 1, 1_000_000)),
    ),
    Action("presets", "List the presets", "settings", _presets),
    Action("preset", "Use a preset", "settings", _preset, (Ask("name", "Preset name"),)),
    Action(
        "setting",
        "Show or change a world setting",
        "settings",
        _setting,
        (Ask("name", "The setting"), Ask("value", "The new value. Leave it out to see the current one", varUsual="")),
    ),
    Action("check", "Look for mistakes in the settings", "settings", _check),
    Action("games", "Show the servers of other games", "view", _games, strSwitch="discord.status"),
    Action(
        "game",
        "Start, stop, restart, update or back up a server of another game",
        "games",
        _game,
        (_SERVER, Ask("do", "start, stop, restart, update or backup")),
    ),
    Action(
        "game_say",
        "Send a message to everyone on a server of another game",
        "games",
        _game_say,
        (_SERVER, Ask("message", "The message", intMost=MESSAGE_LIMIT)),
    ),
    Action("command", "Type a server command", "command", _command, (Ask("text", "The command"),)),
)
BY_ID = {objAction.strId: objAction for objAction in ACTIONS}


def _filled(objAction: Action, dicWith: Mapping[str, object]) -> dict[str, str | int]:
    """Checks what came along, and fills in what was left out."""
    dicFull: dict[str, str | int] = {}
    for objAsk in objAction.tupAsks:
        varGiven = dicWith.get(objAsk.strName)
        strGiven = "" if varGiven is None else " ".join(str(varGiven).split())
        if not strGiven:
            if objAsk.varUsual is None:
                raise ActionError(f"Add {objAsk.strName}: {objAsk.strHelp[0].lower()}{objAsk.strHelp[1:]}.")
            dicFull[objAsk.strName] = objAsk.varUsual
        elif objAsk.strKind == "number":
            if not re.fullmatch("[0-9]{1,9}", strGiven) or int(strGiven) > objAsk.intMost:
                raise ActionError(f"{objAsk.strName.capitalize()} has to be a number from 0 to {objAsk.intMost}.")
            dicFull[objAsk.strName] = int(strGiven)
        else:
            dicFull[objAsk.strName] = strGiven[: objAsk.intMost or 500]
    return dicFull


def check_plan(objPerson: Person, dicValues: Mapping[str, object]) -> None:
    """Refuses more players than somebody pays for. Without a plan there is no limit."""
    if objPerson.intPlayers and (varMost := dicValues.get(PLAYERS)):
        try:
            blnMore = float(str(varMost)) > objPerson.intPlayers
        except ValueError:
            return  # Not a number. Whoever writes it down refuses it with better words.
        if blnMore:
            raise ActionError(f"Your plan allows {objPerson.intPlayers} players.")


def _asked_for(objEngine: Engine, strId: str, dicWith: Mapping[str, str | int]) -> Mapping[str, object]:
    """The world settings that an action would change, by their own names."""
    if strId == "preset":
        return _find_preset(objEngine, str(dicWith["name"])).dicValues
    if strId == "setting":
        return {find_setting(str(dicWith["name"])).strKey: dicWith["value"]}
    return {}


def perform(objEngine: Engine, objPerson: Person, strId: str, dicWith: Mapping[str, object]) -> str | Task:
    """Does one thing for one person, after checking that they may. A longer job comes back as a task."""
    objAction = BY_ID.get(strId)
    if objAction is None:
        raise ActionError("There is no such command.")
    objPerson.need(objAction.strRight)
    dicFull = _filled(objAction, dicWith)
    if objPerson.intPlayers:
        check_plan(objPerson, _asked_for(objEngine, strId, dicFull))
    with asked_by(objPerson.strName):
        return objAction.fncDo(objEngine, dicFull)


def answer(objAction: Action, varResult: str | Task) -> str:
    """The words to answer with at once."""
    return varResult if isinstance(varResult, str) else objAction.strBegun or "Started."


def split(strLine: str) -> tuple[str, dict[str, str]]:
    """Turns a typed line such as ``ban Bob 24 spamming`` into an action and what it needs.

    The last thing an action needs takes the rest of the line. A name with spaces goes in quotes.
    """
    lstWords = _words(strLine.strip())
    if not lstWords:
        return "", {}
    objAction = BY_ID.get(lstWords[0][0].lower())
    if objAction is None:
        return lstWords[0][0].lower(), {}
    dicWith: dict[str, str] = {}
    intAt = 1
    for intPlace, objAsk in enumerate(objAction.tupAsks):
        if intAt >= len(lstWords):
            break
        strWord, intStart = lstWords[intAt]
        # "ban Bob spamming": no hours were given, so the word belongs to what comes next.
        if (
            objAsk.strKind == "number"
            and not strWord.isdigit()
            and not objAsk.needed
            and intPlace + 1 < len(objAction.tupAsks)
        ):
            continue
        if intPlace == len(objAction.tupAsks) - 1:
            strRest = strLine.strip()[intStart:].strip()
            dicWith[objAsk.strName] = strWord if intAt == len(lstWords) - 1 else strRest
        else:
            dicWith[objAsk.strName] = strWord
        intAt += 1
    return objAction.strId, dicWith


def _words(strLine: str) -> list[tuple[str, int]]:
    """The words of a line with the place where each one begins. Words in quotes stay together."""
    lstFound: list[tuple[str, int]] = []
    intAt = 0
    while intAt < len(strLine):
        if strLine[intAt].isspace():
            intAt += 1
            continue
        intStart = intAt
        if strLine[intAt] == '"' and (intEnd := strLine.find('"', intAt + 1)) > 0:
            lstFound.append((strLine[intAt + 1 : intEnd], intStart))
            intAt = intEnd + 1
            continue
        while intAt < len(strLine) and not strLine[intAt].isspace():
            intAt += 1
        lstFound.append((strLine[intStart:intAt], intStart))
    return lstFound


def usage(objAction: Action, strBefore: str = "") -> str:
    """How to type an action, such as ``!restart [minutes]``."""
    lstParts = [f"<{objAsk.strName}>" if objAsk.needed else f"[{objAsk.strName}]" for objAsk in objAction.tupAsks]
    return " ".join([f"{strBefore}{objAction.strId}", *lstParts])


def list_for(objPerson: Person, strBefore: str = "") -> str:
    """Every command this person may use."""
    lstMine = [usage(objAction, strBefore) for objAction in ACTIONS if objPerson.may(objAction.strRight)]
    return "\n".join(lstMine) or "You do not have permission to use any command."


def ready(objEngine: Engine) -> bool:
    """Says if the server answers questions right now."""
    return objEngine.objSnapshot.enmLink is Link.READY


def stamp(dblAt: float) -> str:
    """A moment for a log that people read later."""
    return datetime.fromtimestamp(dblAt).strftime("%Y-%m-%d %H:%M:%S")
