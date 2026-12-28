"""Takes the app off this computer, in the way it came: for somebody who does not accept the user agreement.

The server, its worlds, the settings and the backups always stay. The app has to be closed first, so the work is planned
while the window is open and done as the very last thing.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import autostart, desktop
from .layout import LINUX
from .packages import store
from .paths import AppPaths, appimage, finished_folder, is_portable, profiles, program_folder

logApp = logging.getLogger(__name__)

PACKAGE = "xkiller-palworld-manager"
_WINDOWS = "unins000.exe"
# Where the Linux packages put the app. Anywhere else it was unpacked by hand.
_PLACES = (Path("/opt"), Path("/usr/lib"))
_COMMANDS = {
    "rpm-ostree": ("rpm-ostree", "uninstall", PACKAGE),
    "transactional-update": ("transactional-update", "--non-interactive", "pkg", "remove", PACKAGE),
    "apt-get": ("apt-get", "remove", "-y", PACKAGE),
    "dnf": ("dnf", "remove", "-y", PACKAGE),
    "urpmi": ("urpme", "--auto", PACKAGE),
    "pacman": ("pacman", "-R", "--noconfirm", PACKAGE),
    "zypper": ("zypper", "--non-interactive", "remove", PACKAGE),
}


@dataclass(frozen=True, slots=True)
class Way:
    """How this copy goes: a program that does it, a file for the trash, or a folder that only its owner may delete."""

    tupCommand: tuple[str, ...] = ()
    pthTrash: Path | None = None
    pthFolder: Path | None = None
    # What to type, when this app cannot ask for the password itself.
    strType: str = ""

    @property
    def by_itself(self) -> bool:
        """Says if one click is enough."""
        return bool(self.tupCommand) or self.pthTrash is not None


def way() -> Way:
    """Finds out how this copy came here."""
    pthTop = finished_folder()
    if pthTop is None or is_portable():
        # The settings and backups can lie in this folder, so it is only shown.
        return Way(pthFolder=program_folder())
    if sys.platform == "win32":
        pthProgram = pthTop / _WINDOWS
        return Way((str(pthProgram),)) if pthProgram.is_file() else Way(pthFolder=pthTop)
    if (pthFile := appimage()) is not None:
        return Way(pthTrash=pthFile)
    if sys.platform == "darwin":
        pthApp = pthTop.parents[1]
        blnMay = pthApp.suffix == ".app" and os.access(pthApp.parent, os.W_OK)
        return Way(pthTrash=pthApp) if blnMay else Way(pthFolder=program_folder())
    tupCommand = _COMMANDS.get(store(), ())
    if pthTop.parent not in _PLACES or not tupCommand:
        return Way(pthFolder=pthTop)
    if os.geteuid() == 0:
        return Way(tupCommand)
    strHelper = shutil.which("pkexec")
    if strHelper and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return Way((strHelper, *tupCommand))
    return Way(strType=f"sudo {' '.join(tupCommand)}")


def tidy() -> None:
    """Takes away what would still try to open the app. On Windows its uninstaller does that."""
    if sys.platform == "win32":
        return
    from .service.terminal import forget

    with contextlib.suppress(OSError):
        forget(logApp.info)
    for strProfile in ("", *profiles()):
        with contextlib.suppress(OSError):
            autostart.set_on(False, strProfile)
            if LINUX:
                desktop.menu_entry(AppPaths.default(strProfile).strProfile).unlink(missing_ok=True)


def carry_out(objWay: Way) -> bool:
    """Starts the program that takes the app away. The app is closed by now, and nothing of it is needed any more."""
    if not objWay.tupCommand:
        return False
    try:
        if sys.platform == "win32":
            # Windows' own way of opening it, so that it may ask for an administrator.
            os.startfile(objWay.tupCommand[0])  # noqa: S606 - the uninstaller beside the app, nothing from outside
            return True
        # The question for the password goes away when the one who asked is gone, so this waits.
        return subprocess.run(objWay.tupCommand, stdin=subprocess.DEVNULL, timeout=900, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        logApp.exception("The app could not be uninstalled")
        return False
