"""Who this install is, for the website: a random ID, a ticket that proves it, and a mark of the computer.

The random ID is made once and is the same for every server on this computer. The website answers the first question with a
ticket, and only whoever has it can speak for this ID. The mark of the computer stays the same when the app is deleted and
installed again. It is made from the ID that the system has already, mixed with a key of this app, so the real one never
leaves the computer and nobody can compare it with other programs.

None of it is a proof: a person can change every ID and every line of this app. Only a signed product key cannot be made up.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import logging
import os
import re
import subprocess
import uuid
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from .files import write_atomic
from .layout import MAC, WINDOWS

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

# Never change it, or every computer becomes a new one.
# The name the app had first. Another one would make a new computer out of each.
_APP = b"xKiller Palworld Server Manager, mark of the computer, 1"
_TICKET = re.compile(r"[\x21-\x7e]{16,1280}")
# Some makers of mainboards leave one of these in every computer.
_NO_ID = {bytes(16), b"\xff" * 16}


def read(objEngine: Engine) -> tuple[str, str]:
    """The ID of this install and its ticket. Without a ticket, the website has not answered yet."""
    pthPlace = objEngine.objPaths.install
    try:
        lstLines = pthPlace.read_text(encoding="utf-8").split()
        strInstall = str(uuid.UUID(lstLines[0]))
    except (OSError, ValueError, IndexError):
        return renew(objEngine), ""
    return strInstall, lstLines[1] if len(lstLines) > 1 else ""


def renew(objEngine: Engine) -> str:
    """Makes a new ID."""
    strInstall = str(uuid.uuid4())
    write_atomic(objEngine.objPaths.install, f"{strInstall}\n".encode(), blnPrivate=True)
    return strInstall


def keep_ticket(objEngine: Engine, strInstall: str, strTicket: str) -> None:
    """Writes down what the website gave out for this ID."""
    if _TICKET.fullmatch(strTicket) and read(objEngine) != (strInstall, strTicket):
        write_atomic(objEngine.objPaths.install, f"{strInstall}\n{strTicket}\n".encode(), blnPrivate=True)


# The computer


@cache
def computer() -> str:
    """The mark of this computer, or nothing when it has no ID of its own."""
    try:
        bytOwn = _windows() if WINDOWS else _mac() if MAC else _linux()
    except (OSError, AttributeError, subprocess.SubprocessError):
        logApp.info("This computer has no ID", exc_info=True)
        return ""
    return hmac.new(_APP, bytOwn, hashlib.sha256).hexdigest()[:32] if bytOwn else ""


def in_container() -> bool:
    """Says if this is a container, which has no computer of its own and ends together with its first program."""
    return any(os.path.exists(strMark) for strMark in ("/.dockerenv", "/run/.containerenv"))  # noqa: PTH110


def _linux() -> bytes:
    """What the system wrote down when it was installed. In a container it comes from an image that many people share."""
    if in_container():
        return b""
    strSaid = Path("/etc/machine-id").read_text(encoding="ascii", errors="replace").strip().lower()
    return strSaid.encode() if re.fullmatch(r"[0-9a-f]{32}", strSaid) and strSaid.strip("0") else b""


def _mac() -> bytes:
    """The ID that Apple gave to this Mac."""
    objSaid = subprocess.run(
        ["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    objFound = re.search(r'"IOPlatformUUID"\s*=\s*"([0-9A-Fa-f-]{36})"', objSaid.stdout)
    return objFound[1].lower().encode() if objFound else b""


def _windows() -> bytes:
    """The ID of this Windows, together with the one of the mainboard.

    Computers that were copied from the same image have the same ID of Windows, which is common where servers are rented
    out. The mainboard of each virtual one is still a different one.
    """
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    ) as objHandle:
        strWindows = str(winreg.QueryValueEx(objHandle, "MachineGuid")[0]).strip().lower()
    return strWindows.encode() + b"|" + board_id(_firmware())


def _firmware() -> bytes:
    """The table in which the mainboard describes itself."""
    objSystem = ctypes.windll.kernel32
    intTable = int.from_bytes(b"RSMB", "big")
    intSize = objSystem.GetSystemFirmwareTable(intTable, 0, None, 0)
    objTable = ctypes.create_string_buffer(max(intSize, 8))
    objSystem.GetSystemFirmwareTable(intTable, 0, objTable, intSize)
    # The first 8 bytes say which version it is and how long.
    return objTable.raw[8:intSize]


def board_id(bytTable: bytes) -> bytes:
    """Finds the ID of the mainboard in its table, or nothing. Each part has its kind, its length and words after it."""
    intAt = 0
    while intAt + 4 <= len(bytTable):
        intKind, intLength = bytTable[intAt], bytTable[intAt + 1]
        if intLength < 4:
            break
        if intKind == 1 and intLength >= 24:
            bytId = bytTable[intAt + 8 : intAt + 24]
            return b"" if bytId in _NO_ID or len(bytId) < 16 else bytId.hex().encode()
        # Two empty bytes end the words, and with them the part.
        intEnd = bytTable.find(b"\0\0", intAt + intLength)
        if intEnd < 0:
            break
        intAt = intEnd + 2
    return b""
