"""Where people open the app from: the menu, the desktop and the taskbar, on every system in the same way.

Each system has its own file with the same functions in it. The rest of the app only uses the names below.
"""

from __future__ import annotations

from pathlib import Path

from ..files import remove_tree
from ..layout import MAC, WINDOWS
from ..paths import BEFORE, PROGRAM, AppPaths
from .common import DESKTOP_NAME, Later, icon_file, start_command

if WINDOWS:
    from .windows import (
        BY_HAND,
        HOW,
        IN_MENU,
        ON_BAR,
        PINNED,
        can_pin,
        in_menu,
        introduce,
        menu_entry,
        name_window,
        pin,
        put,
        set_in_menu,
        take,
    )
elif MAC:
    from .mac import (
        BY_HAND,
        HOW,
        IN_MENU,
        ON_BAR,
        PINNED,
        can_pin,
        in_menu,
        introduce,
        menu_entry,
        name_window,
        pin,
        put,
        set_in_menu,
        take,
    )
else:
    from .linux import (
        BY_HAND,
        HOW,
        IN_MENU,
        ON_BAR,
        PINNED,
        can_pin,
        in_menu,
        introduce,
        menu_entry,
        name_window,
        pin,
        put,
        set_in_menu,
        take,
    )


def on_desktop(pthDesktop: Path, strProfile: str) -> Path:
    """What opens the app from the desktop."""
    return pthDesktop / menu_entry(strProfile).name


def set_on_desktop(blnWanted: bool, pthDesktop: Path, objPaths: AppPaths) -> None:
    """Puts something to open the app with on the desktop, or takes it away."""
    pthEntry = on_desktop(pthDesktop, objPaths.strProfile)
    if blnWanted:
        put(pthEntry, objPaths)
    else:
        take(pthEntry)


def rename(pthDesktop: Path, objPaths: AppPaths) -> None:
    """Shortcuts that still have the name the app had before get the newer one.

    Only those of an extra server. For the first one the installer makes them, and its newest version replaces them.
    """
    pthNew = menu_entry(objPaths.strProfile)
    pthOld = pthNew.with_name(pthNew.name.replace(PROGRAM, BEFORE, 1))
    if not objPaths.strProfile or pthOld == pthNew:
        return
    if (pthShortcut := pthDesktop / pthOld.name).exists():
        set_on_desktop(True, pthDesktop, objPaths)
        take(pthShortcut)
    if pthOld.exists():
        set_in_menu(True, objPaths)
        remove_tree(pthOld) if pthOld.is_dir() else pthOld.unlink()


__all__ = [
    "BY_HAND",
    "DESKTOP_NAME",
    "HOW",
    "IN_MENU",
    "ON_BAR",
    "PINNED",
    "Later",
    "can_pin",
    "icon_file",
    "in_menu",
    "introduce",
    "menu_entry",
    "name_window",
    "on_desktop",
    "pin",
    "put",
    "rename",
    "set_in_menu",
    "set_on_desktop",
    "start_command",
    "take",
]
