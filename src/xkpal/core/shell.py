"""Tells the desktop who this app is, so that the taskbar shows its own logo and name.

Without this, Windows shows Python's icon for a pinned app, and many Linux desktops show an empty picture.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import APP_ID, APP_NAME
from .autostart import command, desktop_entry
from .layout import LINUX, WINDOWS
from .paths import AppPaths

# The name Linux desktops use to match a window with its entry in the app menu.
DESKTOP_NAME = "com.xkillerclan.palworld"
ICON = "app.ico" if WINDOWS else "app.png"


def icon_file(objPaths: AppPaths) -> Path:
    """The copy of the logo that shortcuts and the taskbar point to."""
    return objPaths.pthRoot / ICON


def start_command(strProfile: str) -> list[str]:
    """The command that opens the app with its window."""
    return [strPart for strPart in command(strProfile) if strPart != "--minimized"]


def _title(strProfile: str) -> str:
    """The name in the app menu, different for each server."""
    return f"{APP_NAME} ({strProfile})" if strProfile else APP_NAME


def menu_entry(strProfile: str) -> Path:
    """Where the entry in the app menu is kept, always for this user only."""
    if WINDOWS:
        pthMenu = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return pthMenu / f"{_title(strProfile)}.lnk"
    strFolder = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    strTail = "".join(strLetter if strLetter.isalnum() else "-" for strLetter in strProfile)
    return Path(strFolder) / "applications" / f"{DESKTOP_NAME}{f'.{strTail}' if strTail else ''}.desktop"


def in_menu(strProfile: str) -> bool:
    """Says if the app can be found in the app menu."""
    pthEntry = menu_entry(strProfile)
    if WINDOWS:
        return pthEntry.is_file()
    with contextlib.suppress(OSError):
        return "NoDisplay=true" not in pthEntry.read_text(encoding="utf-8")
    return False


def set_in_menu(blnWanted: bool, objPaths: AppPaths) -> None:
    """Shows the app in the app menu, or takes it out."""
    pthEntry = menu_entry(objPaths.strProfile)
    if WINDOWS:
        if blnWanted:
            pthEntry.parent.mkdir(parents=True, exist_ok=True)
            write_shortcut(pthEntry, start_command(objPaths.strProfile), icon_file(objPaths), _title(objPaths.strProfile))
        else:
            pthEntry.unlink(missing_ok=True)
    elif LINUX:
        _write_entry(blnWanted, objPaths)


def introduce(objPaths: AppPaths) -> None:
    """Makes sure Linux can find the logo of the window, even when the app is not shown in the menu."""
    if LINUX:
        with contextlib.suppress(OSError):
            _write_entry(in_menu(objPaths.strProfile), objPaths)


def _write_entry(blnShown: bool, objPaths: AppPaths) -> None:
    """Writes the entry for Linux desktops, but only when it would change."""
    strName = _title(objPaths.strProfile)
    lstRun = start_command(objPaths.strProfile)
    strText = desktop_entry(strName, lstRun)
    strText += f"TryExec={lstRun[0]}\nIcon={icon_file(objPaths)}\nCategories=Utility;Network;\nTerminal=false\n"
    strText += f"StartupWMClass={DESKTOP_NAME}\n" + ("" if blnShown else "NoDisplay=true\n")
    pthEntry = menu_entry(objPaths.strProfile)
    with contextlib.suppress(OSError):
        if pthEntry.read_text(encoding="utf-8") == strText:
            return
    pthEntry.parent.mkdir(parents=True, exist_ok=True)
    pthEntry.write_text(strText, encoding="utf-8")


# Windows only, from here on. These parts of Windows can only be reached through COM: a table of
# numbered functions behind a pointer. The numbers come from Microsoft's header files.


class _Guid(ctypes.Structure):
    """A name of 16 bytes that Windows gives to every kind of object."""

    _fields_ = (("bytAll", ctypes.c_ubyte * 16),)


class _Key(ctypes.Structure):
    """The name of one property."""

    _fields_ = (("objGroup", _Guid), ("intNumber", ctypes.c_uint32))


class _Value(ctypes.Structure):
    """A property's value. Only text is used here, which is kind 31."""

    _fields_ = (
        ("intKind", ctypes.c_uint16),
        ("lstUnused", ctypes.c_uint16 * 3),
        ("strText", ctypes.c_wchar_p),
        ("intMore", ctypes.c_void_p),
    )


TEXT = 31
APP_GROUP = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, OWN_ID = 2, 3, 4, 5
PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
SHELL_LINK_CLASS = "00021401-0000-0000-C000-000000000046"
SHELL_LINK = "000214F9-0000-0000-C000-000000000046"
PERSIST_FILE = "0000010B-0000-0000-C000-000000000046"


