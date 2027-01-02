"""Settings of the servers of other games."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class GameServerSettings:
    """One server of another game. Its passwords are with the other secrets."""

    # Never changes, so its log, its backups and its passwords stay with it.
    strId: str = ""
    # Which game, under its name in the list of games.
    strGame: str = ""
    strName: str = ""
    strFolder: str = ""
    # Somebody started it. So it comes back with the app, and after a crash.
    blnOn: bool = False
    blnAgain: bool = True
    # Looks for a new version at each start.
    blnUpdate: bool = True
    # What was chosen in the form of the game, under its names. The ports begin with a "$".
    dicChosen: dict[str, str] = field(default_factory=dict)
    # Settings that could not be written yet, because only the game can make their file.
    lstWaiting: list[str] = field(default_factory=list)
    # More words behind its program.
    strMore: str = ""
    # A program of the host's own beside it, see ``games.helper``, the words behind that, and how many players it brings.
    strHelper: str = ""
    strHelperWords: str = ""
    intHelperPlayers: int = 0
    # Hears the chat of Halo 1 through SAPP, see ``games.sapp``.
    blnHearSapp: bool = True
    # The name of the Steam account that owns the game, for the few that Steam does not give to everybody.
    strAccount: str = ""
    # The numbers of its mods in Steam's Workshop, for games that take them there.
    lstItems: list[str] = field(default_factory=list)
    # The folder with its worlds, when the game does not say where that is.
    strWorld: str = ""
    # Hours between two backups. 0 means never.
    intCopyHours: int = 24
    intKeep: int = 7
    # The most memory in GB before it starts again, and the processor cores it may use. 0 means no limit.
    intMemory: int = 0
    intCores: int = 0
    # Minutes without a player after which it sleeps until somebody wants to join, and if it does now. 0 means never.
    intSleep: int = 0
    blnAsleep: bool = False
    # What happens when Steam has a newer version while it runs: nothing, "tell", "empty" (brought when nobody plays) or
    # "always" (also with players, after a warning).
    strNewVersion: str = "tell"
    # Another version at Steam than the usual one, such as public-test, with its password behind a space.
    strBranch: str = ""
    # What its host says about a game that is not on the list, see ``catalog.own``.
    dicOwn: dict[str, str] = field(default_factory=dict)
    # A fence around it, see ``games.fence``.
    blnSandbox: bool = False
    # What happens when it opens a command line, as somebody would who got in: "stop", "tell" or nothing.
    strWard: str = "stop"
    # What happens to somebody who probably cheats: "tell", "kick", "ban" or nothing. And whom that never touches.
    strCheaters: str = "tell"
    lstTrusted: list[str] = field(default_factory=list)
    # A ban counts only here, or on "all" servers of this game that say the same. And what one that was off still has to
    # do, such as "ban Mia".
    strBans: str = ""
    lstBanLater: list[str] = field(default_factory=list)
    # What players may vote about, see ``games.votes``: nothing, "kick", "map" or "all", and how many percent have to agree.
    strVotes: str = ""
    intVotePart: int = 60
    # House rules, see ``games.manners``: the highest ping, minutes without a point, and how uneven somebody may make the
    # teams. 0 means no rule. What follows is "tell", "warn" or "kick", and a kick always comes after a warning.
    intPing: int = 0
    strPingThen: str = "kick"
    # Seconds over which the ping is measured, because everybody has a bad moment, and if it only matters when "full".
    intPingSeconds: int = 45
    strPingWhen: str = ""
    intIdle: int = 0
    strIdleThen: str = "kick"
    intUneven: int = 0
    strUnevenThen: str = "warn"
    # The ranks that may play here, and if somebody new may, whose rank says nothing yet.
    intRankLow: int = 0
    intRankHigh: int = 0
    strRankThen: str = "kick"
    # So many rounds somebody new plays before the lowest rank counts for them. 0 means that it counts at once.
    intNewRounds: int = 10
    # Somebody new begins with a rank that fits what their account tells ("known"), or at 1 (nothing).
    strNewBegin: str = "known"
    # Who was banned for the rank. They may come back as soon as it fits.
    lstRankBanned: list[str] = field(default_factory=list)
    # Seconds between a warning and what follows.
    intGrace: int = 45
    # How the rank counts, see ``games.rating``: what a win over an equal is worth, how much of that a loss costs in
    # percent, and how many people must have played for how many seconds.
    intWinWorth: int = 100
    intLossPart: int = 100
    intRankPlayers: int = 2
    intRankSeconds: int = 60
    # Own words for what the app says in the game, see ``games.houserules``.
    dicSayings: dict[str, str] = field(default_factory=dict)
    # When the assistant answers in its chat: as everywhere ("on"), never (nothing), or a way of its own, see
    # ``core/parts/assistant.py``.
    strAssistant: str = "on"
    # The same for who answers, how it talks, and what it may do there.
    strMind: str = "on"
    strMask: str = "on"
    strMayAsk: str = "on"
    strMayTalk: str = "on"
    strMayTips: str = "on"
    strMayServer: str = "on"
    strMayRank: str = "on"
    strMayNote: str = "on"
    strMayDo: str = "on"
    strMayHomework: str = "on"
    strMayBuild: str = "on"
    # Counts who plays how much and how well, see ``games.ladder``, and tells everybody in the game of a new level.
    blnLadder: bool = True
    blnLevels: bool = False
    # The rank of a player is the same on all servers of this game, see ``games.ranks``.
    blnOneRank: bool = True
    # xkillerclan.com shows it beside the Palworld server, with its ranking, and can control it.
    blnWebsite: bool = False
    # Whose coming is told.
    lstWatched: list[str] = field(default_factory=list)
    # A channel on Discord only for this server, by its ID: what happens, the chat of the game, and back into the game.
    strChannel: str = ""
    blnChannelNews: bool = True
    blnChannelChat: bool = True
    blnChannelBack: bool = False
    # Programs that somebody said belong to it.
    lstUsual: list[str] = field(default_factory=list)
    # When it starts again each day, such as 05:00. Empty means never.
    strRestartAt: str = ""


@dataclass(slots=True)
class GameServersSettings:
    """All of them."""

    lstServers: list[GameServerSettings] = field(default_factory=list)
