"""Everything the user can choose, saved as one readable JSON file."""

from __future__ import annotations

import logging
import shutil
import types
import typing
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from . import settingnames
from .access import Role
from .files import plain_name, read_json, write_json
from .language import NAMES

logApp = logging.getLogger(__name__)

SETTINGS_VERSION = 2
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
    intEveryMinutes: int = 60
    strKeep: str = "spread"
    intKeepCount: int = 48
    intKeepDays: int = 14
    blnBeforeRestart: bool = True
    blnOnlyWhenRunning: bool = True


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
    intCommandMinutes: int = 60
    lstCommands: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GuestSettings:
    """Who may join."""

    dicAllowed: dict[str, str] = field(default_factory=dict)
    strMessage: str = "This server is for invited players only."


@dataclass(slots=True)
class ServerUpdateSettings:
    """When to look for a new version of the server."""

    dblCheckHours: float = 2.0
    blnInstall: bool = True
    intWarnMinutes: int = 10
    # A new Palworld usually needs a new PalDefender, so they are updated together.
    blnGuardToo: bool = True
    # No new version until this is turned off, not even by hand.
    blnStay: bool = False
    # How many older versions stay on the disk to go back to.
    intKeepVersions: int = 1
    # Steam gives older servers only to an account that owns the game. The password is never here.
    strSteamAccount: str = ""


@dataclass(slots=True)
class AddonUpdateSettings:
    """What to do with a new version of an add-on."""

    blnInstall: bool = False


@dataclass(slots=True)
class ModStoreSettings:
    """Which websites with mods are used, and what happens with new versions. Each one is off until it is chosen."""

    blnNexus: bool = False
    blnThunder: bool = False
    blnLook: bool = True
    blnInstall: bool = False


@dataclass(slots=True)
class TransferSettings:
    """How downloads and uploads are moved."""

    strFolder: str = ""
    intAtOnce: int = 3
    intKbPerSecond: int = 0


@dataclass(slots=True)
class ScannerSettings:
    """Which virus scanners look at files, and what happens with their answers."""

    blnDefender: bool = False
    blnClam: bool = False
    blnLookUp: bool = False
    blnDownloads: bool = True
    # How many of the scanners at VirusTotal must agree. Single ones are wrong too often.
    intEngines: int = 5
    blnHoldUnsure: bool = False
    # Zero means that the server folder is only looked at when asked.
    intEveryDays: int = 0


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
    # Whoever has a permission list for the chat is one of the team.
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
    # Somebody signs in on the control site from a browser and a network that are both new.
    blnPlaces: bool = True
    # Addresses of people and programs that may reach the control ports.
    lstKnown: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PieceUpdateSettings:
    """What to do with new versions of the packages this app uses."""

    blnInstall: bool = False


@dataclass(slots=True)
class DiscordWebhookSettings:
    """Alerts to a Discord channel. The address itself is kept with the passwords."""

    blnEnabled: bool = False
    strName: str = "Palworld server"


@dataclass(slots=True)
class EmailSettings:
    """Alerts by email."""

    blnEnabled: bool = False
    strHost: str = "smtp.gmail.com"
    intPort: int = 587
    strSecurity: str = "starttls"
    strUsername: str = ""
    strSender: str = ""
    lstRecipients: list[str] = field(default_factory=list)


@dataclass(slots=True)
class NtfySettings:
    """Alerts to a phone through ntfy."""

    blnEnabled: bool = False
    strServer: str = "https://ntfy.sh"


@dataclass(slots=True)
class PushoverSettings:
    """Alerts to a phone through Pushover."""

    blnEnabled: bool = False
    strDevice: str = ""
    # Problems get through while the phone is silent.
    blnLoud: bool = True


@dataclass(slots=True)
class TelegramAlertSettings:
    """Alerts through the Telegram bot. Without a chat they go to everybody the bot knows."""

    blnEnabled: bool = False
    strChat: str = ""


@dataclass(slots=True)
class SlackSettings:
    """Alerts to a Slack channel. The address itself is kept with the passwords."""

    blnEnabled: bool = False


@dataclass(slots=True)
class WebhookSettings:
    """Alerts to any other web address."""

    blnEnabled: bool = False


