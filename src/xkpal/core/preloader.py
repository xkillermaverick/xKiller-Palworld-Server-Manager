"""The preloader of Windows, which the small program people open shows before the app is there (packaging/preloader.h)."""

from __future__ import annotations

import contextlib
import sys

from .paths import FOLDER_NAME


def showing() -> bool:
    """Says if it is on the screen now. Then the app needs no start screen of its own."""
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.FindWindowW("xKillerPreloader", None))


def remember(blnWanted: bool, strTheme: str) -> None:
    """Writes down what the user chose, where the preloader can read it before the app is there."""
    if sys.platform != "win32":
        return
    import winreg

    with (
        contextlib.suppress(OSError),
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\xKiller Clan\{FOLDER_NAME}") as objKey,
    ):
        winreg.SetValueEx(objKey, "preloader", 0, winreg.REG_DWORD, int(blnWanted))
        if strTheme in ("dark", "light"):
            winreg.SetValueEx(objKey, "dark", 0, winreg.REG_DWORD, int(strTheme == "dark"))
        else:
            # Without this it does as Windows does.
            winreg.DeleteValue(objKey, "dark")
