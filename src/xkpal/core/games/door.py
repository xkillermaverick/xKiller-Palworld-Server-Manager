"""The door of a server that sleeps: the app keeps its ports and hears when somebody wants to join.

Programs that search the internet for servers knock at every door too. They send one packet, while a game tries again and
again. And they open a line without a word, or ask for a web page, while a game says at once what it is.
"""

from __future__ import annotations

import contextlib
import json
import re
import selectors
import socket
import threading
import time
from typing import BinaryIO

from .asking import packed

KNOCKS, WINDOW, _APART = 3, 12.0, 0.5
_PATIENCE = 2.0  # Seconds somebody gets to say what they want.
# Web pages, and the greeting of an encrypted line or of a remote shell.
_NO_GAME = re.compile(rb"(GET|HEAD|POST|OPTIONS|CONNECT|PUT|SSH-) ?|\x16\x03")


class Knocks:
    """Who knocked when."""

    def __init__(self) -> None:
        """Nobody did yet."""
        self._dicAt: dict[str, list[float]] = {}

    def enough(self, strFrom: str) -> bool:
        """Notes one more, and says if that is somebody who means it."""
        dblNow = time.monotonic()
        if len(self._dicAt) > 256:
            self._dicAt.clear()
        lstHis = [dblAt for dblAt in self._dicAt.get(strFrom, [])[-50:] if dblNow - dblAt < WINDOW]
        lstHis.append(dblNow)
        self._dicAt[strFrom] = lstHis
        return len(lstHis) >= KNOCKS and lstHis[-1] - lstHis[0] > _APART


def _number(filIn: BinaryIO) -> int:
    """A number the way Minecraft writes it."""
    intIs = 0
    for intAt in range(5):
        bytOne = filIn.read(1)
        if not bytOne:
            raise ValueError
        intIs |= (bytOne[0] & 127) << (7 * intAt)
        if bytOne[0] < 128:
            return intIs
    raise ValueError


def _packet(filIn: BinaryIO) -> bytes:
    """One packet of Minecraft."""
    intLong = _number(filIn)
    if not 0 < intLong < 2000:
        raise ValueError
    return filIn.read(intLong)


def _said(varIs: object) -> bytes:
    """An answer with one text in it."""
    bytText = json.dumps(varIs, ensure_ascii=False).encode()
    bytBody = b"\0" + packed(len(bytText)) + bytText
    return packed(len(bytBody)) + bytBody


class Door:
    """Keeps the ports of one server."""

    def __init__(self, lstPorts: list[tuple[int, str]], tupMinecraft: tuple[str, str, int] | None = None) -> None:
        """``lstPorts`` has each port with udp, tcp or both.

        Minecraft shows what ``tupMinecraft`` has: a line for its list of servers, one for whoever joins, and how many
        may play.
        """
        self.blnKnocked = False
        self._tupMinecraft, self._evtEnd, self._objKnocks = tupMinecraft, threading.Event(), Knocks()
        self._objAll = selectors.DefaultSelector()
        try:
            for intPort, strKind in lstPorts:
                if strKind != "tcp":
                    self._open(intPort, socket.SOCK_DGRAM)
                if strKind != "udp":
                    self._open(intPort, socket.SOCK_STREAM)
        except OSError:
            self._shut()
            raise
        self._thrWait = threading.Thread(target=self._wait, name="game-door", daemon=True)
        self._thrWait.start()

    def _open(self, intPort: int, enmKind: socket.SocketKind) -> None:
        """Takes one port."""
        sckOne = socket.socket(socket.AF_INET, enmKind)
        self._objAll.register(sckOne, selectors.EVENT_READ)
        if enmKind == socket.SOCK_STREAM and hasattr(socket, "SO_REUSEPORT"):
            # The lines of those who just left would hold it for a minute. Windows does not have that trouble.
            sckOne.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sckOne.bind(("0.0.0.0", intPort))
        if enmKind == socket.SOCK_STREAM:
            sckOne.listen(8)
        sckOne.setblocking(False)

    def _shut(self) -> None:
        """Gives the ports back."""
        for objKey in list(self._objAll.get_map().values()):
            objKey.fileobj.close()  # type: ignore[union-attr]
        self._objAll.close()

    def close(self) -> None:
        """Ends it, so that the server can have its ports."""
        self._evtEnd.set()
        self._thrWait.join(_PATIENCE * 2)

    def _wait(self) -> None:
        """Until somebody means it, or the door is closed."""
        while not self._evtEnd.is_set() and not self.blnKnocked:
            for objKey, _intWhat in self._objAll.select(0.3):
                sckOne = objKey.fileobj
                with contextlib.suppress(OSError, ValueError):
                    self._hear(sckOne)  # type: ignore[arg-type]
        self._shut()

    def _hear(self, sckOne: socket.socket) -> None:
        """One packet, or one line that somebody opens."""
        if sckOne.type == socket.SOCK_DGRAM:
            _bytIs, tupFrom = sckOne.recvfrom(2048)
            self.blnKnocked |= self._objKnocks.enough(tupFrom[0])
            return
        sckHis, _tupFrom = sckOne.accept()
        with sckHis:
            sckHis.settimeout(_PATIENCE)
            if self._tupMinecraft is not None:
                self._minecraft(sckHis, *self._tupMinecraft)
            elif (bytIs := sckHis.recv(64)) and not _NO_GAME.match(bytIs):
                self.blnKnocked = True

    def _minecraft(self, sckHis: socket.socket, strAsleep: str, strWakes: str, intMost: int) -> None:
        """Its list of servers only asks. Whoever joins wakes it."""
        with sckHis.makefile("rb") as filIn:
            bytHello = _packet(filIn)
            if bytHello[:1] != b"\0":
                return
            if bytHello[-1] != 1:
                sckHis.sendall(_said({"text": strWakes}))
                self.blnKnocked = True
                return
            intVersion, intShift = 0, 0
            for bytOne in bytHello[1:6]:
                intVersion |= (bytOne & 127) << intShift
                intShift += 7
                if bytOne < 128:
                    break
            _packet(filIn)
            # With the version of whoever asks, the list does not say that it does not fit.
            dicVersion = {"name": "", "protocol": intVersion if intVersion < 2**31 else -1}
            dicPlayers = {"max": intMost, "online": 0}
            sckHis.sendall(_said({"version": dicVersion, "players": dicPlayers, "description": {"text": strAsleep}}))
            bytPing = _packet(filIn)
            sckHis.sendall(packed(len(bytPing)) + bytPing)
