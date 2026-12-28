"""Settings of the app itself, and all of them together."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .notices import AccessSettings, BotSettings, ChatSettings, NotificationSettings, TelegramSettings
from .remote import RemoteSettings, SiteSettings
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
    WatchSettings,
)
from .updates import AddonUpdateSettings, ModStoreSettings, PieceUpdateSettings, ServerUpdateSettings, TransferSettings

SETTINGS_VERSION = 2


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
