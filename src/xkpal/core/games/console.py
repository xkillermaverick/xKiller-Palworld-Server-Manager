"""The console of a server on Windows. Some old ones, like those of Halo, read keys and paint signs, and hear nothing else.

Such a server gets a console of its own that nobody sees. The app types into it, and copies what is new on it into the
log. Only one program can be at a console at a time, so everything here waits for its turn.
"""

from __future__ import annotations

import contextlib
import ctypes
import re
import threading
from collections.abc import Callable, Iterator, Sequence
from typing import Any

_lckTurn = threading.Lock()
_READ_WRITE, _SHARED, _EXISTING = 0xC0000000, 3, 3
_KEY, _ENTER = 1, 13
_STANDARD = (-10, -11, -12)  # Where a program reads from, writes to, and writes its errors to.
_MOST_LINES = 2000
_SIGNS = re.compile(r"\x1B(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07|[@-Z\\-_])|[\x00-\x08\x0B-\x1F]")


class _Stroke(ctypes.Structure):
    """A key that is pressed or let go, as Windows wants it."""

    _fields_ = (
        ("intKind", ctypes.c_uint16),
        ("intPad", ctypes.c_uint16),
        ("intDown", ctypes.c_int32),
        ("intRepeat", ctypes.c_uint16),
        ("intKey", ctypes.c_uint16),
        ("intScan", ctypes.c_uint16),
        ("intSign", ctypes.c_uint16),
        ("intMore", ctypes.c_uint32),
    )


class _Screen(ctypes.Structure):
    """How large a console is, and where it writes next."""

    _fields_ = (
        ("intWide", ctypes.c_int16),
        ("intHigh", ctypes.c_int16),
        ("intColumn", ctypes.c_int16),
        ("intRow", ctypes.c_int16),
        ("intPaint", ctypes.c_uint16),
        ("arrWindow", ctypes.c_int16 * 4),
        ("arrMost", ctypes.c_int16 * 2),
    )


def clean(strText: str) -> str:
    """Without the signs for colors and for moving around on a screen."""
    return _SIGNS.sub("", strText.replace("\r\n", "\n"))


def _there[T](intPid: int, strName: str, fncDo: Callable[[Any, int], T | None]) -> T | None:
    """Does something at the console of another program, for a moment. This app has none of its own."""
    objSystem = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    objSystem.CreateFileW.restype = objSystem.GetStdHandle.restype = ctypes.c_void_p
    with _lckTurn:
        lstOwn = [objSystem.GetStdHandle(intOne) for intOne in _STANDARD]
        objSystem.FreeConsole()
        if not objSystem.AttachConsole(intPid):
            _take_back(objSystem, lstOwn)
            return None
        # Ctrl+C there must not reach this app while it is there too.
        objSystem.SetConsoleCtrlHandler(None, True)
        try:
            intFile = objSystem.CreateFileW(strName, ctypes.c_uint32(_READ_WRITE), _SHARED, None, _EXISTING, 0, None)
            if intFile in (None, ctypes.c_void_p(-1).value):
                return None
            try:
                return fncDo(objSystem, intFile)
            finally:
                objSystem.CloseHandle(ctypes.c_void_p(intFile))
        finally:
            objSystem.FreeConsole()
            objSystem.SetConsoleCtrlHandler(None, False)
            _take_back(objSystem, lstOwn)


def _take_back(objSystem: Any, lstOwn: list[int | None]) -> None:
    """Puts back where this app reads from and writes to. Windows points that at the other console, which is gone again.

    Every program that the app starts later would inherit it, and would not start.
    """
    intFlags = ctypes.c_uint32()
    for intOne, intHandle in zip(_STANDARD, lstOwn, strict=True):
        blnThere = bool(intHandle) and objSystem.GetHandleInformation(ctypes.c_void_p(intHandle), ctypes.byref(intFlags))
        objSystem.SetStdHandle(intOne, ctypes.c_void_p(intHandle if blnThere else None))


@contextlib.contextmanager
def heard() -> Iterator[None]:
    """A program that is started in here hears Ctrl+C, which is how it is asked to close.

    Windows hands the wish not to hear it down to every program that is started. This app has it for a moment whenever
    it is at a console, and may have got it from whatever started the app.
    """
    with _lckTurn:
        ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)  # type: ignore[attr-defined]
        yield


def press(intPid: int, strLine: str) -> bool:
    """Types a line into the console of a server, and Enter. False means that it has none that can be reached."""
    if any(ord(strOne) < 32 for strOne in strLine):
        return False

    def type_all(objSystem: Any, intFile: int) -> bool | None:
        """Every key goes down and up."""
        lstKeys = [
            _Stroke(_KEY, 0, intDown, 1, *((_ENTER, 28) if strOne == "\r" else (0, 0)), ord(strOne) & 0xFFFF, 0)
            for strOne in f"{strLine}\r"
            for intDown in (1, 0)
        ]
        intDone = ctypes.c_uint32()
        objKeys = (_Stroke * len(lstKeys))(*lstKeys)
        blnWell = objSystem.WriteConsoleInputW(ctypes.c_void_p(intFile), objKeys, len(lstKeys), ctypes.byref(intDone))
        return True if blnWell and intDone.value == len(lstKeys) else None

    return bool(_there(intPid, "CONIN$", type_all))


def see(intPid: int) -> list[str] | None:
    """The lines on the console of a server, or nothing when it has none."""

    def read_all(objSystem: Any, intFile: int) -> list[str] | None:
        """Line by line, down to where it writes next."""
        objScreen = _Screen()
        if (
            not objSystem.GetConsoleScreenBufferInfo(ctypes.c_void_p(intFile), ctypes.byref(objScreen))
            or objScreen.intWide < 1
        ):
            return None
        strBuffer, intGot, lstLines = ctypes.create_unicode_buffer(objScreen.intWide + 1), ctypes.c_uint32(), []
        for intRow in range(max(0, objScreen.intRow - _MOST_LINES), objScreen.intRow):
            if not objSystem.ReadConsoleOutputCharacterW(
                ctypes.c_void_p(intFile), strBuffer, objScreen.intWide, ctypes.c_uint32(intRow << 16), ctypes.byref(intGot)
            ):
                return None
            lstLines.append(strBuffer[: intGot.value].rstrip("\0 "))
        return lstLines

    return _there(intPid, "CONOUT$", read_all)


def fresh(lstBefore: Sequence[str], lstNow: Sequence[str]) -> list[str]:
    """The lines that came since the last look. What was seen last is still there, higher up."""
    for intSame in range(min(len(lstBefore), len(lstNow)), 0, -1):
        if list(lstBefore[-intSame:]) == list(lstNow[:intSame]):
            return list(lstNow[intSame:])
    return list(lstNow)
