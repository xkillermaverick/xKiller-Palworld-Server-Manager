"""Brings settings over from version 1 of this app and from the original tool."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .files import read_json
from .secrets import SecretStore
from .settings import AppSettings, to_bool

_ORIGINAL_NAMES = {
    "restartEntry": "Restart_Interval",
    "restartScheduleEntry": "Scheduled_Restart_Time",
    "ampm_var": "Time_Format",
    "server_directory_selection": "Server_Directory",
    "steamcmd_directory_selection": "Steamcmd_Directory",
    "backup_directory_selection": "Backup_Directory",
    "server_start_args_entry": "Palworld_Start_Arguments",
    "email_address_entry": "Email_Address",
    "discordUrlEntry": "Discord_Webhook_URL",
    "smtp_server_entry": "Smtp_Server",
    "smtp_port_entry": "Smtp_Port",
}

_PERFORMANCE_FLAGS = {"-useperfthreads", "-noasyncloadingthread", "-usemultithreadfords"}


def old_settings_files(program_folder: Path) -> list[Path]:
    documents = Path.home() / "Documents" / "Palworld Server Manager" / "settings.json"
    return [
        program_folder / "assets" / "Settings.json",
        # A new version unpacked over version 1 finds the old file at the top of the project.
        program_folder.parent.parent / "assets" / "Settings.json",
        Path.cwd() / "assets" / "Settings.json",
        documents,
    ]


def find_old_settings(program_folder: Path) -> tuple[Path, dict[str, Any]] | None:
    for path in old_settings_files(program_folder):
        raw = read_json(path)
        if isinstance(raw, dict) and ("Server_Directory" in raw or "server_directory_selection" in raw):
            return path, raw
    return None


def _number(raw: Mapping[str, Any], name: str) -> float | None:
    try:
        value = float(str(raw.get(name, "")).strip())
    except ValueError:
        return None
    return value if value > 0 else None


def _switch(raw: Mapping[str, Any], name: str) -> bool:
    try:
        return to_bool(raw.get(name, False))
    except ValueError:
        return False


def _folder(raw: Mapping[str, Any], name: str) -> str:
    text = str(raw.get(name, "") or "").strip()
    return "" if text.lower().startswith("no directory") else text


def _time(raw: Mapping[str, Any]) -> str | None:
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(raw.get("Scheduled_Restart_Time", "")))
    if not match:
        return None
    hour, minute = int(match[1]), int(match[2])
    if hour > 12 or minute > 59:
        return f"{hour:02}:{minute:02}" if hour < 24 and minute < 60 else None
    afternoon = str(raw.get("Time_Format", "AM")).strip().upper() == "PM"
    return f"{hour % 12 + (12 if afternoon else 0):02}:{minute:02}"


def apply_old_settings(raw: Mapping[str, Any], settings: AppSettings, secrets: SecretStore) -> list[str]:
    """Copy what still applies. Returns a plain list of what was brought over."""
    raw = {_ORIGINAL_NAMES.get(key, key): value for key, value in raw.items()}
    moved: list[str] = []

    if folder := _folder(raw, "Server_Directory"):
        settings.server.folder = folder
        moved.append("Server folder")
    if folder := _folder(raw, "Steamcmd_Directory"):
        settings.server.steamcmd_folder = folder
        moved.append("SteamCMD folder")
    if folder := _folder(raw, "Backup_Directory"):
        settings.backup.folder = folder
        moved.append("Backup folder")

    arguments = str(raw.get("Palworld_Start_Arguments", "") or "").split()
    if arguments:
        kept = []
        for argument in arguments:
            lowered = argument.lower()
            if lowered in _PERFORMANCE_FLAGS:
                # Pocketpair now says leaving these off may run better, so they stay off.
                continue
            if lowered == "-publiclobby":
                settings.server.launch.community = True
            elif match := re.fullmatch(r"-port=(\d{1,5})", lowered):
                settings.server.launch.port = int(match[1])
            else:
                kept.append(argument)
        settings.server.launch.extra = " ".join(kept)
        moved.append("Start options")

    if hours := _number(raw, "Restart_Interval"):
        settings.restart.every_hours = min(max(hours, 1.0), 168.0)
    if at := _time(raw):
        settings.restart.times = [at]
    if _switch(raw, "Restart_Interval_Switch"):
        settings.restart.mode = "interval"
        settings.features["scheduled_restart"] = True
        moved.append("Restart interval")
    elif _switch(raw, "Restart_Schedule_Switch"):
        settings.restart.mode = "daily"
        settings.features["scheduled_restart"] = True
        moved.append("Daily restart time")

    if hours := _number(raw, "Backup_Interval"):
        settings.backup.every_minutes = int(min(max(hours * 60, 5), 10080))
    if _switch(raw, "Delete_Old_Backups_Switch") and (days := _number(raw, "Backups_Age_Limit")):
        settings.backup.keep_days = int(min(days, 3650))
    if _switch(raw, "Backup_Interval_Switch") or _switch(raw, "Backup_Server_Switch"):
        settings.features["backups"] = True
        moved.append("Backup schedule")
    if _switch(raw, "Monitor_Interval_Switch"):
        settings.features["crash_restart"] = True
        moved.append("Crash restart")
    if _switch(raw, "Update_Server_Startup_Switch"):
        settings.features["server_updates"] = True
        moved.append("Palworld updates")

    if webhook := str(raw.get("Discord_Webhook_URL", "") or "").strip():
        secrets.set("discord_webhook", webhook)
        settings.notifications.discord.enabled = _switch(raw, "Send_Discord_Message_Switch")
        moved.append("Discord webhook")
    if address := str(raw.get("Email_Address", "") or "").strip():
        email = settings.notifications.email
        email.username = email.sender = address
        email.recipients = [address]
        email.host = str(raw.get("Smtp_Server") or email.host).strip()
        email.port = int(_number(raw, "Smtp_Port") or email.port)
        email.security = "tls" if email.port == 465 else "starttls"
        email.enabled = _switch(raw, "Send_Email_Switch")
        moved.append("Email alerts")
    if password := str(raw.get("Email_Password", "") or ""):
        secrets.set("email_password", password)
    if settings.notifications.discord.enabled or settings.notifications.email.enabled:
        settings.features["notifications"] = True

    theme = str(raw.get("Application_Theme", "")).strip().lower()
    if theme in ("dark", "light", "system"):
        settings.interface.theme = theme
    if _switch(raw, "Autorun_Application_Switch"):
        settings.interface.start_with_windows = True
        moved.append("Start with Windows")
    return moved