@dataclass(slots=True)
class NotificationSettings:
    """Which events send an alert, and to where."""

    lstKinds: list[str] = field(
        default_factory=lambda: [
            "server.crashed",
            "server.crash_reason",
            "server.gave_up",
            "backup.failed",
            "save.stalled",
            "server.memory_high",
            "task.failed",
            "servers.unreachable",
            "protection.watch",
            "player.rule",
        ]
    )
    objDiscord: DiscordWebhookSettings = field(default_factory=DiscordWebhookSettings)
    objEmail: EmailSettings = field(default_factory=EmailSettings)
    objNtfy: NtfySettings = field(default_factory=NtfySettings)
    objPushover: PushoverSettings = field(default_factory=PushoverSettings)
    objTelegram: TelegramAlertSettings = field(default_factory=TelegramAlertSettings)
    objSlack: SlackSettings = field(default_factory=SlackSettings)
    objWebhook: WebhookSettings = field(default_factory=WebhookSettings)

    def is_on(self, strWay: str) -> bool:
        """Says if one way to send alerts is on, by the name used in notify.SENDERS."""
        return bool(getattr(self, f"obj{strWay.capitalize()}").blnEnabled)


@dataclass(slots=True)
class AccessSettings:
    """The user's own permission lists, beside the four that are always there."""

    lstRoles: list[Role] = field(default_factory=list)


@dataclass(slots=True)
class BotSettings:
    """Who may use the Discord bot."""

    strServerId: str = ""
    # Which permission list goes with which Discord role, by the role's ID.
    dicRoles: dict[str, str] = field(default_factory=dict)
    dicRoleNames: dict[str, str] = field(default_factory=dict)
    blnAnyoneCanView: bool = True
    # The message with buttons that keeps itself up to date, and the channel it is in.
    strPanelChannel: str = ""
    strPanelMessage: str = ""


@dataclass(slots=True)
class TelegramSettings:
    """Who may use the Telegram bot."""

    # Which permission list goes with which person, by their Telegram ID, and what to call them.
    dicPeople: dict[str, str] = field(default_factory=dict)
    dicNames: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ChatSettings:
    """Commands typed in the game's own chat."""

    strMark: str = "!"
    # Which permission list goes with which player, by the player's ID, and what to call them.
    dicPeople: dict[str, str] = field(default_factory=dict)
    dicNames: dict[str, str] = field(default_factory=dict)
    blnAnyoneCanView: bool = True
    # Ask for a code first, which only the real player gets to see. This needs PalDefender.
    blnCheckTwice: bool = True


@dataclass(slots=True)
class StandingSettings:
    """What the website said last about a sign-in or a product key, for the times when it cannot be reached."""

    strAccount: str = ""
    blnActive: bool = False
    intOfflineDays: int = 0
    strWarning: str = ""
    dblAnswered: float = 0.0
    # Why the account may not do anything right now, in the website's words.
    strRefused: str = ""


@dataclass(slots=True)
class RemoteSettings:
    """The website. The tokens themselves are in the computer's password store, never here."""

    # Offline mode: nothing is sent to the website and nothing is asked there.
    blnOffline: bool = False
    strMachine: str = ""
    objAccount: StandingSettings = field(default_factory=StandingSettings)
    objKey: StandingSettings = field(default_factory=StandingSettings)
    # The account that the person at this computer allowed to control the app.
    strAllowed: str = ""
    # The website said that it can control this app.
    blnWebsiteCan: bool = False
    intWarnMinutes: int = 1
    # The orders the person at this computer does not take from the website.
    lstRefused: list[str] = field(default_factory=list)
    strEnded: str = ""
    # What the website lets everybody use before the app is activated.
    dicFree: dict[str, bool] = field(default_factory=dict)


