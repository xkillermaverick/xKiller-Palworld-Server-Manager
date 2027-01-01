"""Settings of the server and of what is done with it by itself."""

from __future__ import annotations

from dataclasses import dataclass, field

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(slots=True)
class LaunchSettings:
    """How the server program is started."""

    intPort: int = 8211
    blnCommunity: bool = False
    strPublicIp: str = ""
    intPublicPort: int = 0
    blnPerformanceFlags: bool = False
    intWorkerThreads: int = 0
    blnJsonLog: bool = False
    blnShowConsole: bool = False
    strPriority: str = "normal"
    intCores: int = 0
    strExtra: str = ""


@dataclass(slots=True)
class WaySettings:
    """How the server runs: as a program of its own, in Wine, in a container, or looked after by another program."""

    strWay: str = "direct"
    # Keeps the server away from everything on the computer that it does not need.
    blnSandbox: bool = False
    # The Wine or Proton to use. Empty means the first one that is found.
    strWine: str = ""
    # The program for containers, the image, and the name of a container somebody else made. All can be empty.
    strTool: str = ""
    strImage: str = ""
    strContainer: str = ""
    # Who looks after the server, and what it is called there.
    strKeeper: str = ""
    strKept: str = ""
    # Where AMP, Pelican or Pterodactyl is, and who signs in. The password is kept with the other secrets.
    strUrl: str = ""
    strUser: str = ""


# What a plan can limit: its name in messages, and the setting behind it.
PLAN_NAMES = {"memory": "intMemory", "cores": "intCores", "disk": "intDisk", "backups": "intBackups"}


@dataclass(slots=True)
class PlanLimits:
    """What the plan of a rented server allows. Memory and disk space in GB, and 0 means no limit."""

    intMemory: int = 0
    intCores: int = 0
    intDisk: int = 0
    intBackups: int = 0


@dataclass(slots=True)
class ServerSettings:
    """Which server to look after and how."""

    strFolder: str = ""
    # Set when the server runs on another computer. Its password is kept with the other secrets.
    strAddress: str = ""
    intControlPort: int = 8212
    strSteamcmdFolder: str = ""
    blnStartWithApp: bool = False
    intStopTimeout: int = 90
    # Why the server is paused. Nothing can start it while there is something here.
    strHeld: str = ""
    objPlan: PlanLimits = field(default_factory=PlanLimits)
    # The time online somebody was promised, in percent. Empty for none.
    strPromise: str = ""
    # On Linux: a group of people who look after the server's files together.
    strGroup: str = ""
    objLaunch: LaunchSettings = field(default_factory=LaunchSettings)
    objWay: WaySettings = field(default_factory=WaySettings)


@dataclass(slots=True)
class RestartSettings:
    """When to restart by itself."""

    strMode: str = "daily"
    dblEveryHours: float = 6.0
    lstTimes: list[str] = field(default_factory=lambda: ["04:00"])
    lstDays: list[str] = field(default_factory=lambda: list(WEEKDAYS))
    intWarnMinutes: int = 10
    blnWaitUntilEmpty: bool = False


@dataclass(slots=True)
class PlanSettings:
    """One thing in the timetable: what to do, and when."""

    # Made once, so that what was done stays known when anything else about it changes.
    strId: str = ""
    blnOn: bool = True
    # A server of another game, or nothing for Palworld.
    strServer: str = ""
    # What to do. The text is the message, the command, the program or the name of the preset. Something this version does not know
    # becomes a harmless save.
    strDo: str = "save"
    strText: str = ""
    # When: on days of the week, every so many minutes, or once on a date such as 2026-12-31.
    strWhen: str = "days"
    strTime: str = "04:00"
    lstDays: list[str] = field(default_factory=lambda: list(WEEKDAYS))
    intEveryMinutes: int = 360
    strDate: str = ""
    # What the players notice.
    intWarnMinutes: int = 10
    strWho: str = "always"
    # Do it as soon as the app is open again when it was closed at that time.
    blnLate: bool = False
    # For a preset: after so many hours the normal settings are back. 0 keeps it.
    intHours: int = 0


@dataclass(slots=True)
class TimetableSettings:
    """Everything that happens at set times."""

    lstPlans: list[PlanSettings] = field(default_factory=list)


@dataclass(slots=True)
class CrashSettings:
    """What to do after a crash."""

    intMaxRestarts: int = 5
    intWindowMinutes: int = 30
    blnRestartAfterCleanExit: bool = False
    intFrozenMinutes: int = 5


