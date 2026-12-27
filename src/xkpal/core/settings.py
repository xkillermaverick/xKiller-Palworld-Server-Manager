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

from .files import read_json, write_json

log = logging.getLogger(__name__)

SETTINGS_VERSION = 2
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(slots=True)
class LaunchSettings:
    port: int = 8211
    community: bool = False
    public_ip: str = ""
    public_port: int = 0
    performance_flags: bool = False
    worker_threads: int = 0
    json_log: bool = False
    show_console: bool = False
    priority: str = "normal"
    cores: int = 0
    extra: str = ""


@dataclass(slots=True)
class ServerSettings:
    folder: str = ""
    # Set when the server runs on another computer. Its password is kept with the other secrets.
    address: str = ""
    control_port: int = 8212
    steamcmd_folder: str = ""
    start_with_app: bool = False
    stop_timeout: int = 90
    launch: LaunchSettings = field(default_factory=LaunchSettings)


@dataclass(slots=True)
class RestartSettings:
    mode: str = "daily"
    every_hours: float = 6.0
    times: list[str] = field(default_factory=lambda: ["04:00"])
    days: list[str] = field(default_factory=lambda: list(WEEKDAYS))
    warn_minutes: int = 10
    wait_until_empty: bool = False


@dataclass(slots=True)
class CrashSettings:
    max_restarts: int = 5
    window_minutes: int = 30
    restart_after_clean_exit: bool = False
    frozen_minutes: int = 5


@dataclass(slots=True)
class BackupSettings:
    folder: str = ""
    copy_to: str = ""
    every_minutes: int = 60
    keep: str = "spread"
    keep_count: int = 48
    keep_days: int = 14
    before_restart: bool = True
    only_when_running: bool = True


@dataclass(slots=True)
class SaveWatchSettings:
    minutes: int = 15
    restart: bool = False


@dataclass(slots=True)
class MemorySettings:
    limit_gb: float = 12.0
    minutes: int = 5
    warn_minutes: int = 5


@dataclass(slots=True)
class SleepSettings:
    minutes: int = 30
    wake_on_join: bool = True


@dataclass(slots=True)
class MessageSettings:
    welcome: str = "Welcome, {name}."
    every_minutes: int = 30
    lines: list[str] = field(default_factory=list)
    command_minutes: int = 60
    commands: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GuestSettings:
    allowed: dict[str, str] = field(default_factory=dict)
    message: str = "This server is for invited players only."


@dataclass(slots=True)
class ServerUpdateSettings:
    check_hours: float = 2.0
    install: bool = True
    warn_minutes: int = 10


@dataclass(slots=True)
class DiscordWebhookSettings:
    enabled: bool = False
    name: str = "Palworld server"


@dataclass(slots=True)
class EmailSettings:
    enabled: bool = False
    host: str = "smtp.gmail.com"
    port: int = 587
    security: str = "starttls"
    username: str = ""
    sender: str = ""
    recipients: list[str] = field(default_factory=list)


@dataclass(slots=True)
class NtfySettings:
    enabled: bool = False
    server: str = "https://ntfy.sh"


@dataclass(slots=True)
class WebhookSettings:
    enabled: bool = False


@dataclass(slots=True)
class NotificationSettings:
    kinds: list[str] = field(
        default_factory=lambda: [
            "server.crashed",
            "server.gave_up",
            "backup.failed",
            "save.stalled",
            "server.memory_high",
            "task.failed",
        ]
    )
    discord: DiscordWebhookSettings = field(default_factory=DiscordWebhookSettings)
    email: EmailSettings = field(default_factory=EmailSettings)
    ntfy: NtfySettings = field(default_factory=NtfySettings)
    webhook: WebhookSettings = field(default_factory=WebhookSettings)


@dataclass(slots=True)
class BotSettings:
    server_id: str = ""
    control_role_id: str = ""
    anyone_can_view: bool = True


@dataclass(slots=True)
class RemoteSettings:
    """The token itself is in Windows Credential Manager, never here."""

    machine: str = ""
    account: str = ""
    warn_minutes: int = 1
    ended: str = ""


@dataclass(slots=True)
class InterfaceSettings:
    theme: str = "dark"
    accent: str = "blue"
    # What the server is shown in: a landscape, or a picture of your own.
    landscape: str = "hills"
    picture: str = ""
    # Larger controls for fingers: "auto" follows what is in use, "on" and "off" stay that way.
    touch: str = "auto"
    scale: int = 100
    close_to_tray: bool = True
    start_minimized: bool = False
    start_with_windows: bool = False
    map_picture: str = ""


@dataclass(slots=True)
class AppSettings:
    version: int = SETTINGS_VERSION
    features: dict[str, bool] = field(default_factory=lambda: {"app_updates": True})
    server: ServerSettings = field(default_factory=ServerSettings)
    restart: RestartSettings = field(default_factory=RestartSettings)
    crash: CrashSettings = field(default_factory=CrashSettings)
    backup: BackupSettings = field(default_factory=BackupSettings)
    save_watch: SaveWatchSettings = field(default_factory=SaveWatchSettings)
    memory: MemorySettings = field(default_factory=MemorySettings)
    sleep: SleepSettings = field(default_factory=SleepSettings)
    messages: MessageSettings = field(default_factory=MessageSettings)
    guests: GuestSettings = field(default_factory=GuestSettings)
    server_update: ServerUpdateSettings = field(default_factory=ServerUpdateSettings)
    notifications: NotificationSettings = field(default_factory=NotificationSettings)
    bot: BotSettings = field(default_factory=BotSettings)
    themes: dict[str, str] = field(default_factory=dict)
    timed_bans: dict[str, float] = field(default_factory=dict)
    remote: RemoteSettings = field(default_factory=RemoteSettings)
    interface: InterfaceSettings = field(default_factory=InterfaceSettings)


