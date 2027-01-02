"""Settings of the app itself, and all of them together."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .games import GameServersSettings
from .notices import AccessSettings, AssistantSettings, BotSettings, ChatSettings, NotificationSettings, TelegramSettings
from .remote import BrandSettings, HomeNameSettings, RemoteSettings, SiteSettings
from .rewards import RewardSettings
from .server import (
    BackupSettings,
    CrashSettings,
    GuestSettings,
    MemorySettings,
    MessageSettings,
    RestartSettings,
    RuleSettings,
    SaveWatchSettings,
    ScannerSettings,
    ServerSettings,
    SizeSettings,
    SleepSettings,
    TimetableSettings,
    WatchSettings,
)
from .updates import AddonUpdateSettings, ModStoreSettings, PieceUpdateSettings, ServerUpdateSettings, TransferSettings
from .websites import WebsitesSettings

SETTINGS_VERSION = 2


@dataclass(slots=True)
class UseSettings:
    """Whether the app is used for fun or for a business, and what the website's owner says about it."""

    strUse: str = "personal"
    # When the website answered for the first time. 0 means that this install is not activated yet.
    dblActivated: float = 0.0
    # What was read about the license, so that it is not said twice.
    lstAnswered: list[str] = field(default_factory=list)
    # Since when a commercial part is in use without a license. 0 means it is not.
    dblUnlicensed: float = 0.0
    # What the website's owner decided about this install: "" for nothing, "open" while a report waits for an answer,
    # "business" or "blocked". A block can be for the address on the internet instead of this install.
    strVerdict: str = ""
    blnByAddress: bool = False
    # The block is there because the code of this copy was changed.
    blnForChanges: bool = False
    # The website's owner looked at a request to be unblocked and said no.
    blnRefused: bool = False
    # Signs of a business that somebody here reported as a false alarm, and the ones the website's owner agreed with.
    lstReported: list[str] = field(default_factory=list)
    lstCleared: list[str] = field(default_factory=list)
    # The reports that still have to be sent: the sign, and the text it was found in. The note is what somebody added.
    dicReports: dict[str, str] = field(default_factory=dict)
    strNote: str = ""
    # How often a business without a license was reminded, when that was last, and who did not read it yet.
    intReminders: int = 0
    dblReminded: float = 0.0
    blnOwnerReads: bool = False
    blnPlayersRead: bool = False
    # How many daily reminders were closed one after the other.
    intClosed: int = 0
    # What on this computer keeps the website away although it works for others, on how many days that was so, and when
    # the last of them was counted. See core/outside.py.
    strKeptAway: str = ""
    intKeptDays: int = 0
    dblKeptLast: float = 0.0


@dataclass(slots=True)
class InterfaceSettings:
    """How the app looks and behaves."""

    # Changes to the app's own files that somebody wants to keep. See Look.mark in core/ownfiles.py.
    strKeptChanges: str = ""
    # The language of the window. "auto" follows the computer.
    strLanguage: str = "auto"
    # The language of alerts, of the bots and of what the app says in the game. "app" is the one of the window.
    strTold: str = "app"
    strTheme: str = "dark"
    # The theme file with the colors. Empty means the ones of the app. The accent can be "theme", for the file's own.
    strThemeFile: str = ""
    strAccent: str = "blue"
    # What the server is shown in: a landscape, or a picture of your own.
    strLandscape: str = "hills"
    strPicture: str = ""
    # What the user changed about the look by hand, under the names in core/skin.py. The rest comes from the theme file
    # and from the system.
    dicLook: dict[str, Any] = field(default_factory=dict)
    # The colors the user mixed, under "light" and "dark". They lie on top of the theme file and the accent.
    dicColors: dict[str, Any] = field(default_factory=dict)
    # The order of the pages and of the cards on the dashboard, what is put away, and own names for pages.
    lstPages: list[str] = field(default_factory=list)
    lstPagesAway: list[str] = field(default_factory=list)
    dicPageNames: dict[str, str] = field(default_factory=dict)
    lstCards: list[str] = field(default_factory=list)
    lstCardsAway: list[str] = field(default_factory=list)
    # Larger controls for fingers: "auto" follows what is in use, "on" and "off" stay that way.
    strTouch: str = "auto"
    intScale: int = 100
    blnCloseToTray: bool = True
    blnStartMinimized: bool = False
    # The logo that comes together while the app opens.
    blnStartScreen: bool = True
    blnStartWithWindows: bool = False
    # Windows only. The app asks for it when it opens.
    blnAsAdministrator: bool = False
    strMapPicture: str = ""
    # The user's own pins on the map: "12, -340" and what is there.
    dicMapPins: dict[str, str] = field(default_factory=dict)
    # Everything older than this was seen in the notification list.
    dblReadAt: float = 0.0
    # Wishes on holidays, and messages from the website's owner.
    blnGreetings: bool = True
    # The event log as files to keep, one for each month, and how its text looks.
    blnEventFile: bool = True
    strEventDesign: str = "timeline"
    # The hint that xkillerclan.com has offers of partners.
    blnPartners: bool = True


@dataclass(slots=True)
class AppSettings:
    """Everything the user can choose. This is what settings.json holds."""

    intVersion: int = SETTINGS_VERSION
    dicFeatures: dict[str, bool] = field(default_factory=lambda: {"app_updates": True})
    objServer: ServerSettings = field(default_factory=ServerSettings)
    objRestart: RestartSettings = field(default_factory=RestartSettings)
    objTimetable: TimetableSettings = field(default_factory=TimetableSettings)
    objCrash: CrashSettings = field(default_factory=CrashSettings)
    objBackup: BackupSettings = field(default_factory=BackupSettings)
    objSaveWatch: SaveWatchSettings = field(default_factory=SaveWatchSettings)
    objMemory: MemorySettings = field(default_factory=MemorySettings)
    objSleep: SleepSettings = field(default_factory=SleepSettings)
    objSize: SizeSettings = field(default_factory=SizeSettings)
    objMessages: MessageSettings = field(default_factory=MessageSettings)
    objGuests: GuestSettings = field(default_factory=GuestSettings)
    objRewards: RewardSettings = field(default_factory=RewardSettings)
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
    objAssistant: AssistantSettings = field(default_factory=AssistantSettings)
    dicThemes: dict[str, str] = field(default_factory=dict)
    dicTimedBans: dict[str, float] = field(default_factory=dict)
    objRemote: RemoteSettings = field(default_factory=RemoteSettings)
    objSite: SiteSettings = field(default_factory=SiteSettings)
    objBrand: BrandSettings = field(default_factory=BrandSettings)
    objHomeName: HomeNameSettings = field(default_factory=HomeNameSettings)
    objWebsites: WebsitesSettings = field(default_factory=WebsitesSettings)
    objGames: GameServersSettings = field(default_factory=GameServersSettings)
    objUse: UseSettings = field(default_factory=UseSettings)
    objInterface: InterfaceSettings = field(default_factory=InterfaceSettings)
