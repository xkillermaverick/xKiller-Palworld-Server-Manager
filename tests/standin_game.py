#!/usr/bin/env python3
"""A game server that is none: it speaks like one of Minecraft, in its log and over its port, and hears what is typed.

It is started the way a real one is, so it finds its ports in ``server.properties``. A file "trouble" beside it makes it
end with an error, and a file "stubborn" makes it deaf to everything but force.
"""

from __future__ import annotations

import json
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

_PLAYERS: list[str] = []


def _say(strText: str) -> None:
    """One line of the log."""
    print(f"[12:00:00] [Server thread/INFO]: {strText}", flush=True)


def _do(strLine: str) -> None:
    """Does a command."""
    strWord, _, strRest = strLine.strip().partition(" ")
    if strWord == "stop":
        _say("Stopping the server")
        Path("world").mkdir(exist_ok=True)
        Path("world/level.dat").write_bytes(b"saved at the end")
        threading.Timer(0.2, lambda: signal.raise_signal(signal.SIGTERM)).start()
    elif strWord == "save-all":
        Path("world").mkdir(exist_ok=True)
        Path("world/level.dat").write_bytes(b"saved")
        _say("Saved the game")
    elif strWord == "join":
        _PLAYERS.append(strRest)
        _say(f"{strRest} joined the game")
    elif strWord == "leave":
        _PLAYERS.remove(strRest)
        _say(f"{strRest} left the game")
    elif strWord == "crash":
        _say("Something broke")
        signal.raise_signal(signal.SIGKILL)
    elif strWord == "raw":
        # As an anti-cheat would say it.
        _say(strRest)
    elif strWord == "open":
        # As somebody would who got in.
        subprocess.Popen(["/bin/sh", "-c", f"{strRest}; true"])
    elif strWord == "say":
        _say(f"[Server] {strRest}")
    elif strWord == "list":
        _say(f"There are {len(_PLAYERS)} of a max of 20 players online")


def _status(sckLine: socket.socket) -> None:
    """The question of the game's own list of servers."""
    with sckLine:
        sckLine.recv(4096)
        dicIs = {
            "version": {"name": "1.2.3"},
            "players": {"max": 20, "online": len(_PLAYERS), "sample": [{"name": strName} for strName in _PLAYERS]},
            "description": {"text": "A stand-in"},
        }
        bytText = json.dumps(dicIs).encode()

        def packed(intIs: int) -> bytes:
            """Seven bits in each byte."""
            return bytes([intIs]) if intIs < 128 else bytes([intIs & 127 | 128, intIs >> 7])

        bytAll = b"\0" + packed(len(bytText)) + bytText
        sckLine.sendall(packed(len(bytAll)) + bytAll)


def _listen(intPort: int, fncDo) -> None:
    """Answers everybody at a port, one after the other."""
    sckDoor = socket.create_server(("127.0.0.1", intPort))

    def run() -> None:
        """Until the end."""
        while True:
            fncDo(sckDoor.accept()[0])

    threading.Thread(target=run, daemon=True).start()


def main() -> int:
    """Starts like a real one."""
    dicSet = dict(
        strLine.split("=", 1) for strLine in Path("server.properties").read_text("utf-8").splitlines() if "=" in strLine
    )
    print("Words:", *sys.argv[1:], flush=True)
    if Path("trouble").exists():
        _say("It cannot start")
        return 3
    if Path("stubborn").exists():
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _listen(int(dicSet["server-port"]), _status)
    time.sleep(0.2)
    _say('Done (0.2s)! For help, type "help"')
    for strLine in sys.stdin:
        if Path("stubborn").exists() and strLine.strip() == "stop":
            continue
        _do(strLine)
    while True:
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