@dataclass(slots=True)
class BackupSettings:
    """When to back up and how much to keep."""

    strFolder: str = ""
    strCopyTo: str = ""
    # A copy on the internet: none, a "webdav" folder or "s3" storage. Its password is among the app's passwords.
    strAway: str = ""
    strAwayAddress: str = ""
    strAwayUser: str = ""
    intAwayKeep: int = 30
    intEveryMinutes: int = 60
    strKeep: str = "spread"
    intKeepCount: int = 48
    intKeepDays: int = 14
    blnBeforeRestart: bool = True
    blnOnlyWhenRunning: bool = True
    blnOnlyWhenPlayed: bool = True


@dataclass(slots=True)
class SaveWatchSettings:
    """What to do when the world is no longer saved."""

    intMinutes: int = 15
    blnRestart: bool = False


@dataclass(slots=True)
class MemorySettings:
    """When to restart because of memory use."""

    dblLimitGb: float = 12.0
    intMinutes: int = 5
    intWarnMinutes: int = 5


@dataclass(slots=True)
class SizeSettings:
    """What the server has to carry, for the settings that are recommended for this computer."""

    intPeople: int = 8
    blnPlaysHere: bool = False
    # 0 counts the servers this app looks after.
    intServers: int = 0


@dataclass(slots=True)
class SleepSettings:
    """When to stop an empty server."""

    intMinutes: int = 30
    blnWakeOnJoin: bool = True


@dataclass(slots=True)
class MessageSettings:
    """Messages and commands that repeat, and the welcome."""

    strWelcome: str = "Welcome, {name}."
    intEveryMinutes: int = 30
    lstLines: list[str] = field(default_factory=list)
    # Tells everybody in the game when a player reaches a round level or number of hours.
    blnMilestones: bool = False
    intCommandMinutes: int = 60
    lstCommands: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GuestSettings:
    """Who may join."""

    dicAllowed: dict[str, str] = field(default_factory=dict)
    strMessage: str = "This server is for invited players only."


@dataclass(slots=True)
class ScannerSettings:
    """Which virus scanners look at files, and what happens with their answers."""

    blnDefender: bool = False
    blnOther: bool = False  # The one that took the place of Microsoft's: ESET, Kaspersky, Bitdefender and others.
    blnClam: bool = False
    blnLookUp: bool = False
    blnDownloads: bool = True
    # How many of the scanners at VirusTotal must agree. Single ones are wrong too often.
    intEngines: int = 5
    blnHoldUnsure: bool = False
    # Zero means that the server folder is only looked at when asked.
    intEveryDays: int = 0
    # Pictures from outside are painted again, so nothing hidden in one gets through. What a file is and what is in it
    # is checked in any case.
    blnRedraw: bool = True


@dataclass(slots=True)
class RuleSettings:
    """The app's own rules for players, and what happens to somebody who breaks one.

    What follows on a rule is "tell" (only the owner hears about it), "warn", "kick" or "ban".
    """

    lstNames: list[str] = field(default_factory=list)
    strNamesThen: str = "kick"
    lstWords: list[str] = field(default_factory=list)
    strWordsThen: str = "warn"
    # How many messages in how many seconds. Zero means as many as they like.
    intMessages: int = 0
    intSeconds: int = 10
    strMessagesThen: str = "warn"
    # Levels that the game does not have, and metres per second that nothing in it reaches.
    blnValues: bool = True
    intTopLevel: int = 80
    intTopSpeed: int = 120
    strValuesThen: str = "tell"
    # How many players may share one address. Zero means any number.
    intPerAddress: int = 0
    strAddressThen: str = "tell"
    # After this long without a step the place is given to somebody else. Zero means never.
    intAwayMinutes: int = 0
    blnAwayFull: bool = True
    # How many warnings within an hour lead to a kick. Zero means that it stays with warnings.
    intWarnings: int = 3
    dblBanHours: float = 24.0
    # Whoever has a role for the chat is one of the team.
    blnSpareTeam: bool = True


@dataclass(slots=True)
class WatchSettings:
    """What the protection watch looks at. It only informs."""

    blnGuesses: bool = True
    intWrong: int = 5
    blnStrangers: bool = True
    blnFloods: bool = True
    intLinks: int = 30
    blnPrograms: bool = True
    blnStarted: bool = True
    blnMods: bool = True
    # What belongs to the server and to this app, when somebody else changes it.
    blnSettings: bool = True
    blnWorld: bool = True
    blnBackups: bool = True
    blnApp: bool = True
    # Somebody signs in on the control panel from a browser and a network that are both new.
    blnPlaces: bool = True
    # Addresses of people and programs that may reach the control ports.
    lstKnown: list[str] = field(default_factory=list)
