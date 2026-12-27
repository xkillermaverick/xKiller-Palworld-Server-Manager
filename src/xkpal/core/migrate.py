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


def old_settings_files(pthProgramFolder: Path) -> list[Path]:
    """The places where version 1 kept its settings."""
    pthDocuments = Path.home() / "Documents" / "Palworld Server Manager" / "settings.json"
    return [
        pthProgramFolder / "assets" / "Settings.json",
        # A new version unpacked over version 1 finds the old file at the top of the project.
        pthProgramFolder.parent.parent / "assets" / "Settings.json",
        Path.cwd() / "assets" / "Settings.json",
        pthDocuments,
    ]


def find_old_settings(pthProgramFolder: Path) -> tuple[Path, dict[str, Any]] | None:
    """Finds the settings of version 1, if there are any."""
    for pthLocation in old_settings_files(pthProgramFolder):
        varRaw = read_json(pthLocation)
        if isinstance(varRaw, dict) and ("Server_Directory" in varRaw or "server_directory_selection" in varRaw):
            return pthLocation, varRaw
    return None


def _number(dicRaw: Mapping[str, Any], strName: str) -> float | None:
    """Reads a number that version 1 stored as text."""
    try:
        dblValue = float(str(dicRaw.get(strName, "")).strip())
    except ValueError:
        return None
    return dblValue if dblValue > 0 else None


def _switch(dicRaw: Mapping[str, Any], strName: str) -> bool:
    """Reads a switch that version 1 stored as text."""
    try:
        return to_bool(dicRaw.get(strName, False))
    except ValueError:
        return False


def _folder(dicRaw: Mapping[str, Any], strName: str) -> str:
    """Reads a folder. Version 1 stored a sentence when there was none."""
    strText = str(dicRaw.get(strName, "") or "").strip()
    return "" if strText.lower().startswith("no directory") else strText


def _time(dicRaw: Mapping[str, Any]) -> str | None:
    """Reads the restart time, which version 1 kept as a 12-hour clock."""
    mchFound = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(dicRaw.get("Scheduled_Restart_Time", "")))
    if not mchFound:
        return None
    intHour, intMinute = int(mchFound[1]), int(mchFound[2])
    if intHour > 12 or intMinute > 59:
        return f"{intHour:02}:{intMinute:02}" if intHour < 24 and intMinute < 60 else None
    blnAfternoon = str(dicRaw.get("Time_Format", "AM")).strip().upper() == "PM"
    return f"{intHour % 12 + (12 if blnAfternoon else 0):02}:{intMinute:02}"


def apply_old_settings(dicRaw: Mapping[str, Any], objSettings: AppSettings, objSecrets: SecretStore) -> list[str]:
    """Copy what still applies. Returns a plain list of what was brought over."""
    dicRaw = {_ORIGINAL_NAMES.get(strKey, strKey): varValue for strKey, varValue in dicRaw.items()}
    lstMoved: list[str] = []

    if strFolder := _folder(dicRaw, "Server_Directory"):
        objSettings.objServer.strFolder = strFolder
        lstMoved.append("Server folder")
    if strFolder := _folder(dicRaw, "Steamcmd_Directory"):
        objSettings.objServer.strSteamcmdFolder = strFolder
        lstMoved.append("SteamCMD folder")
    if strFolder := _folder(dicRaw, "Backup_Directory"):
        objSettings.objBackup.strFolder = strFolder
        lstMoved.append("Backup folder")

    lstArguments = str(dicRaw.get("Palworld_Start_Arguments", "") or "").split()
    if lstArguments:
        lstKept = []
        for strArgument in lstArguments:
            strLowered = strArgument.lower()
            if strLowered in _PERFORMANCE_FLAGS:
                # Pocketpair now says leaving these off may run better, so they stay off.
                continue
            if strLowered == "-publiclobby":
                objSettings.objServer.objLaunch.blnCommunity = True
            elif mchFound := re.fullmatch(r"-port=(\d{1,5})", strLowered):
                objSettings.objServer.objLaunch.intPort = int(mchFound[1])
            else:
                lstKept.append(strArgument)
        objSettings.objServer.objLaunch.strExtra = " ".join(lstKept)
        lstMoved.append("Start options")

    if dblHours := _number(dicRaw, "Restart_Interval"):
        objSettings.objRestart.dblEveryHours = min(max(dblHours, 1.0), 168.0)
    if strAt := _time(dicRaw):
        objSettings.objRestart.lstTimes = [strAt]
    if _switch(dicRaw, "Restart_Interval_Switch"):
        objSettings.objRestart.strMode = "interval"
        objSettings.dicFeatures["scheduled_restart"] = True
        lstMoved.append("Restart interval")
    elif _switch(dicRaw, "Restart_Schedule_Switch"):
        objSettings.objRestart.strMode = "daily"
        objSettings.dicFeatures["scheduled_restart"] = True
        lstMoved.append("Daily restart time")

    if dblHours := _number(dicRaw, "Backup_Interval"):
        objSettings.objBackup.intEveryMinutes = int(min(max(dblHours * 60, 5), 10080))
    if _switch(dicRaw, "Delete_Old_Backups_Switch") and (dblDays := _number(dicRaw, "Backups_Age_Limit")):
        objSettings.objBackup.intKeepDays = int(min(dblDays, 3650))
    if _switch(dicRaw, "Backup_Interval_Switch") or _switch(dicRaw, "Backup_Server_Switch"):
        objSettings.dicFeatures["backups"] = True
        lstMoved.append("Backup schedule")
    if _switch(dicRaw, "Monitor_Interval_Switch"):
        objSettings.dicFeatures["crash_restart"] = True
        lstMoved.append("Crash restart")
    if _switch(dicRaw, "Update_Server_Startup_Switch"):
        objSettings.dicFeatures["server_updates"] = True
        lstMoved.append("Palworld updates")

    if strWebhook := str(dicRaw.get("Discord_Webhook_URL", "") or "").strip():
        objSecrets.set("discord_webhook", strWebhook)
        objSettings.objNotifications.objDiscord.blnEnabled = _switch(dicRaw, "Send_Discord_Message_Switch")
        lstMoved.append("Discord webhook")
    if strAddress := str(dicRaw.get("Email_Address", "") or "").strip():
        objEmail = objSettings.objNotifications.objEmail
        objEmail.strUsername = objEmail.strSender = strAddress
        objEmail.lstRecipients = [strAddress]
        objEmail.strHost = str(dicRaw.get("Smtp_Server") or objEmail.strHost).strip()
        objEmail.intPort = int(_number(dicRaw, "Smtp_Port") or objEmail.intPort)
        objEmail.strSecurity = "tls" if objEmail.intPort == 465 else "starttls"
        objEmail.blnEnabled = _switch(dicRaw, "Send_Email_Switch")
        lstMoved.append("Email alerts")
    if strPassword := str(dicRaw.get("Email_Password", "") or ""):
        objSecrets.set("email_password", strPassword)
    if objSettings.objNotifications.objDiscord.blnEnabled or objSettings.objNotifications.objEmail.blnEnabled:
        objSettings.dicFeatures["notifications"] = True

    strTheme = str(dicRaw.get("Application_Theme", "")).strip().lower()
    if strTheme in ("dark", "light", "system"):
        objSettings.objInterface.strTheme = strTheme
    if _switch(dicRaw, "Autorun_Application_Switch"):
        objSettings.objInterface.blnStartWithWindows = True
        lstMoved.append("Start with Windows")
    return lstMoved
