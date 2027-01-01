"""What the start screen needs before the app is there: whether it is wanted, its colors, and somebody's own logo and text.

On Windows the small program people open shows it (packaging/preloader.h) and reads this in the registry. On other systems
the app shows its own (ui/opening.py) and reads a file, because its settings are not loaded yet.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

from .files import read_json, write_json
from .paths import PROGRAM

FILE = "opening.json"


def showing() -> bool:
    """Says if the one of Windows is on the screen now. Then the app needs no start screen of its own."""
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.FindWindowW("xKillerPreloader", None))


def own(pthRoot: Path) -> tuple[str, Path | None]:
    """The text and the logo of whoever has a commercial license. Nothing when it is the app's own."""
    varRaw = read_json(pthRoot / FILE)
    dicRaw = varRaw if isinstance(varRaw, dict) else {}
    strLogo = str(dicRaw.get("logo") or "")
    return str(dicRaw.get("text") or "")[:80], Path(strLogo) if strLogo else None


def remember(pthRoot: Path, blnWanted: bool, strTheme: str, strText: str = "", pthLogo: Path | None = None) -> None:
    """Writes down what the next start shows."""
    dicOwn = {"text": strText, "logo": str(pthLogo) if pthLogo is not None else ""}
    with contextlib.suppress(OSError):
        if strText or pthLogo is not None:
            write_json(pthRoot / FILE, dicOwn)
        else:
            (pthRoot / FILE).unlink(missing_ok=True)
    if sys.platform != "win32":
        return
    import winreg

    with (
        contextlib.suppress(OSError),
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\xKiller Clan\{PROGRAM}") as objKey,
    ):
        winreg.SetValueEx(objKey, "preloader", 0, winreg.REG_DWORD, int(blnWanted))
        # What is not there is as the app and Windows have it.
        if strTheme in ("dark", "light"):
            winreg.SetValueEx(objKey, "dark", 0, winreg.REG_DWORD, int(strTheme == "dark"))
        else:
            with contextlib.suppress(OSError):
                winreg.DeleteValue(objKey, "dark")
        for strName, strValue in dicOwn.items():
            if strValue:
                winreg.SetValueEx(objKey, f"own-{strName}", 0, winreg.REG_SZ, strValue)
            else:
                with contextlib.suppress(OSError):
                    winreg.DeleteValue(objKey, f"own-{strName}")
