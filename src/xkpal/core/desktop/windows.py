"""The Start menu, the desktop and the taskbar of Windows.

Without this, Windows shows Python's icon for a pinned app. The numbers come from Microsoft's header files.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from ... import APP_ID
from ..com import Guid, call, guid, other_side, release
from ..paths import AppPaths
from .common import Later, icon_file, start_command, title

IN_MENU, ON_BAR = "In the Start menu", "On the taskbar"
PINNED = "It is pinned to the taskbar."
HOW = "Windows asks if that is fine. Press Yes there."
BY_HAND = "Right-click the app's icon on the taskbar while it is open, and choose Pin to taskbar."

TEXT = 31
APP_GROUP = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, OWN_ID = 2, 3, 4, 5
PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
SHELL_LINK_CLASS = "00021401-0000-0000-C000-000000000046"
SHELL_LINK = "000214F9-0000-0000-C000-000000000046"
PERSIST_FILE = "0000010B-0000-0000-C000-000000000046"

MANAGER = "Windows.UI.Shell.TaskbarManager"
MANAGER_MAKER = "DB32AB74-DE52-4FE6-B7B6-95FF9F8395DF"
# Only there when Windows lets normal programs ask, and not just those from its store.
FOR_PROGRAMS = "CDFEFD63-E879-4134-B9A7-8283F05F9480"
ASYNC_STATE = "00000036-0000-0000-C000-000000000046"
# A setting of Windows that is only there while programs need a permission from Microsoft to ask.
NEEDS_PERMISSION = (
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\AppModel\LimitedAccessFeatures\com.microsoft.windows.taskbar.pin",
    "4096B239A7295B635C090E647E867B5707DA6AB6CB78340B01FE4E0C8F4953D4",
)


# The Start menu and the desktop


def menu_entry(strProfile: str) -> Path:
    """The shortcut in the Start menu, for this user only."""
    pthMenu = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return pthMenu / f"{title(strProfile)}.lnk"


def _for_all(strProfile: str) -> Path:
    """The shortcut that the installer makes when it installs the app for everybody on this computer."""
    pthMenu = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return pthMenu / f"{title(strProfile)}.lnk"


def in_menu(strProfile: str) -> bool:
    """Says if the app is in the Start menu."""
    return menu_entry(strProfile).is_file() or _for_all(strProfile).is_file()


def put(pthEntry: Path, objPaths: AppPaths) -> None:
    """Makes a shortcut that opens the app."""
    pthEntry.parent.mkdir(parents=True, exist_ok=True)
    write_shortcut(pthEntry, start_command(objPaths.strProfile), icon_file(objPaths), title(objPaths.strProfile))


def take(pthEntry: Path) -> None:
    """Deletes a shortcut."""
    pthEntry.unlink(missing_ok=True)


def set_in_menu(blnWanted: bool, objPaths: AppPaths) -> None:
    """Shows the app in the Start menu, or takes it out."""
    pthEntry = menu_entry(objPaths.strProfile)
    if blnWanted:
        put(pthEntry, objPaths)
        return
    take(pthEntry)
    if _for_all(objPaths.strProfile).is_file():
        raise OSError("The installer put it there for everybody on this computer. It goes when the app is uninstalled.")


def introduce(objPaths: AppPaths) -> None:
    """Nothing to do here: the window itself tells Windows its name and logo."""


# Names for windows and shortcuts


class _Key(ctypes.Structure):
    """The name of one property."""

    _fields_ = (("objGroup", Guid), ("intNumber", ctypes.c_uint32))


class _Value(ctypes.Structure):
    """A property's value. Only text is used here, which is kind 31."""

    _fields_ = (
        ("intKind", ctypes.c_uint16),
        ("lstUnused", ctypes.c_uint16 * 3),
        ("strText", ctypes.c_wchar_p),
        ("intMore", ctypes.c_void_p),
    )


def _set_texts(ptrStore: ctypes.c_void_p, dicTexts: dict[int, str]) -> None:
    """Writes properties about the app into a window or a shortcut."""
    for intNumber, strText in dicTexts.items():
        objKey, objValue = _Key(guid(APP_GROUP), intNumber), _Value(TEXT, (0, 0, 0), strText, None)
        call(ptrStore, 6, ctypes.pointer(objKey), ctypes.pointer(objValue))
    call(ptrStore, 7)


def name_window(intWindow: int, objPaths: AppPaths) -> None:
    """Tells the taskbar what to open, and with which picture, when this window is pinned to it."""
    ptrStore = ctypes.c_void_p()
    objWanted = guid(PROPERTY_STORE)
    fncFind = ctypes.windll.shell32.SHGetPropertyStoreForWindow
    fncFind.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    if fncFind(intWindow, ctypes.byref(objWanted), ctypes.byref(ptrStore)) < 0:
        raise OSError("Windows has no place for this window's name.")
    try:
        _set_texts(
            ptrStore,
            {
                RELAUNCH_COMMAND: subprocess.list2cmdline(start_command(objPaths.strProfile)),
                RELAUNCH_NAME: title(objPaths.strProfile),
                RELAUNCH_ICON: f"{icon_file(objPaths)},0",
                OWN_ID: APP_ID,
            },
        )
    finally:
        release(ptrStore)


