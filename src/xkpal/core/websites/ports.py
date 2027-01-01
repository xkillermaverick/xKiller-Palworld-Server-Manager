"""Finds ports on this computer that nobody uses."""

from __future__ import annotations

import contextlib
import socket
from collections.abc import Iterable

from ..layout import WINDOWS


def free_port() -> int:
    """A port for this moment. The system picks it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sckTry:
        sckTry.bind(("127.0.0.1", 0))
        return int(sckTry.getsockname()[1])


def is_free(intPort: int, enmKind: socket.SocketKind = socket.SOCK_STREAM) -> bool:
    """Says if nobody listens there."""
    with socket.socket(socket.AF_INET, enmKind) as sckTry, contextlib.suppress(OSError):
        if not WINDOWS and enmKind is socket.SOCK_STREAM:
            # A port that was in use a moment ago counts as free. On Windows the same words would mean something else.
            sckTry.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sckTry.bind(("127.0.0.1", intPort))
        return True
    return False


def free_on_six(intPort: int) -> bool:
    """Says if this computer has the newer address for itself, ::1, and nobody listens on this port there."""
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sckTry:
        sckTry.bind(("::1", intPort))
        return True
    return False


def next_free(intFrom: int, itrTaken: Iterable[int]) -> int:
    """The first port from there on that is free and that no other website was given."""
    setTaken = set(itrTaken)
    return next((intPort for intPort in range(intFrom, 65536) if intPort not in setTaken and is_free(intPort)), free_port())


def greets(intPort: int) -> bool:
    """Says if a database talks there. It opens its door first, reads its orders after that, and greets last."""
    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", intPort), 1) as sckDoor:
        return bool(sckDoor.recv(1))
    return False


def answers(intPort: int) -> bool:
    """Says if somebody listens there."""
    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", intPort), 2):
        return True
    return False
