"""Asks a PHP for one page, without a web server in between. So the app can run a script of its own in a website.

The way both talk is FastCGI 1.0: small records with a head of eight bytes each.
"""

from __future__ import annotations

import socket
import struct
from contextlib import closing
from pathlib import Path

from ..hosting.kit import KitError
from .webserver import Place

_BEGIN, _END, _WORDS, _INPUT, _OUTPUT, _ERRORS = 1, 3, 4, 5, 6, 7
_LARGEST = 32 * 1024**2


def _record(intKind: int, bytPart: bytes) -> bytes:
    """One record. The app only ever asks for one page at a time, so each of them is about number 1."""
    return struct.pack(">BBHHBB", 1, intKind, 1, len(bytPart), 0, 0) + bytPart


def _pair(strName: str, strValue: str) -> bytes:
    """A name and its value, each with its length in front."""
    bytName, bytValue = strName.encode(), strValue.encode()
    return b"".join(
        struct.pack(">B", len(bytOne)) if len(bytOne) < 128 else struct.pack(">I", len(bytOne) | 1 << 31)
        for bytOne in (bytName, bytValue)
    ) + (bytName + bytValue)


def _read(objLine: socket.socket, intMany: int) -> bytes:
    """Exactly so many bytes, or an error when the other side ends before."""
    bytAll = b""
    while len(bytAll) < intMany:
        if not (bytPart := objLine.recv(intMany - len(bytAll))):
            raise KitError("PHP ended before it had an answer.")
        bytAll += bytPart
    return bytAll


def ask(objPlace: Place, pthScript: Path, dicWords: dict[str, str], bytBody: bytes, dblWait: float) -> str:
    """Runs a script and gives what it says, without its headers."""
    dicAll = {
        "GATEWAY_INTERFACE": "CGI/1.1",
        "REQUEST_METHOD": "POST",
        "SCRIPT_FILENAME": str(pthScript),
        "SCRIPT_NAME": f"/{pthScript.name}",
        "REQUEST_URI": f"/{pthScript.name}",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "REMOTE_ADDR": "127.0.0.1",
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(bytBody)),
        **dicWords,
    }
    bytWords = b"".join(_pair(strName, strValue) for strName, strValue in dicAll.items())
    lstParts = [_record(_BEGIN, struct.pack(">HB5x", 1, 0)), _record(_WORDS, bytWords), _record(_WORDS, b"")]
    lstParts += [_record(_INPUT, bytBody[intAt : intAt + 65000]) for intAt in range(0, len(bytBody), 65000)]
    objLine = socket.socket(socket.AF_INET if objPlace.pthSocket is None else socket.AF_UNIX)
    with closing(objLine):
        try:
            objLine.settimeout(dblWait)
            objLine.connect(str(objPlace.pthSocket) if objPlace.pthSocket else ("127.0.0.1", objPlace.intPhpPort))
            objLine.sendall(b"".join([*lstParts, _record(_INPUT, b"")]))
            bytSaid = b""
            while len(bytSaid) < _LARGEST:
                _intVersion, intKind, _intNumber, intLong, intFill, _intNone = struct.unpack(">BBHHBB", _read(objLine, 8))
                bytPart = _read(objLine, intLong + intFill)[:intLong]
                if intKind == _END:
                    break
                if intKind == _OUTPUT:
                    bytSaid += bytPart
        except TimeoutError as excError:
            raise KitError("PHP needs too long for this.") from excError
        except OSError as excError:
            raise KitError(f"PHP cannot be reached: {excError.strerror or excError}") from excError
    return bytSaid.partition(b"\r\n\r\n")[2].decode("utf-8", "replace")