LIMITS: dict[tuple[type, str], tuple[float, float]] = {
    (LaunchSettings, "port"): (1, 65535),
    (LaunchSettings, "public_port"): (0, 65535),
    (LaunchSettings, "worker_threads"): (0, 256),
    (LaunchSettings, "cores"): (0, 256),
    (ServerSettings, "stop_timeout"): (15, 900),
    (RestartSettings, "every_hours"): (1, 168),
    (RestartSettings, "warn_minutes"): (0, 60),
    (CrashSettings, "max_restarts"): (1, 50),
    (CrashSettings, "window_minutes"): (5, 1440),
    (CrashSettings, "frozen_minutes"): (0, 120),
    (BackupSettings, "every_minutes"): (5, 10080),
    (BackupSettings, "keep_count"): (1, 5000),
    (BackupSettings, "keep_days"): (0, 3650),
    (SaveWatchSettings, "minutes"): (3, 1440),
    (MemorySettings, "limit_gb"): (1, 1024),
    (MemorySettings, "minutes"): (1, 120),
    (MemorySettings, "warn_minutes"): (0, 60),
    (SleepSettings, "minutes"): (5, 1440),
    (MessageSettings, "every_minutes"): (1, 1440),
    (MessageSettings, "command_minutes"): (1, 10080),
    (ServerUpdateSettings, "check_hours"): (0.5, 168),
    (ServerUpdateSettings, "warn_minutes"): (0, 60),
    (EmailSettings, "port"): (1, 65535),
    (RemoteSettings, "warn_minutes"): (0, 60),
    (InterfaceSettings, "scale"): (70, 200),
}

CHOICES: dict[tuple[type, str], tuple[str, ...]] = {
    (LaunchSettings, "priority"): ("normal", "above", "high"),
    (RestartSettings, "mode"): ("daily", "interval"),
    (BackupSettings, "keep"): ("spread", "count"),
    (EmailSettings, "security"): ("starttls", "tls", "none"),
    (InterfaceSettings, "theme"): ("dark", "light", "system"),
}

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off", ""}


def to_bool(value: Any) -> bool:
    """Understand saved switches written as text, so 'off' really means off."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ValueError(f"{value!r} is not on or off")
    return bool(value)


def _coerce(kind: Any, value: Any) -> Any:
    origin = get_origin(kind)
    if origin in (Union, types.UnionType):
        for option in get_args(kind):
            if option is not type(None):
                return None if value is None else _coerce(option, value)
    if origin is list:
        if not isinstance(value, list):
            raise ValueError("expected a list")
        (inner,) = get_args(kind)
        return [_coerce(inner, item) for item in value]
    if origin is dict:
        if not isinstance(value, dict):
            raise ValueError("expected a group of values")
        _, inner = get_args(kind)
        return {str(key): _coerce(inner, item) for key, item in value.items()}
    if kind is bool:
        return to_bool(value)
    if kind in (int, float):
        if isinstance(value, bool):
            raise ValueError("expected a number")
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            raise ValueError("expected a real number")
        return int(number) if kind is int else number
    if kind is str:
        if not isinstance(value, (str, int, float)):
            raise ValueError("expected text")
        return str(value)
    return value


def from_dict[T](cls: type[T], raw: Any) -> T:
    """Build settings from saved data, keeping the default for anything unusable."""
    result = cls()
    if not isinstance(raw, dict):
        return result
    hints = get_type_hints(cls)
    for item in fields(typing.cast(Any, cls)):
        if item.name not in raw:
            continue
        kind = hints[item.name]
        if is_dataclass(kind):
            setattr(result, item.name, from_dict(typing.cast(type, kind), raw[item.name]))
            continue
        try:
            value = _coerce(kind, raw[item.name])
        except (TypeError, ValueError, OverflowError):
            log.warning("Ignored an unusable saved value for %s.%s", cls.__name__, item.name)
            continue
        limits = LIMITS.get((cls, item.name))
        if limits:
            value = kind(min(max(value, limits[0]), limits[1]))
        choices = CHOICES.get((cls, item.name))
        if choices and value not in choices:
            continue
        setattr(result, item.name, value)
    return result


def to_dict(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: to_dict(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, list):
        return [to_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: to_dict(item) for key, item in value.items()}
    return value


class SettingsStore:
    """Loads once, saves on request, and keeps the last good copy."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.first_run = False
        self.recovered = False
        self.value = self._load()

    @property
    def _spare(self) -> Path:
        return self.path.with_suffix(".previous.json")

    def _load(self) -> AppSettings:
        raw = read_json(self.path)
        if raw is None:
            if self.path.exists():
                self.recovered = True
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                try:
                    shutil.copy2(self.path, self.path.with_name(f"settings.damaged-{stamp}.json"))
                except OSError:
                    log.warning("Could not set the damaged settings file aside", exc_info=True)
            raw = read_json(self._spare)
            if raw is None:
                self.first_run = not self.recovered
                return AppSettings()
            self.recovered = True
        settings = from_dict(AppSettings, raw)
        settings.version = SETTINGS_VERSION
        return settings

    def save(self) -> None:
        if self.path.exists() and read_json(self.path) is not None:
            try:
                shutil.copy2(self.path, self._spare)
            except OSError:
                log.warning("Could not keep the previous settings", exc_info=True)
        write_json(self.path, to_dict(self.value))