@dataclass(slots=True)
class SiteSettings:
    """The app's own website, for a browser or a phone. The accounts are in a file of their own."""

    intPort: int = 8480
    # Who can reach it: this computer ("here"), this network ("home") or anybody with the address ("everywhere").
    strReach: str = "home"
    blnSecure: bool = True
    # A certificate of your own. Without one the app makes one, and the browser asks once.
    strCertificate: str = ""
    strCertificateKey: str = ""
    # Names the site is reached under, such as palworld.example.com, and programs that pass visitors on to it.
    lstNames: list[str] = field(default_factory=list)
    lstProxies: list[str] = field(default_factory=list)
    # What it looks like. Empty means the same as the app.
    strTitle: str = ""
    strWelcome: str = ""
    strAccent: str = ""
    # A theme file for the site alone. "none" means the standard colors, whatever the app uses.
    strThemeFile: str = ""
    strPicture: str = ""
    # Pages nobody gets to see, whatever they may do.
    lstHidden: list[str] = field(default_factory=list)
    # Shows if the server is up and how many people play, without signing in.
    blnPublic: bool = False
    intStayDays: int = 14
    intIdleHours: int = 48
    strTwoStep: str = "offered"
    # Protection against attackers.
    blnShield: bool = True
    intTries: int = 5
    intBlockMinutes: int = 15
    intPerMinute: int = 300
    blnTraps: bool = True
    lstOnly: list[str] = field(default_factory=list)
    lstRefused: list[str] = field(default_factory=list)
    # Two letters for each country. They come from the program that passes visitors on, such as Cloudflare.
    lstCountries: list[str] = field(default_factory=list)
    blnOnlyCountries: bool = False
    # The one folder whose files can be reached. Without a folder, or with all three off, there are no files at all.
    strFolder: str = ""
    blnLook: bool = False
    blnUpload: bool = False
    blnRemove: bool = False
    intFileMb: int = 512
    blnPrograms: bool = False
    intBinDays: int = 30
    # Managers on other computers may link themselves, each with a permission list. They need no account.
    blnManagers: bool = False


@dataclass(slots=True)
class UseSettings:
    """Whether the app is used for fun or for a business. It never leaves this computer."""

    strUse: str = "personal"
    # The signs the app already asked about, so that it never asks twice.
    lstAnswered: list[str] = field(default_factory=list)


@dataclass(slots=True)
class InterfaceSettings:
    """How the app looks and behaves."""

    # The language of the window. "auto" follows the computer.
    strLanguage: str = "auto"
    strTheme: str = "dark"
    # The theme file with the colors. Empty means the ones of the app. The accent can be "theme", for the file's own.
    strThemeFile: str = ""
    strAccent: str = "blue"
    # What the server is shown in: a landscape, or a picture of your own.
    strLandscape: str = "hills"
    strPicture: str = ""
    # Larger controls for fingers: "auto" follows what is in use, "on" and "off" stay that way.
    strTouch: str = "auto"
    intScale: int = 100
    blnCloseToTray: bool = True
    blnStartMinimized: bool = False
    blnStartWithWindows: bool = False
    # Windows only. The app asks for it when it opens.
    blnAsAdministrator: bool = False
    strMapPicture: str = ""
    # Everything older than this was seen in the notification list.
    dblReadAt: float = 0.0


@dataclass(slots=True)
class AppSettings:
    """Everything the user can choose. This is what settings.json holds."""

    intVersion: int = SETTINGS_VERSION
    dicFeatures: dict[str, bool] = field(default_factory=lambda: {"app_updates": True})
    objServer: ServerSettings = field(default_factory=ServerSettings)
    objRestart: RestartSettings = field(default_factory=RestartSettings)
    objCrash: CrashSettings = field(default_factory=CrashSettings)
    objBackup: BackupSettings = field(default_factory=BackupSettings)
    objSaveWatch: SaveWatchSettings = field(default_factory=SaveWatchSettings)
    objMemory: MemorySettings = field(default_factory=MemorySettings)
    objSleep: SleepSettings = field(default_factory=SleepSettings)
    objSize: SizeSettings = field(default_factory=SizeSettings)
    objMessages: MessageSettings = field(default_factory=MessageSettings)
    objGuests: GuestSettings = field(default_factory=GuestSettings)
    objServerUpdate: ServerUpdateSettings = field(default_factory=ServerUpdateSettings)
    objAddonUpdate: AddonUpdateSettings = field(default_factory=AddonUpdateSettings)
    objModStore: ModStoreSettings = field(default_factory=ModStoreSettings)
    objTransfers: TransferSettings = field(default_factory=TransferSettings)
    objScanner: ScannerSettings = field(default_factory=ScannerSettings)
    objRules: RuleSettings = field(default_factory=RuleSettings)
    objWatch: WatchSettings = field(default_factory=WatchSettings)
    objPieceUpdate: PieceUpdateSettings = field(default_factory=PieceUpdateSettings)
    objNotifications: NotificationSettings = field(default_factory=NotificationSettings)
    objAccess: AccessSettings = field(default_factory=AccessSettings)
    objBot: BotSettings = field(default_factory=BotSettings)
    objTelegram: TelegramSettings = field(default_factory=TelegramSettings)
    objChat: ChatSettings = field(default_factory=ChatSettings)
    dicThemes: dict[str, str] = field(default_factory=dict)
    dicTimedBans: dict[str, float] = field(default_factory=dict)
    objRemote: RemoteSettings = field(default_factory=RemoteSettings)
    objSite: SiteSettings = field(default_factory=SiteSettings)
    objUse: UseSettings = field(default_factory=UseSettings)
    objInterface: InterfaceSettings = field(default_factory=InterfaceSettings)


