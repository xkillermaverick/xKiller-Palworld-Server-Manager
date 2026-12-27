"""The app menu, the desktop and the favorites of Linux desktops.

Without an entry in the menu, many of them show an empty picture for the window.
"""

from __future__ import annotations

import ast
import contextlib
import os
import shutil
import subprocess
from pathlib import Path

from ..autostart import desktop_entry
from ..paths import AppPaths
from .common import DESKTOP_NAME, Later, icon_file, start_command, tail, title

IN_MENU, ON_BAR = "In the app menu", "In the dock"
PINNED = "It is pinned to the dock."
HOW = "Adds it to your favorites."
BY_HAND = "Right-click the app's icon in the dock while it is open. Most desktops can keep it there."
_FAVORITES = ("org.gnome.shell", "favorite-apps")
# What the package for Debian and Ubuntu puts there for everybody. An entry of the user's own goes before it.
_FOR_ALL = Path("/usr/share/applications") / f"{DESKTOP_NAME}.desktop"


def menu_entry(strProfile: str) -> Path:
    """The entry in the app menu, for this user only."""
    strFolder = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(strFolder) / "applications" / f"{DESKTOP_NAME}{tail(strProfile)}.desktop"


def in_menu(strProfile: str) -> bool:
    """Says if the app is shown in the app menu."""
    with contextlib.suppress(OSError):
        return "NoDisplay=true" not in menu_entry(strProfile).read_text(encoding="utf-8")
    return not strProfile and _FOR_ALL.is_file()


def set_in_menu(blnWanted: bool, objPaths: AppPaths) -> None:
    """Shows the app in the app menu, or hides it there. The entry itself stays, because it holds the logo."""
    strText, pthEntry = _text(blnWanted, objPaths), menu_entry(objPaths.strProfile)
    with contextlib.suppress(OSError):
        if pthEntry.read_text(encoding="utf-8") == strText:
            return
    pthEntry.parent.mkdir(parents=True, exist_ok=True)
    pthEntry.write_text(strText, encoding="utf-8")


def put(pthEntry: Path, objPaths: AppPaths) -> None:
    """Puts something on the desktop that opens the app."""
    pthEntry.write_text(_text(True, objPaths), encoding="utf-8")
    pthEntry.chmod(0o755)  # Desktops only start one that is marked as a program.


def take(pthEntry: Path) -> None:
    """Takes it off the desktop."""
    pthEntry.unlink(missing_ok=True)


def introduce(objPaths: AppPaths) -> None:
    """Makes sure the logo of the window is found, even when the app is not shown in the menu."""
    with contextlib.suppress(OSError):
        set_in_menu(in_menu(objPaths.strProfile), objPaths)


def _text(blnShown: bool, objPaths: AppPaths) -> str:
    """What stands in the entry."""
    lstRun = start_command(objPaths.strProfile)
    strText = desktop_entry(title(objPaths.strProfile), lstRun)
    strText += f"TryExec={lstRun[0]}\nIcon={icon_file(objPaths)}\nCategories=Utility;\nTerminal=false\n"
    return strText + f"StartupWMClass={DESKTOP_NAME}\n" + ("" if blnShown else "NoDisplay=true\n")


def name_window(intWindow: int, objPaths: AppPaths) -> None:
    """Nothing to do here: the desktop finds the entry by the name of the window."""


# The favorites


def _favorites() -> list[str]:
    """The favorites of GNOME. Raises OSError on other desktops."""
    strProgram = shutil.which("gsettings")
    if strProgram is None:
        raise OSError("This desktop has no list of favorites.")
    objDone = subprocess.run([strProgram, "get", *_FAVORITES], capture_output=True, text=True, timeout=10, check=False)
    try:
        varList = ast.literal_eval(objDone.stdout.strip().removeprefix("@as "))
    except (SyntaxError, ValueError):
        varList = None
    if objDone.returncode or not isinstance(varList, list):
        raise OSError("This desktop has no list of favorites.")
    return [str(varItem) for varItem in varList]


def can_pin() -> bool:
    """Says if this desktop has favorites a program may change."""
    try:
        _favorites()
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def pin(objPaths: AppPaths) -> Later:
    """Adds the app to the favorites."""
    set_in_menu(True, objPaths)
    strEntry, lstNow = menu_entry(objPaths.strProfile).name, _favorites()
    if strEntry not in lstNow:
        lstCommand = [shutil.which("gsettings") or "gsettings", "set", *_FAVORITES, str([*lstNow, strEntry])]
        subprocess.run(lstCommand, timeout=10, check=True)
    return lambda: True
