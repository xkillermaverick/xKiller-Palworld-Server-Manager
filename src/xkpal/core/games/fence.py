"""A fence around the server of another game, decided before anybody gets in. ``warding`` only ends what has begun.

On Linux it is the one Palworld has, Bubblewrap: the server sees its own folder and the parts of the system it needs,
and has a home of its own in there. On Windows it can start no other program, which is what somebody who got in does
next. It can still read and write what the user can: Windows has no simple lock for files that every game stands.
"""

from __future__ import annotations

import ctypes
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from ..layout import LINUX, WINDOWS
from ..ways.sandbox import Bubble
from .warding import loose

HELP = "The server can start no other program." if WINDOWS else "The server sees only its own folder."
_HOME = ".home"
_LIMIT_INFO, _ONE_PROGRAM = 2, 0x8
_MAY_USE = 0x0100 | 0x0001  # Put it under a limit, and end it.


def possible() -> bool:
    """Says if there is a fence for this system. A Mac has none that programs may use."""
    return LINUX or WINDOWS


def problem(strProgram: str, pthRoot: Path, pthWorlds: Path | None) -> str:
    """Why this server cannot have one, or nothing."""
    if WINDOWS:
        return "This server is a script, and those start other programs themselves." if _script(strProgram) else ""
    if pthWorlds is not None and not pthWorlds.resolve().is_relative_to(pthRoot.resolve()):
        return "Its world lies outside of its folder, where the sandbox would hide it."
    return Bubble(pthRoot, []).problem()


def _script(strProgram: str) -> bool:
    """Says if it cannot run without starting something else. Java is one program."""
    return loose(strProgram) and not re.search(r"javaw?(?:\.exe)?$", strProgram)


def wrap(lstCommand: Sequence[str], pthRoot: Path, dicMore: Mapping[str, str]) -> list[str]:
    """The command that starts it behind the fence, on Linux. What it writes into its home stays in its folder."""
    pthHome = pthRoot / _HOME
    pthHome.mkdir(parents=True, exist_ok=True)
    lstAll, _dicNone = Bubble(pthRoot, []).wrap(list(lstCommand), dict(dicMore))
    intAt = lstAll.index("--chdir")
    strInside = lstAll[lstAll.index("HOME") + 1]
    return [*lstAll[:intAt], "--bind", str(pthHome.resolve()), strInside, *lstAll[intAt:]]


def hold(intPid: int) -> bool:
    """From now on this program can start no other one. Only on Windows."""
    objSystem = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    for strName in ("CreateJobObjectW", "OpenProcess"):
        getattr(objSystem, strName).restype = ctypes.c_void_p
    ptrJob = objSystem.CreateJobObjectW(None, None)
    ptrServer = objSystem.OpenProcess(_MAY_USE, False, intPid)
    try:
        # JOBOBJECT_BASIC_LIMIT_INFORMATION: two times, which limits count, two sizes, how many programs, and the rest.
        # ctypes puts the gaps where Windows has them.
        objLimits = _Limits(intFlags=_ONE_PROGRAM, intPrograms=1)
        return bool(
            ptrJob
            and ptrServer
            and objSystem.SetInformationJobObject(
                ctypes.c_void_p(ptrJob), _LIMIT_INFO, ctypes.byref(objLimits), ctypes.sizeof(objLimits)
            )
            and objSystem.AssignProcessToJobObject(ctypes.c_void_p(ptrJob), ctypes.c_void_p(ptrServer))
        )
    finally:
        # The limit lives as long as the server does.
        for ptrOne in (ptrServer, ptrJob):
            if ptrOne:
                objSystem.CloseHandle(ctypes.c_void_p(ptrOne))


class _Limits(ctypes.Structure):
    """JOBOBJECT_BASIC_LIMIT_INFORMATION."""

    _fields_ = (
        ("intTimeEach", ctypes.c_int64),
        ("intTimeAll", ctypes.c_int64),
        ("intFlags", ctypes.c_uint32),
        ("intLeast", ctypes.c_size_t),
        ("intMost", ctypes.c_size_t),
        ("intPrograms", ctypes.c_uint32),
        ("intCores", ctypes.c_size_t),
        ("intPriority", ctypes.c_uint32),
        ("intSchedule", ctypes.c_uint32),
    )
