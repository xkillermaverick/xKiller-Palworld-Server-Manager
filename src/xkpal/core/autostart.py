"""Opens this app when the user signs in. Always for this user only, so it never needs administrator rights."""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path

from .layout import MAC, WINDOWS
from .paths import BEFORE, PROGRAM
from .pieces import start_command

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = PROGRAM


def command(strProfile: str = "") -> list[str]:
    """The command the computer runs when you sign in."""
    return start_command("--minimized", *(["--profile", strProfile] if strProfile else []))


def _name(strProfile: str, strApp: str = NAME) -> str:
    """The name of the start entry, different for each server."""
    return f"{strApp} ({strProfile})" if strProfile else strApp


def _file(strProfile: str, strApp: str = NAME) -> Path:
    """Where Linux and macOS keep the start entry."""
    if MAC:
        strTail = "".join(strLetter if strLetter.isalnum() else "-" for strLetter in strProfile)
        return Path.home() / "Library" / "LaunchAgents" / f"com.xkillerclan.palworld{f'.{strTail}' if strTail else ''}.plist"
    return Path.home() / ".config" / "autostart" / f"{_name(strProfile, strApp)}.desktop"


def _quoted(strWord: str) -> str:
    """The quoting rules for the Exec line of a Linux desktop file."""
    for strLetter in '\\"`$':
        strWord = strWord.replace(strLetter, "\\" + strLetter)
    return f'"{strWord}"'.replace("%", "%%")


def desktop_entry(strName: str, lstCommand: list[str]) -> str:
    """The first lines of a file that tells a Linux desktop how to open the app."""
    strRun = " ".join(map(_quoted, lstCommand))
    return f"[Desktop Entry]\nType=Application\nName={strName}\nExec={strRun}\n"


def is_on(strProfile: str = "", strApp: str = NAME) -> bool:
    """Says if the app starts when you sign in."""
    if not WINDOWS:
        return _file(strProfile, strApp).is_file()
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as objKey:
            return bool(winreg.QueryValueEx(objKey, _name(strProfile, strApp))[0])
    except OSError:
        return False


def set_on(blnWanted: bool, strProfile: str = "", strApp: str = NAME) -> None:
    """Turns starting at sign-in on or off."""
    if not WINDOWS:
        _set_file(blnWanted, strProfile, strApp)
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as objKey:
        if blnWanted:
            winreg.SetValueEx(objKey, _name(strProfile), 0, winreg.REG_SZ, subprocess.list2cmdline(command(strProfile)))
        else:
            try:
                winreg.DeleteValue(objKey, _name(strProfile, strApp))
            except FileNotFoundError:
                return


def refresh(strProfile: str = "") -> None:
    """Writes the start entry again. After an update, the program it points to can be in another place.

    An entry that still has the name the app had before gets the newer one.
    """
    if blnBefore := is_on(strProfile, BEFORE):
        set_on(False, strProfile, BEFORE)
    if blnBefore or is_on(strProfile):
        set_on(True, strProfile)


def _set_file(blnWanted: bool, strProfile: str, strApp: str) -> None:
    """Writes or deletes the start entry on Linux and macOS."""
    pthPlace = _file(strProfile, strApp)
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
