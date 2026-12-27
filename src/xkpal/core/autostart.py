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


def command(profile: str = "") -> list[str]:
    more = ["--minimized", *(["--profile", profile] if profile else [])]
    if is_frozen():
        return [sys.executable, *more]
    return [sys.executable.replace("python.exe", "pythonw.exe"), "-m", "xkpal", *more]


def _name(profile: str) -> str:
    return f"{NAME} ({profile})" if profile else NAME


def _file(profile: str) -> Path:
    if MAC:
        tail = "".join(letter if letter.isalnum() else "-" for letter in profile)
        return Path.home() / "Library" / "LaunchAgents" / f"com.xkillerclan.palworld{f'.{tail}' if tail else ''}.plist"
    return Path.home() / ".config" / "autostart" / f"{_name(profile)}.desktop"


def _quoted(word: str) -> str:
    """The quoting rules for the Exec line of a Linux desktop file."""
    for letter in '\\"`$':
        word = word.replace(letter, "\\" + letter)
    return f'"{word}"'.replace("%", "%%")


def is_on(profile: str = "") -> bool:
    if not WINDOWS:
        return _file(profile).is_file()
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, _name(profile))[0])
    except OSError:
        return False


def set_on(wanted: bool, profile: str = "") -> None:
    if not WINDOWS:
        _set_file(wanted, profile)
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if wanted:
            winreg.SetValueEx(key, _name(profile), 0, winreg.REG_SZ, subprocess.list2cmdline(command(profile)))
        else:
            try:
                winreg.DeleteValue(key, _name(profile))
            except FileNotFoundError:
                return


def _set_file(wanted: bool, profile: str) -> None:
    place = _file(profile)
    if not wanted:
        place.unlink(missing_ok=True)
        return
    place.parent.mkdir(parents=True, exist_ok=True)
    if MAC:
        place.write_bytes(plistlib.dumps({"Label": place.stem, "ProgramArguments": command(profile), "RunAtLoad": True}))
        return
    run = " ".join(map(_quoted, command(profile)))
    place.write_text(f"[Desktop Entry]\nType=Application\nName={_name(profile)}\nExec={run}\n", encoding="utf-8")