LIMITS: dict[tuple[type, str], tuple[float, float]] = {
    (LaunchSettings, "intPort"): (1, 65535),
    (LaunchSettings, "intPublicPort"): (0, 65535),
    (LaunchSettings, "intWorkerThreads"): (0, 256),
    (LaunchSettings, "intCores"): (0, 256),
    (ServerSettings, "intStopTimeout"): (15, 900),
    (RestartSettings, "dblEveryHours"): (1, 168),
    (RestartSettings, "intWarnMinutes"): (0, 60),
    (CrashSettings, "intMaxRestarts"): (1, 50),
    (CrashSettings, "intWindowMinutes"): (5, 1440),
    (CrashSettings, "intFrozenMinutes"): (0, 120),
    (BackupSettings, "intEveryMinutes"): (5, 10080),
    (BackupSettings, "intKeepCount"): (1, 5000),
    (BackupSettings, "intKeepDays"): (0, 3650),
    (SaveWatchSettings, "intMinutes"): (3, 1440),
    (MemorySettings, "dblLimitGb"): (1, 1024),
    (SizeSettings, "intPeople"): (1, 32),
    (SizeSettings, "intServers"): (0, 50),
    (MemorySettings, "intMinutes"): (1, 120),
    (MemorySettings, "intWarnMinutes"): (0, 60),
    (SleepSettings, "intMinutes"): (5, 1440),
    (MessageSettings, "intEveryMinutes"): (1, 1440),
    (MessageSettings, "intCommandMinutes"): (1, 10080),
    (ServerUpdateSettings, "dblCheckHours"): (0.5, 168),
    (ServerUpdateSettings, "intWarnMinutes"): (0, 60),
    (ServerUpdateSettings, "intKeepVersions"): (0, 9),
    (ScannerSettings, "intEngines"): (1, 70),
    (ScannerSettings, "intEveryDays"): (0, 60),
    (RuleSettings, "intMessages"): (0, 50),
    (RuleSettings, "intSeconds"): (3, 120),
    (RuleSettings, "intTopLevel"): (1, 999),
    (RuleSettings, "intTopSpeed"): (30, 5000),
    (RuleSettings, "intPerAddress"): (0, 32),
    (RuleSettings, "intAwayMinutes"): (0, 720),
    (RuleSettings, "intWarnings"): (0, 20),
    (RuleSettings, "dblBanHours"): (0.5, 8760),
    (WatchSettings, "intWrong"): (2, 100),
    (WatchSettings, "intLinks"): (5, 1000),
    (TransferSettings, "intAtOnce"): (1, 10),
    (TransferSettings, "intKbPerSecond"): (0, 1024 * 1024),
    (EmailSettings, "intPort"): (1, 65535),
    (RemoteSettings, "intWarnMinutes"): (0, 60),
    (SiteSettings, "intPort"): (1, 65535),
    (SiteSettings, "intStayDays"): (1, 90),
    (SiteSettings, "intIdleHours"): (1, 720),
    (SiteSettings, "intTries"): (3, 50),
    (SiteSettings, "intBlockMinutes"): (1, 1440),
    (SiteSettings, "intPerMinute"): (60, 10000),
    (SiteSettings, "intFileMb"): (1, 20480),
    (SiteSettings, "intBinDays"): (1, 365),
    (InterfaceSettings, "intScale"): (70, 200),
}

