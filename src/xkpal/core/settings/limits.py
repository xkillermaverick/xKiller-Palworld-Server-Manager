"""How large or small each number may be, and which words each choice knows."""

from __future__ import annotations

from ..language import NAMES
from .app import InterfaceSettings, UseSettings
from .notices import EmailSettings
from .remote import RemoteSettings, SiteSettings
from .server import (
    BackupSettings,
    CrashSettings,
    LaunchSettings,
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
    WaySettings,
)
from .updates import ServerUpdateSettings, TransferSettings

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
    (SiteSettings, "strDoor"): ("", "quick", "tunnel", "direct"),
    (SiteSettings, "strWebServer"): ("caddy", "nginx", "apache"),
    (SiteSettings, "strTwoStep"): ("offered", "needed"),
    **{
        (RuleSettings, strName): ("tell", "warn", "kick", "ban")
        for strName in ("strNamesThen", "strWordsThen", "strMessagesThen", "strValuesThen", "strAddressThen")
    },
    (UseSettings, "strUse"): ("personal", "business"),
    (InterfaceSettings, "strLanguage"): ("auto", *NAMES),
    (InterfaceSettings, "strTheme"): ("dark", "light", "system"),
}