def _guid(strText: str) -> _Guid:
    """Turns the written form of such a name into its 16 bytes."""
    import uuid

    return _Guid((ctypes.c_ubyte * 16)(*uuid.UUID(strText).bytes_le))


def _call(ptrObject: ctypes.c_void_p, intNumber: int, *tupGiven: Any) -> None:
    """Calls one numbered function of a COM object, and raises an error when it fails."""
    ptrTable = ctypes.cast(ptrObject, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    typFunction = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *(type(varItem) for varItem in tupGiven))
    intResult = typFunction(ptrTable[intNumber])(ptrObject, *tupGiven)
    if intResult < 0:
        raise OSError(f"Windows refused this with error {intResult & 0xFFFFFFFF:#x}.")


def _set_texts(ptrStore: ctypes.c_void_p, dicTexts: dict[int, str]) -> None:
    """Writes properties about the app into a window or a shortcut."""
    for intNumber, strText in dicTexts.items():
        objKey, objValue = _Key(_guid(APP_GROUP), intNumber), _Value(TEXT, (0, 0, 0), strText, None)
        _call(ptrStore, 6, ctypes.pointer(objKey), ctypes.pointer(objValue))
    _call(ptrStore, 7)


def name_window(intWindow: int, objPaths: AppPaths) -> None:
    """Tells the taskbar what to open, and with which picture, when this window is pinned to it."""
    if not WINDOWS:
        return
    ptrStore = ctypes.c_void_p()
    objWanted = _guid(PROPERTY_STORE)
    fncFind = ctypes.windll.shell32.SHGetPropertyStoreForWindow
    fncFind.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    if fncFind(intWindow, ctypes.byref(objWanted), ctypes.byref(ptrStore)) < 0:
        raise OSError("Windows has no place for this window's name.")
    try:
        _set_texts(
            ptrStore,
            {
                RELAUNCH_COMMAND: subprocess.list2cmdline(start_command(objPaths.strProfile)),
                RELAUNCH_NAME: _title(objPaths.strProfile),
                RELAUNCH_ICON: f"{icon_file(objPaths)},0",
                OWN_ID: APP_ID,
            },
        )
    finally:
        _release(ptrStore)


def _release(ptrObject: ctypes.c_void_p) -> None:
    """Lets go of a COM object."""
    if ptrObject:
        ptrTable = ctypes.cast(ptrObject, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(ptrTable[2])(ptrObject)


def _other_side(ptrObject: ctypes.c_void_p, strWanted: str) -> ctypes.c_void_p:
    """Asks a COM object for another set of its functions."""
    ptrFound, objWanted = ctypes.c_void_p(), _guid(strWanted)
    _call(ptrObject, 0, ctypes.pointer(objWanted), ctypes.pointer(ptrFound))
    return ptrFound


def write_shortcut(pthShortcut: Path, lstCommand: Sequence[str], pthIcon: Path, strTitle: str) -> None:
    """Makes a Windows shortcut that opens the app under its own name."""
    objOle = ctypes.windll.ole32
    objOle.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    intReady = objOle.CoInitializeEx(None, 2)
    ptrLink, ptrStore, ptrFile = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        objClass, objWanted = _guid(SHELL_LINK_CLASS), _guid(SHELL_LINK)
        if objOle.CoCreateInstance(ctypes.byref(objClass), None, 1, ctypes.byref(objWanted), ctypes.byref(ptrLink)) < 0:
            raise OSError("Windows could not make a shortcut.")
        _call(ptrLink, 7, ctypes.c_wchar_p(strTitle))
        _call(ptrLink, 9, ctypes.c_wchar_p(str(Path.home())))
        _call(ptrLink, 11, ctypes.c_wchar_p(subprocess.list2cmdline(lstCommand[1:])))
        _call(ptrLink, 17, ctypes.c_wchar_p(str(pthIcon)), ctypes.c_int(0))
        _call(ptrLink, 20, ctypes.c_wchar_p(lstCommand[0]))
        ptrStore = _other_side(ptrLink, PROPERTY_STORE)
        _set_texts(ptrStore, {OWN_ID: APP_ID})
        ptrFile = _other_side(ptrLink, PERSIST_FILE)
        _call(ptrFile, 6, ctypes.c_wchar_p(str(pthShortcut)), ctypes.c_int(1))
    finally:
        for ptrObject in (ptrFile, ptrStore, ptrLink):
            _release(ptrObject)
        if intReady >= 0:
            objOle.CoUninitialize()
