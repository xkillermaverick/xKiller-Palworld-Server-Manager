"""Sends commands to a server on this computer, in the way its game takes them. Each is written from its description:

source      developer.valvesoftware.com/wiki/Source_RCON_Protocol. Minecraft, ARK and many others use the same
goldsrc     the older one over UDP, with a number that has to be asked for first
quake       one packet with the password in it
telnet      lines of text after a password: 7 Days to Die, Unturned
battleye    battleye.com/downloads/BERConProtocol.txt: DayZ, Arma
rust        JSON over a WebSocket
reclaimer, opence, dewrito   the servers of Halo that people run today, over a WebSocket
console     typed into the server itself. The old servers of Halo take commands this way too
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import socket
import struct
import zlib
from collections.abc import Callable
from urllib.parse import quote

from .. import rcon
from .asking import Now, ask, clean, line, read_halos
from .catalog import Game

_LOCAL = "127.0.0.1"
_ALL = b"\xff\xff\xff\xff"
_WAIT = 8.0
_LONGEST = 4000
WRONG = "The password is not right."
HALO = {
    # Name: address, way of speaking, and the word a command stands under.
    "reclaimer": ("/", "reclaimer-rcon", "command"),
    "opence": ("/ws", "opence-rcon-1", "line"),
}
# These hear only what is typed into their own console.
TYPED = frozenset(("console", "sapp", "h2admin"))


class TalkError(RuntimeError):
    """The command did not get through, in words the user can read."""


def one_line(strText: str) -> str:
    """A sentence without anything that could end it early, so that it can never become a second command."""
    strPlain = "".join(strOne for strOne in clean(strText, 1000) if strOne not in ';"\\`${}|&<>')
    return strPlain.strip()[:300]


def _parts(sckLine: socket.socket, intSkip: int) -> str:
    """An answer that may come in several packets, with nothing to mark the last one."""
    lstAll: list[bytes] = []
    with contextlib.suppress(TimeoutError):
        for _intPart in range(40):
            lstAll.append(sckLine.recv(65536)[intSkip:].rstrip(b"\0"))
            sckLine.settimeout(0.3)
    return b"".join(lstAll).decode("utf-8", "replace")


def _gold(intPort: int, strPassword: str, strCommand: str) -> str:
    """Half-Life and its relatives."""
    with line(intPort, 3) as sckLine:
        strNumber = ask(sckLine, _ALL + b"challenge rcon\n")[4:].decode("ascii", "replace").strip("\0\n ").split(" ")[-1]
        sckLine.send(_ALL + f'rcon {strNumber} "{strPassword}" {strCommand}\n'.encode())
        return _parts(sckLine, 5)


def _quake(intPort: int, strPassword: str, strCommand: str) -> str:
    """Games made with the engines of id. "print" and a line end come first."""
    with line(intPort, 3) as sckLine:
        sckLine.send(_ALL + f"rcon {strPassword} {strCommand}".encode())
        return _parts(sckLine, 10)


def _telnet(intPort: int, strPassword: str, strCommand: str) -> str:
    """Lines of text. It asks for the password first."""
    with socket.create_connection((_LOCAL, intPort), timeout=_WAIT) as sckLine:

        def hear(dblFirst: float) -> str:
            """Reads until nothing more comes for a moment."""
            sckLine.settimeout(dblFirst)
            bytAll = b""
            with contextlib.suppress(TimeoutError):
                while bytPart := sckLine.recv(8192):
                    bytAll += bytPart
                    sckLine.settimeout(0.3)
            return bytAll.decode("utf-8", "replace")

        hear(2)
        sckLine.sendall(f"{strPassword}\r\n".encode())
        if re.search(r"incorrect|invalid password", hear(2), re.IGNORECASE):
            raise TalkError(WRONG)
        sckLine.sendall(f"{strCommand}\r\n".encode())
        return hear(3)


def _battle_packet(intKind: int, bytMore: bytes) -> bytes:
    """Two letters, the sum of what follows, 255, and then the kind and what belongs to it."""
    bytIs = bytes([255, intKind]) + bytMore
    return b"BE" + struct.pack("<I", zlib.crc32(bytIs)) + bytIs


def _battleye(intPort: int, strPassword: str, strCommand: str) -> str:
    """DayZ and Arma."""
    with line(intPort, _WAIT) as sckLine:
        bytIs = ask(sckLine, _battle_packet(0, strPassword.encode("ascii", "replace")))
        if len(bytIs) < 9 or bytIs[7] != 0:
            raise TalkError("The server refused that.")
        if bytIs[8] != 1:
            raise TalkError(WRONG)
        sckLine.send(_battle_packet(1, b"\0" + strCommand.encode()))
        dicParts: dict[int, bytes] = {}
        while True:
            bytIs = sckLine.recv(65536)
            if len(bytIs) < 9:
                continue
            if bytIs[7] == 2:
                # News from the game. It wants to hear that they arrived.
                sckLine.send(_battle_packet(2, bytIs[8:9]))
            elif bytIs[7] == 1:
                blnParts = len(bytIs) > 11 and bytIs[9] == 0
                dicParts[bytIs[11] if blnParts else 0] = bytIs[12:] if blnParts else bytIs[9:]
                if not blnParts or len(dicParts) >= bytIs[10]:
                    return b"".join(bytPart for _intAt, bytPart in sorted(dicParts.items())).decode("utf-8", "replace")


async def _web(strTalk: str, intPort: int, strPassword: str, *tupCommands: str) -> list[dict]:
    """Rust and the newer servers of Halo, over a WebSocket. Only those of Halo take several commands, and tell data."""
    # Loaded only now, because nobody else needs it at the start.
    import aiohttp

    strPath, strWay, strKey = HALO.get(strTalk, ("/", "dew-rcon", ""))
    if strTalk == "rust":
        strPath = f"/{quote(strPassword, safe='')}"
    async with (
        aiohttp.ClientSession(trust_env=False) as objSession,
        objSession.ws_connect(
            f"ws://{_LOCAL}:{intPort}{strPath}", protocols=() if strTalk == "rust" else (strWay,), max_msg_size=4_000_000
        ) as objLine,
    ):

        async def hear() -> str:
            """One whole message. Nothing when it hung up."""
            objSaid = await objLine.receive()
            return str(objSaid.data) if objSaid.type is aiohttp.WSMsgType.TEXT else ""

        async def until(fncIs: Callable[[dict], bool]) -> dict:
            """Skips what the server tells by itself."""
            for _intSkip in range(2000):
                if not (strSaid := await hear()):
                    raise TalkError(WRONG)
                with contextlib.suppress(ValueError):
                    dicSaid = json.loads(strSaid)
                    if isinstance(dicSaid, dict) and fncIs(dicSaid):
                        return dicSaid
            raise TalkError("The server did not answer the command.")

        if strTalk == "rust":
            await objLine.send_json({"Identifier": 7, "Message": tupCommands[0], "Name": "xKiller Outpost"})
            return [{"text": (await until(lambda dicOne: dicOne.get("Identifier") == 7)).get("Message", "")}]
        if strTalk == "dewrito":
            await objLine.send_str(strPassword)
            if await hear() != "accept":
                raise TalkError(WRONG)
            await objLine.send_str(tupCommands[0])
            return [{"text": await hear()}]
        await objLine.send_json({"type": "auth", "password": strPassword, "by": "xKiller Outpost"})
        if (await until(lambda dicOne: dicOne.get("type") == "auth")).get("ok") is not True:
            raise TalkError(WRONG)
        lstSaid = []
        for intId, strCommand in enumerate(tupCommands, 1):
            await objLine.send_json({"type": "command", "id": intId, strKey: strCommand})
            dicSaid = await until(lambda dicOne, intId=intId: dicOne.get("type") == "reply" and dicOne.get("id") == intId)
            strText = str(dicSaid.get("text") or "\n".join(str(varOne) for varOne in dicSaid.get("lines") or ()))
            if dicSaid.get("ok") is not True:
                raise TalkError(clean(strText, 300) or "The server refused that.")
            lstSaid.append({"text": strText, "data": dicSaid.get("data")})
        return lstSaid


def _ask_web(strTalk: str, intPort: int, strPassword: str, *tupCommands: str) -> list[dict]:
    """Waits for the answers, but not for ever."""
    try:
        return asyncio.run(asyncio.wait_for(_web(strTalk, intPort, strPassword, *tupCommands), _WAIT))
    except ImportError as excError:
        raise TalkError(str(excError)) from excError
    except Exception as excError:
        if isinstance(excError, TalkError | OSError):
            raise
        # aiohttp has errors of its own, and its import is not at the top.
        raise ConnectionError(str(excError)) from excError


def _over_web(strTalk: str) -> Callable[[int, str, str], str]:
    """The same as the other ways, but for one that speaks over the web."""
    return lambda intPort, strPassword, strCommand: str(_ask_web(strTalk, intPort, strPassword, strCommand)[0]["text"])


def who(strTalk: str, intPort: int, strPassword: str) -> Now | None:
    """Who plays on one of the newer servers of Halo, which tell it only to somebody with the password."""
    lstAsk = ["sv_status --json", "sv_players --json"] if strTalk == "opence" else ["status", "players"]
    try:
        lstSaid = _ask_web(strTalk, intPort, strPassword, *lstAsk)
        dicNow, varWho = (json.loads(dicOne["text"]) if strTalk == "opence" else dicOne["data"] for dicOne in lstSaid)
        return read_halos(dicNow if isinstance(dicNow, dict) else {}, varWho)
    except (TalkError, OSError, ValueError):
        return None


def has(strTalk: str, intPort: int, strPassword: str) -> tuple[list[str], list[str]]:
    """The maps and the game types one of the newer servers of Halo has right now, named the way it wants them."""
    if strTalk not in HALO:
        return [], []
    try:
        lstSaid = _ask_web(
            strTalk, intPort, strPassword, *(("sv_maps", "sv_gametypes") if strTalk == "opence" else ("maps", "modes"))
        )
    except (TalkError, OSError):
        return [], []
    lstAll = []
    for dicSaid in lstSaid:
        dicData = dicSaid["data"] if isinstance(dicSaid.get("data"), dict) else {}
        lstNames = [str(dicOne.get("reference") or dicOne.get("name") or "") for dicOne in dicData.get("entries") or ()]
        if strTalk == "opence":
            # A list for people. The name is the first word of each line.
            lstNames = [re.split(r"[\s,]", strLine.strip())[0] for strLine in str(dicSaid["text"]).splitlines()]
        lstAll.append([strName for strName in map(clean, lstNames) if strName and not strName.endswith(":")][:3000])
    return lstAll[0], lstAll[1]


_WAYS: dict[str, Callable[[int, str, str], str]] = {
    "source": lambda intPort, strPassword, strCommand: rcon.run(intPort, strPassword, strCommand),
    "goldsrc": _gold,
    "quake": _quake,
    "telnet": _telnet,
    "battleye": _battleye,
    **{strTalk: _over_web(strTalk) for strTalk in ("rust", "dewrito", *HALO)},
}


def tell(
    objGame: Game, intPort: int, strPassword: str, strCommand: str, fncType: Callable[[str], bool] = lambda _strLine: False
) -> str:
    """Sends a command as it is typed, and gives what the server answered. ``fncType`` types into the server itself."""
    strTalk = objGame.talk
    strCommand = "".join(strOne for strOne in strCommand if ord(strOne) >= 32).strip()
    if not strCommand:
        raise TalkError("Type a command first.")
    if strTalk in TYPED:
        if not fncType(strCommand):
            raise TalkError("It only listens when this app started it. Restart it once.")
        return ""
    try:
        strSaid = _WAYS[strTalk](intPort, strPassword, strCommand)
    except rcon.RconError as excError:
        raise TalkError(str(excError)) from excError
    except OSError as excError:
        raise TalkError(f"Nobody answers on port {intPort}. Does the server run with commands turned on?") from excError
    if re.search(r"bad rcon(_password)?", strSaid, re.IGNORECASE):
        raise TalkError(WRONG)
    # Some games repeat it when they are asked for it.
    return (strSaid.replace(strPassword, "***") if strPassword else strSaid).strip()[:_LONGEST]