CHOICES: dict[tuple[type, str], tuple[str, ...]] = {
    (LaunchSettings, "strPriority"): ("normal", "above", "high"),
    (WaySettings, "strWay"): ("direct", "wine", "container", "kept"),
    (WaySettings, "strKeeper"): ("", "systemd", "linuxgsm", "service", "container", "amp", "panel"),
    (RestartSettings, "strMode"): ("daily", "interval"),
    (BackupSettings, "strKeep"): ("spread", "count"),
    (EmailSettings, "strSecurity"): ("starttls", "tls", "none"),
    (SiteSettings, "strReach"): ("here", "home", "everywhere"),
    (SiteSettings, "strTwoStep"): ("offered", "needed"),
    **{
        (RuleSettings, strName): ("tell", "warn", "kick", "ban")
        for strName in ("strNamesThen", "strWordsThen", "strMessagesThen", "strValuesThen", "strAddressThen")
    },
    (UseSettings, "strUse"): ("personal", "business"),
    (InterfaceSettings, "strLanguage"): ("auto", *NAMES),
    (InterfaceSettings, "strTheme"): ("dark", "light", "system"),
}

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off", ""}


def to_bool(varValue: Any) -> bool:
    """Understand saved switches written as text, so 'off' really means off."""
    if isinstance(varValue, str):
        strText = varValue.strip().lower()
        if strText in _TRUE:
            return True
        if strText in _FALSE:
            return False
        raise ValueError(f"{varValue!r} is not on or off")
    return bool(varValue)


def _coerce(varKind: Any, varValue: Any) -> Any:
    """Turns a value from the file into the kind this setting needs, or refuses it."""
    varOrigin = get_origin(varKind)
    if varOrigin in (Union, types.UnionType):
        for varOption in get_args(varKind):
            if varOption is not type(None):
                return None if varValue is None else _coerce(varOption, varValue)
    if varOrigin is list:
        if not isinstance(varValue, list):
            raise ValueError("expected a list")
        (varInner,) = get_args(varKind)
        return [_coerce(varInner, varItem) for varItem in varValue]
    if varOrigin is dict:
        if not isinstance(varValue, dict):
            raise ValueError("expected a group of values")
        _, varInner = get_args(varKind)
        return {str(strKey): _coerce(varInner, varItem) for strKey, varItem in varValue.items()}
    if is_dataclass(varKind):
        if not isinstance(varValue, dict):
            raise ValueError("expected a group of values")
        return from_dict(typing.cast(type, varKind), varValue)
    if varKind is bool:
        return to_bool(varValue)
    if varKind in (int, float):
        if isinstance(varValue, bool):
            raise ValueError("expected a number")
        dblNumber = float(varValue)
        if dblNumber != dblNumber or dblNumber in (float("inf"), float("-inf")):
            raise ValueError("expected a real number")
        return int(dblNumber) if varKind is int else dblNumber
    if varKind is str:
        if not isinstance(varValue, (str, int, float)):
            raise ValueError("expected text")
        return str(varValue)
    return varValue


def from_dict[T](cls: type[T], varRaw: Any) -> T:
    """Build settings from saved data, keeping the default for anything unusable."""
    objResult = cls()
    if not isinstance(varRaw, dict):
        return objResult
    dicHints = get_type_hints(cls)
    for objItem in fields(typing.cast(Any, cls)):
        strSaved = plain_name(objItem.name)
        if strSaved not in varRaw:
            continue
        varKind = dicHints[objItem.name]
        if is_dataclass(varKind):
            setattr(objResult, objItem.name, from_dict(typing.cast(type, varKind), varRaw[strSaved]))
            continue
        try:
            varValue = _coerce(varKind, varRaw[strSaved])
        except (TypeError, ValueError, OverflowError):
            logApp.warning("Ignored an unusable saved value for %s.%s", cls.__name__, objItem.name)
            continue
        tupLimits = LIMITS.get((cls, objItem.name))
        if tupLimits:
            varValue = varKind(min(max(varValue, tupLimits[0]), tupLimits[1]))
        tupChoices = CHOICES.get((cls, objItem.name))
        if tupChoices and varValue not in tupChoices:
            continue
        setattr(objResult, objItem.name, varValue)
    return objResult