def write_shortcut(pthShortcut: Path, lstCommand: Sequence[str], pthIcon: Path, strTitle: str) -> None:
    """Makes a Windows shortcut that opens the app under its own name."""
    objOle = ctypes.windll.ole32
    objOle.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    intReady = objOle.CoInitializeEx(None, 2)
    ptrLink, ptrStore, ptrFile = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        objClass, objWanted = guid(SHELL_LINK_CLASS), guid(SHELL_LINK)
        if objOle.CoCreateInstance(ctypes.byref(objClass), None, 1, ctypes.byref(objWanted), ctypes.byref(ptrLink)) < 0:
            raise OSError("Windows could not make a shortcut.")
        call(ptrLink, 7, ctypes.c_wchar_p(strTitle))
        call(ptrLink, 9, ctypes.c_wchar_p(str(Path.home())))
        call(ptrLink, 11, ctypes.c_wchar_p(subprocess.list2cmdline(lstCommand[1:])))
        call(ptrLink, 17, ctypes.c_wchar_p(str(pthIcon.absolute())), ctypes.c_int(0))
        call(ptrLink, 20, ctypes.c_wchar_p(lstCommand[0]))
        ptrStore = other_side(ptrLink, PROPERTY_STORE)
        _set_texts(ptrStore, {OWN_ID: APP_ID})
        ptrFile = other_side(ptrLink, PERSIST_FILE)
        # Windows refuses to save a shortcut unless it is told the whole path.
        call(ptrFile, 6, ctypes.c_wchar_p(str(pthShortcut.absolute())), ctypes.c_int(1))
    finally:
        for ptrObject in (ptrFile, ptrStore, ptrLink):
            release(ptrObject)
        if intReady >= 0:
            objOle.CoUninitialize()


# The taskbar


class Question:
    """A question to Windows that is answered some time later."""

    def __init__(self, ptrWork: ctypes.c_void_p) -> None:
        """Takes over the pointer to the running work."""
        self._ptrWork = ptrWork

    def answer(self) -> bool | None:
        """Yes, no, or None while there is no answer. After an answer, this may not be asked again."""
        ptrState, intState = other_side(self._ptrWork, ASYNC_STATE), ctypes.c_int()
        try:
            call(ptrState, 7, ctypes.pointer(intState))
        finally:
            release(ptrState)
        if intState.value == 0:
            return None
        blnYes = ctypes.c_bool()
        try:
            if intState.value == 1:
                call(self._ptrWork, 8, ctypes.pointer(blnYes))
        finally:
            release(self._ptrWork)
        return blnYes.value


def _manager() -> ctypes.c_void_p:
    """The part of Windows that looks after the taskbar. Raises OSError where programs may not talk to it."""
    import winreg

    with contextlib.suppress(FileNotFoundError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, NEEDS_PERMISSION[0]) as objKey:
        if winreg.QueryValueEx(objKey, NEEDS_PERMISSION[1])[0]:
            raise OSError("This version of Windows only lets some programs ask.")
    try:
        objBase = ctypes.windll.combase
    except OSError as excError:
        raise OSError("This version of Windows has no question for it.") from excError
    ptrName, ptrMaker, ptrManager = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    objWanted = guid(MANAGER_MAKER)
    if objBase.WindowsCreateString(ctypes.c_wchar_p(MANAGER), len(MANAGER), ctypes.byref(ptrName)) < 0:
        raise OSError("Windows did not answer.")
    try:
        if objBase.RoGetActivationFactory(ptrName, ctypes.byref(objWanted), ctypes.byref(ptrMaker)) < 0:
            raise OSError("This version of Windows has no question for it.")
        release(other_side(ptrMaker, FOR_PROGRAMS))
        call(ptrMaker, 6, ctypes.pointer(ptrManager))
    finally:
        release(ptrMaker)
        objBase.WindowsDeleteString(ptrName)
    if not ptrManager:
        raise OSError("There is no taskbar.")
    return ptrManager


def can_pin() -> bool:
    """Says if this Windows has the question."""
    try:
        release(_manager())
    except OSError:
        return False
    return True


def pin(objPaths: AppPaths) -> Later:
    """Has Windows ask the user. The window must be in front, and the user must have pressed a button for it."""
    # Windows only pins what is in its own menu.
    if not in_menu(objPaths.strProfile):
        set_in_menu(True, objPaths)
    ptrManager = _manager()
    try:
        blnAllowed, ptrWork = ctypes.c_bool(), ctypes.c_void_p()
        call(ptrManager, 7, ctypes.pointer(blnAllowed))
        if not blnAllowed.value:
            raise OSError("Windows does not allow it right now. Notifications have to be on for its question.")
        call(ptrManager, 10, ctypes.pointer(ptrWork))
    finally:
        release(ptrManager)
    return Question(ptrWork).answer
