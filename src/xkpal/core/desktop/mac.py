"""The Applications folder, the desktop and the Dock of macOS.

macOS only knows apps that are a folder with a certain shape. The finished program is one already. For a copy of the
source, and for each extra server, this makes a small one that opens the real app.
"""

from __future__ import annotations

import contextlib
import plistlib
import shlex
import struct
import subprocess
from pathlib import Path

from ... import __version__
from ..files import remove_tree
from ..paths import AppPaths, finished_folder
from .common import DESKTOP_NAME, Later, icon_file, start_command, tail, title

IN_MENU, ON_BAR = "In the Applications folder", "In the Dock"
PINNED = "It is pinned to the Dock."
HOW = "The Dock closes for a moment and comes back with the app in it."
BY_HAND = "Drag it from the Applications folder to the Dock."
_DOCK = ("com.apple.dock", "persistent-apps")
_DEFAULTS, _KILLALL = "/usr/bin/defaults", "/usr/bin/killall"


def _real(strProfile: str) -> Path | None:
    """The finished program itself, which needs no small app to open it."""
    pthTop = finished_folder()
    return pthTop.parents[1] if pthTop is not None and not strProfile else None


def menu_entry(strProfile: str) -> Path:
    """The app in the Applications folder of this user, or wherever the finished program is."""
    return _real(strProfile) or Path.home() / "Applications" / f"{title(strProfile)}.app"


def in_menu(strProfile: str) -> bool:
    """Says if the app is in the Applications folder."""
    pthReal = _real(strProfile)
    if pthReal is not None:
        return pthReal.parent in (Path("/Applications"), Path.home() / "Applications")
    return (menu_entry(strProfile) / "Contents" / "Info.plist").is_file()


def _files(objPaths: AppPaths) -> dict[str, bytes]:
    """What belongs in the app's folder."""
    dicAbout = {
        "CFBundleIdentifier": DESKTOP_NAME + tail(objPaths.strProfile),
        "CFBundleName": title(objPaths.strProfile),
        "CFBundleExecutable": "start",
        "CFBundleIconFile": "app.icns",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": __version__,
        "NSHighResolutionCapable": True,
        # macOS shows this when it asks if the app may talk to other computers at home.
        "NSLocalNetworkUsageDescription": "To look after a Palworld server on another computer in your network.",
    }
    dicFiles = {
        "Info.plist": plistlib.dumps(dicAbout),
        "MacOS/start": f"#!/bin/sh\nexec {shlex.join(start_command(objPaths.strProfile))}\n".encode(),
    }
    with contextlib.suppress(OSError):
        bytPicture = icon_file(objPaths).read_bytes()
        # An icon file for macOS is a list of pictures. ic08 is one of 256 dots.
        bytEntry = b"ic08" + struct.pack(">I", len(bytPicture) + 8) + bytPicture
        dicFiles["Resources/app.icns"] = b"icns" + struct.pack(">I", len(bytEntry) + 8) + bytEntry
    return dicFiles


def set_in_menu(blnWanted: bool, objPaths: AppPaths) -> None:
    """Puts the app in the Applications folder, or takes it out."""
    pthEntry = menu_entry(objPaths.strProfile)
    if _real(objPaths.strProfile) is not None:
        # It is the program people downloaded. Only they move it or throw it away.
        if blnWanted != in_menu(objPaths.strProfile):
            raise OSError(f"In the Finder, drag the app {'to' if blnWanted else 'out of'} the Applications folder.")
        return
    if not blnWanted:
        remove_tree(pthEntry)
        return
    for strName, bytData in _files(objPaths).items():
        pthFile = pthEntry / "Contents" / strName
        with contextlib.suppress(OSError):
            if pthFile.read_bytes() == bytData:
                continue
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        pthFile.write_bytes(bytData)
    (pthEntry / "Contents" / "MacOS" / "start").chmod(0o755)


def put(pthEntry: Path, objPaths: AppPaths) -> None:
    """Puts something on the desktop that opens the app."""
    if _real(objPaths.strProfile) is None:
        set_in_menu(True, objPaths)
    take(pthEntry)
    pthEntry.symlink_to(menu_entry(objPaths.strProfile), target_is_directory=True)


def take(pthEntry: Path) -> None:
    """Takes it off the desktop. A real app that somebody put there stays."""
    if pthEntry.is_symlink():
        pthEntry.unlink()


def introduce(objPaths: AppPaths) -> None:
    """Brings the app in the Applications folder up to date, when it is there."""
    if in_menu(objPaths.strProfile):
        with contextlib.suppress(OSError):
            set_in_menu(True, objPaths)


def name_window(intWindow: int, objPaths: AppPaths) -> None:
    """Nothing to do here: the Dock takes the name and the logo from the app's folder."""


def can_pin() -> bool:
    """The Dock can always be changed, unless somebody took its tool away."""
    return Path(_DEFAULTS).is_file()


def pin(objPaths: AppPaths) -> Later:
    """Adds the app to the Dock."""
    if _real(objPaths.strProfile) is None:
        set_in_menu(True, objPaths)
    strPlace = str(menu_entry(objPaths.strProfile))
    objNow = subprocess.run([_DEFAULTS, "read", *_DOCK], capture_output=True, text=True, timeout=10, check=False)
    # The Dock writes the place as an address, where a space is %20.
    if strPlace not in objNow.stdout and strPlace.replace(" ", "%20") not in objNow.stdout:
        dicTile = {"tile-data": {"file-data": {"_CFURLString": strPlace, "_CFURLStringType": 0}}}
        strTile = plistlib.dumps(dicTile).decode()
        strTile = strTile[strTile.index("<dict>") : strTile.rindex("</dict>") + 7]
        subprocess.run([_DEFAULTS, "write", *_DOCK, "-array-add", strTile], timeout=10, check=True)
        subprocess.run([_KILLALL, "Dock"], timeout=10, check=False)  # It reads its list only when it starts.
    return lambda: True
