"""Sends one console command. Only used by the Console page and repeating commands."""

from __future__ import annotations

import socket
import struct

LOGIN, COMMAND, LOGIN_REPLY = 3, 2, 2
MAX_PACKET = 1024 * 1024


class RconError(RuntimeError):
    """The console connection did not work, in words the user can read."""

    pass


def _pack(intNumber: int, intKind: int, strText: str) -> bytes:
    """Builds one message for the server."""
    bytBody = struct.pack("<ii", intNumber, intKind) + strText.encode("utf-8") + b"\0\0"
    return struct.pack("<i", len(bytBody)) + bytBody


def _exactly(sckLink: socket.socket, intSize: int) -> bytes:
    """Reads exactly this many bytes."""
    bytData = b""
    while len(bytData) < intSize:
        bytPart = sckLink.recv(intSize - len(bytData))
        if not bytPart:
            raise RconError("The server closed the console connection.")
        bytData += bytPart
    return bytData


def _read(sckLink: socket.socket) -> tuple[int, int, str]:
    """Reads one message from the server."""
    (intSize,) = struct.unpack("<i", _exactly(sckLink, 4))
    if not 8 <= intSize <= MAX_PACKET:
        raise RconError("The server sent a console answer this app could not read.")
    bytBody = _exactly(sckLink, intSize)
    intNumber, intKind = struct.unpack("<ii", bytBody[:8])
    return intNumber, intKind, bytBody[8:].rstrip(b"\0").decode("utf-8", errors="replace")


def run(intPort: int, strPassword: str, strCommand: str, *, dblTimeout: float = 8.0) -> str:
    """Returns what the server answered. Some commands answer nothing."""
    strCommand = " ".join(strCommand.split())
    if not strCommand:
        raise RconError("Type a command first.")
    try:
        with socket.create_connection(("127.0.0.1", intPort), timeout=dblTimeout) as sckLink:
            sckLink.sendall(_pack(1, LOGIN, strPassword))
            intNumber, intKind, _ = _read(sckLink)
            if intKind != LOGIN_REPLY:
                intNumber, intKind, _ = _read(sckLink)
            if intNumber == -1:
                raise RconError("The server did not accept the admin password.")
            sckLink.sendall(_pack(2, COMMAND, strCommand))
            strAnswer = ""
            try:
                strAnswer = _read(sckLink)[2]
                # Long answers come in parts with nothing to mark the last one.
                sckLink.settimeout(0.3)
                while strPart := _read(sckLink)[2]:
                    strAnswer += strPart
            except TimeoutError:
                pass
            return strAnswer.strip()
    except ConnectionError as excError:
        raise RconError(
            "The console connection is closed. Turn on RCON in World settings, then restart the server."
        ) from excError
    except OSError as excError:
        raise RconError("The server did not answer the command.") from excError
