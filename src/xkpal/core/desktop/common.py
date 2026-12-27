"""What the desktops of all three systems have in common: the app's name, its logo and how it is opened."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ... import APP_NAME
from ..autostart import command
from ..layout import WINDOWS
from ..paths import AppPaths

# The name Linux and macOS know this app by.
DESKTOP_NAME = "com.xkillerclan.palworld"
ICON = "app.ico" if WINDOWS else "app.png"
# Gives the answer to a question later: yes, no, or None while there is none.
Later = Callable[[], bool | None]


def icon_file(objPaths: AppPaths) -> Path:
    """The copy of the logo that shortcuts and the taskbar point to."""
    return objPaths.pthRoot / ICON


def start_command(strProfile: str) -> list[str]:
    """The command that opens the app with its window."""
    return [strPart for strPart in command(strProfile) if strPart != "--minimized"]


def title(strProfile: str) -> str:
    """The name people see, different for each server."""
    return f"{APP_NAME} ({strProfile})" if strProfile else APP_NAME


def tail(strProfile: str) -> str:
    """The server's name as the end of a file name."""
    strTail = "".join(strLetter if strLetter.isalnum() else "-" for strLetter in strProfile)
    return f".{strTail}" if strTail else ""
