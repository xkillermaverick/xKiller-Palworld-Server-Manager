"""Opens this app when the user signs in. Always for this user only, so it never needs administrator rights."""

from __future__ import annotations

import plistlib
import subprocess
import sys
from pathlib import Path

from .layout import MAC, WINDOWS
from .paths import is_frozen

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "xKiller Palworld Server Manager"


def command(strProfile: str = "") -> list[str]:
    """The command the computer runs when you sign in."""
    lstMore = ["--minimized", *(["--profile", strProfile] if strProfile else [])]
    if is_frozen():
        return [sys.executable, *lstMore]
    return [sys.executable.replace("python.exe", "pythonw.exe"), "-m", "xkpal", *lstMore]


def _name(strProfile: str) -> str:
    """The name of the start entry, different for each server."""
    return f"{NAME} ({strProfile})" if strProfile else NAME


def _file(strProfile: str) -> Path:
    """Where Linux and macOS keep the start entry."""
    if MAC:
        strTail = "".join(strLetter if strLetter.isalnum() else "-" for strLetter in strProfile)
        return Path.home() / "Library" / "LaunchAgents" / f"com.xkillerclan.palworld{f'.{strTail}' if strTail else ''}.plist"
    return Path.home() / ".config" / "autostart" / f"{_name(strProfile)}.desktop"


def _quoted(strWord: str) -> str:
    """The quoting rules for the Exec line of a Linux desktop file."""
    for strLetter in '\\"`$':
        strWord = strWord.replace(strLetter, "\\" + strLetter)
    return f'"{strWord}"'.replace("%", "%%")


def desktop_entry(strName: str, lstCommand: list[str]) -> str:
    """The first lines of a file that tells a Linux desktop how to open the app."""
    strRun = " ".join(map(_quoted, lstCommand))
    return f"[Desktop Entry]\nType=Application\nName={strName}\nExec={strRun}\n"


def is_on(strProfile: str = "") -> bool:
    """Says if the app starts when you sign in."""
    if not WINDOWS:
        return _file(strProfile).is_file()
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as objKey:
            return bool(winreg.QueryValueEx(objKey, _name(strProfile))[0])
    except OSError:
        return False


def set_on(blnWanted: bool, strProfile: str = "") -> None:
    """Turns starting at sign-in on or off."""
    if not WINDOWS:
        _set_file(blnWanted, strProfile)
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as objKey:
        if blnWanted:
            winreg.SetValueEx(objKey, _name(strProfile), 0, winreg.REG_SZ, subprocess.list2cmdline(command(strProfile)))
        else:
            try:
                winreg.DeleteValue(objKey, _name(strProfile))
            except FileNotFoundError:
                return


def _set_file(blnWanted: bool, strProfile: str) -> None:
    """Writes or deletes the start entry on Linux and macOS."""
    pthPlace = _file(strProfile)
    if not blnWanted:
        pthPlace.unlink(missing_ok=True)
        return
    pthPlace.parent.mkdir(parents=True, exist_ok=True)
    if MAC:
        pthPlace.write_bytes(
            plistlib.dumps({"Label": pthPlace.stem, "ProgramArguments": command(strProfile), "RunAtLoad": True})
        )
        return
    pthPlace.write_text(desktop_entry(_name(strProfile), command(strProfile)), encoding="utf-8")
