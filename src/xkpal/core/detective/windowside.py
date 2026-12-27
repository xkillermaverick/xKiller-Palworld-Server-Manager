"""Reads the message windows of the server on Windows.

Palworld can stop at a window with an error and an OK button. On a server nobody sees it, so the program waits there for
ever, runs, and never answers.
"""

from __future__ import annotations

import contextlib
import ctypes
from collections.abc import Collection

import psutil

from ..layout import WINDOWS

# What Windows calls the kind of window that holds a message and some buttons.
_MESSAGE = "#32770"
_LONGEST = 1000


def _own(prcServer: psutil.Process) -> set[int]:
    """The numbers of the server's program and of what it started."""
    setNumbers = {prcServer.pid}
    with contextlib.suppress(psutil.Error, OSError):
        setNumbers |= {prcOther.pid for prcOther in prcServer.children(recursive=True)}
    return setNumbers


def message(prcServer: psutil.Process | None) -> str:
    """The words in a message window of the server, or nothing when none is open."""
    if not WINDOWS or prcServer is None:
        return ""
    with contextlib.suppress(OSError, AttributeError):
        return _read(_own(prcServer))
    return ""


def _read(setNumbers: Collection[int]) -> str:
    """Goes through the open windows until one of these programs has a message on the screen."""
    objUser = ctypes.WinDLL("user32")
    typVisit = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    objUser.EnumWindows.argtypes = (typVisit, ctypes.c_void_p)
    objUser.EnumChildWindows.argtypes = (ctypes.c_void_p, typVisit, ctypes.c_void_p)
    objUser.IsWindowVisible.argtypes = (ctypes.c_void_p,)
    objUser.GetWindowThreadProcessId.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
    for fncText in (objUser.GetWindowTextW, objUser.GetClassNameW):
        fncText.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
    lstParts: list[str] = []

    def words(ptrWindow: int, strWhat: str = "GetWindowTextW") -> str:
        """The text of a window or of a part of one. Windows keeps it, so a program that hangs still answers."""
        strText = ctypes.create_unicode_buffer(_LONGEST)
        getattr(objUser, strWhat)(ptrWindow, strText, _LONGEST)
        return " ".join(strText.value.split())

    def inside(ptrPart: int, _ptrMore: int) -> bool:
        """Takes the texts of a message, without its buttons."""
        if words(ptrPart, "GetClassNameW").lower() != "button" and (strWords := words(ptrPart)):
            lstParts.append(strWords)
        return True

    def visit(ptrWindow: int, _ptrMore: int) -> bool:
        """Looks at one window. Ends the search at the first message."""
        intOwner = ctypes.c_ulong()
        objUser.GetWindowThreadProcessId(ptrWindow, ctypes.byref(intOwner))
        if (
            intOwner.value not in setNumbers
            or not objUser.IsWindowVisible(ptrWindow)
            or words(ptrWindow, "GetClassNameW") != _MESSAGE
        ):
            return True
        strTitle = words(ptrWindow)
        objUser.EnumChildWindows(ptrWindow, typVisit(inside), None)
        lstParts.insert(0, f"{strTitle}:" if lstParts and strTitle else strTitle)
        return False

    objUser.EnumWindows(typVisit(visit), None)
    return " ".join(strPart for strPart in lstParts if strPart)