def to_dict(varValue: Any) -> Any:
    """Turn settings into plain values to save, under names without the prefix."""
    if is_dataclass(varValue) and not isinstance(varValue, type):
        return {plain_name(objItem.name): to_dict(getattr(varValue, objItem.name)) for objItem in fields(varValue)}
    if isinstance(varValue, list):
        return [to_dict(varItem) for varItem in varValue]
    if isinstance(varValue, dict):
        return {strKey: to_dict(varItem) for strKey, varItem in varValue.items()}
    return varValue


class SettingsStore:
    """Loads once, saves on request, and keeps the last good copy."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the settings, or starts with the usual ones."""
        self.pthLocation = pthLocation
        self.blnFirstRun = False
        self.blnRecovered = False
        self.objValue = self._load()
        self._dicSaved = to_dict(self.objValue)

    @property
    def _spare(self) -> Path:
        """The copy of the settings from one change earlier."""
        return self.pthLocation.with_suffix(".previous.json")

    def _load(self) -> AppSettings:
        """Reads the file. A damaged one is set aside and the earlier copy is used."""
        varRaw = read_json(self.pthLocation)
        if varRaw is None:
            if self.pthLocation.exists():
                self.blnRecovered = True
                strStamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                try:
                    shutil.copy2(self.pthLocation, self.pthLocation.with_name(f"settings.damaged-{strStamp}.json"))
                except OSError:
                    logApp.warning("Could not set the damaged settings file aside", exc_info=True)
            varRaw = read_json(self._spare)
            if varRaw is None:
                self.blnFirstRun = not self.blnRecovered
                return AppSettings()
            self.blnRecovered = True
        objSettings = from_dict(AppSettings, varRaw)
        objSettings.intVersion = SETTINGS_VERSION
        return objSettings

    def save(self) -> None:
        """Writes the settings and keeps the earlier copy."""
        if self.pthLocation.exists() and read_json(self.pthLocation) is not None:
            try:
                shutil.copy2(self.pthLocation, self._spare)
            except OSError:
                logApp.warning("Could not keep the previous settings", exc_info=True)
        self._dicSaved = to_dict(self.objValue)
        write_json(self.pthLocation, self._dicSaved)

    def changes(self) -> list[tuple[str, str]]:
        """What is different from the last time it was saved, in words for the event log."""
        return _differences("", self._dicSaved, to_dict(self.objValue))


# Kept by the app for itself, so a change there was not made by anybody.
_OWN = (
    *("version", "access.", "remote.", "use.", "interface.read_at", "timed_bans", "bot.panel"),
    # The list of people writes its own events, with names in them.
    *("bot.role", "telegram.people", "telegram.names", "chat.people", "chat.names"),
)


def _differences(strPath: str, varOld: Any, varNew: Any) -> list[tuple[str, str]]:
    """Goes through two sets of saved values side by side."""
    if strPath.startswith(_OWN) or varOld == varNew:
        return []
    if isinstance(varNew, dict) and isinstance(varOld, dict):
        return [
            tupItem
            for strKey in {**varOld, **varNew}
            for tupItem in _differences(f"{strPath}.{strKey}" if strPath else strKey, varOld.get(strKey), varNew.get(strKey))
        ]
    strOld, strNew = (settingnames.value_of(strPath, varOne) for varOne in (varOld, varNew))
    return [(_name_of(strPath), f"{strOld} → {strNew}"[:300])]


def _name_of(strPath: str) -> str:
    """A setting the way the event log names it. A feature has a name that people know."""
    from .features import BY_ID

    strGroup, _, strId = strPath.partition(".")
    if strGroup == "features" and strId in BY_ID:
        return f"Feature: {BY_ID[strId].strTitle}"
    return settingnames.name_of(strPath)
