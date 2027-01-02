"""The scoreboard of the old server of Halo 2 for Windows Vista, which has no other way to tell points.

Its console only says who is there. So this looks where the server keeps its own scoreboard, in the memory of the
program, as the server tools of that time did. It only reads, only from the server this app started, and never from a
game somebody plays. A scoreboard that does not look right is none: another version may keep it somewhere else.

The server of Project Cartographer is the same program. It has ranks of its own, and a player's game tells the server
which one to show. So that rank is shown, and never counts for anything: a changed game can tell a wrong one.
"""

from __future__ import annotations

import ctypes
import struct
from collections.abc import Callable

import psutil

from ..layout import WINDOWS
from .asking import Now, Player, clean
from .rating import TOP

# Where it is, counted from the beginning of h2server.exe. Sixteen places for players, one behind the other.
_COUNT, _NAMES, _POINTS, _TEAMS = 0x53329C, 0x9917DA, 0x991BDC, 0x991C1C
_IN_TEAMS = 0x992880
# What it keeps about everybody, from the name on: so far apart, and so far behind the name the rank.
_RECORDS, _APART, _RANK = 0x540648, 164, 126
_PLACES, _LETTERS = 16, 32  # A name has 64 bytes, two for each letter.
_MOST_POINTS = 100_000
# The colours of the teams in Halo 2, in its own order.
_COLOURS = ("Red", "Blue", "Yellow", "Green", "Purple", "Orange", "Brown", "Pink")


def _name(bytName: bytes) -> str:
    """A name as it stands in the memory."""
    return bytName[: _LETTERS * 2].decode("utf-16-le", "replace").partition("\0")[0]


def _ranks(fncRead: Callable[[int, int], bytes]) -> dict[str, int]:
    """The ranks the game shows, by name. Whoever has none is not in there."""
    try:
        bytAll = fncRead(_RECORDS, _PLACES * _APART)
    except OSError:
        return {}
    lstAll = [bytAll[intAt : intAt + _APART] for intAt in range(0, len(bytAll), _APART)]
    return {_name(bytOne): bytOne[_RANK] for bytOne in lstAll if len(bytOne) == _APART and 1 <= bytOne[_RANK] <= TOP}


def read(fncRead: Callable[[int, int], bytes]) -> Now | None:
    """Reads the scoreboard. ``fncRead`` gives so many bytes from a place, counted from the beginning of the program."""
    (intCount,) = struct.unpack("<i", fncRead(_COUNT, 4))
    if not 0 <= intCount <= _PLACES:
        return None
    bytNames = fncRead(_NAMES, _PLACES * _LETTERS * 2)
    tupPoints = struct.unpack(f"<{_PLACES}i", fncRead(_POINTS, _PLACES * 4))
    bytTeams, blnTeams = fncRead(_TEAMS, _PLACES * 2), fncRead(_IN_TEAMS, 1) != b"\0"
    lstHere, dicRanks = [], _ranks(fncRead)
    for intAt in range(intCount):
        strRaw = _name(bytNames[intAt * _LETTERS * 2 :])
        strName, intTeam = clean(strRaw), bytTeams[intAt * 2]
        if not strName or strName != strRaw.strip() or "\ufffd" in strName or abs(tupPoints[intAt]) > _MOST_POINTS:
            return None
        strTeam = _COLOURS[intTeam] if blnTeams and intTeam < len(_COLOURS) else ""
        lstHere.append(Player(strName, tupPoints[intAt], None, strTeam, dicRanks.get(strRaw, 0)))
    return Now(intPlayers=intCount, lstHere=lstHere)


def look(prcServer: psutil.Process | None) -> Now | None:
    """Who plays on this server, with their points. Only on Windows, where it runs without help."""
    if not WINDOWS or prcServer is None:
        return None
    try:
        with _Memory(prcServer.pid) as objMemory:
            return read(objMemory.read)
    except (OSError, ValueError, struct.error):
        return None


class _Memory:
    """The memory of another program, to read and nothing else."""

    def __init__(self, intProcess: int) -> None:
        """Opens it with the rights to ask for its parts and to read."""
        self._objKernel = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        self._objKernel.OpenProcess.restype = ctypes.c_void_p
        # PROCESS_VM_READ and PROCESS_QUERY_INFORMATION.
        self._objProcess = ctypes.c_void_p(self._objKernel.OpenProcess(0x0010 | 0x0400, False, intProcess))
        if not self._objProcess:
            raise OSError
        objParts, intLong = (ctypes.c_void_p * 1)(), ctypes.c_ulong()
        # The program itself is always its first part, for 32 bits too.
        if not self._objKernel.K32EnumProcessModulesEx(
            self._objProcess, objParts, ctypes.sizeof(objParts), ctypes.byref(intLong), 3
        ):
            self.close()
            raise OSError
        self._intStart = objParts[0] or 0

    def __enter__(self) -> _Memory:
        """For ``with``."""
        return self

    def __exit__(self, *_tupWhy: object) -> None:
        """Closes it."""
        self.close()

    def read(self, intPlace: int, intMany: int) -> bytes:
        """So many bytes from a place, counted from the beginning of the program."""
        bytRoom, intGot = ctypes.create_string_buffer(intMany), ctypes.c_size_t()
        blnDone = self._objKernel.ReadProcessMemory(
            self._objProcess,
            ctypes.c_void_p(self._intStart + intPlace),
            bytRoom,
            ctypes.c_size_t(intMany),
            ctypes.byref(intGot),
        )
        if not blnDone or intGot.value != intMany:
            raise OSError
        return bytRoom.raw

    def close(self) -> None:
        """Gives it back."""
        self._objKernel.CloseHandle(self._objProcess)
