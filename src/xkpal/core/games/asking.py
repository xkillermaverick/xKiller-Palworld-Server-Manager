"""Asks a server who plays, in the way its game answers: Steam's question, Minecraft's two, Quake's, or those of Halo.

A game can answer anything, so every step looks whether there is still something to read. Only this computer is asked.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import re
import socket
import struct
import unicodedata
from dataclasses import dataclass, field

from .catalog import Game

_LOCAL = "127.0.0.1"
_ALL = b"\xff\xff\xff\xff"
_WAIT = 2.5
_BEDROCK = frozenset(("minecraft-bedrock", "endstone", "levilamina", "nukkit", "pocketmine-mp"))
_MOST = 200  # Names. No server here has more players.
# The teams of Halo in their order.
TEAMS = ("Red", "Blue", "Green", "Orange", "Purple", "Gold", "Brown", "Pink")
_PAINT = re.compile(r"\^[0-9a-zA-Z]|§.")


class NoAnswer(RuntimeError):
    """It said something else, or ended too early."""


@dataclass(slots=True)
class Player:
    """Somebody who plays, with what the game tells about them. Nothing means that it does not."""

    strName: str = ""
    intPoints: int | None = None
    intPing: int | None = None
    strTeam: str = ""
    # The rank the game itself shows, which is not ours. 0: it shows none.
    intGameRank: int = 0


@dataclass(slots=True)
class Now:
    """How a game is right now."""

    strTitle: str = ""
    strMap: str = ""
    intPlayers: int = 0
    intMost: int = 0
    strVersion: str = ""
    # As far as the game tells them.
    lstHere: list[Player] = field(default_factory=list)

    @property
    def lstNames(self) -> list[str]:
        """Only their names."""
        return [objOne.strName for objOne in self.lstHere]


def whole(strIs: str) -> int | None:
    """A whole number in a text, or nothing."""
    return int(strIs) if re.fullmatch(r"-?\d{1,9}", strIs.strip()) else None


def clean(strText: str, intMost: int = 80) -> str:
    """A name without signs nobody sees. Some of them have been used to crash games."""
    strPlain = "".join(
        strOne for strOne in strText if unicodedata.category(strOne) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
    )
    return strPlain.strip()[:intMost]


class _Reader:
    """Reads an answer piece by piece."""

    def __init__(self, bytAll: bytes) -> None:
        """Starts at the beginning."""
        self._bytLeft = bytAll

    def take(self, intMany: int) -> bytes:
        """The next bytes."""
        if intMany < 0 or len(self._bytLeft) < intMany:
            raise NoAnswer("cut off")
        bytPart, self._bytLeft = self._bytLeft[:intMany], self._bytLeft[intMany:]
        return bytPart

    def one(self) -> int:
        """The next byte as a number."""
        return self.take(1)[0]

    def text(self) -> str:
        """The next text, which ends with a zero."""
        bytPart, bytZero, self._bytLeft = self._bytLeft.partition(b"\0")
        if not bytZero:
            raise NoAnswer("cut off")
        return clean(bytPart.decode("utf-8", "replace"))

    def number(self) -> int:
        """A number the way Minecraft writes it: seven bits in each byte."""
        intIs = 0
        for intAt in range(5):
            intByte = self.one()
            intIs |= (intByte & 127) << (7 * intAt)
            if intByte < 128:
                return intIs
        raise NoAnswer("too long")

    @property
    def empty(self) -> bool:
        """Says if nothing is left."""
        return not self._bytLeft


def ask(sckLine: socket.socket, bytWhat: bytes) -> bytes:
    """Sends a question and gives the answer."""
    sckLine.send(bytWhat)
    return sckLine.recv(65536)


def line(intPort: int, dblWait: float = _WAIT) -> socket.socket:
    """A line to a port of this computer."""
    sckLine = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sckLine.settimeout(dblWait)
    sckLine.connect((_LOCAL, intPort))
    return sckLine


def _steam(intPort: int) -> Now:
    """Steam's question, which most games answer."""
    bytWhat = _ALL + b"TSource Engine Query\0"
    with line(intPort) as sckLine:
        bytIs = ask(sckLine, bytWhat)
        if len(bytIs) == 9 and bytIs[4:5] == b"A":
            # It wants a number back first.
            bytIs = ask(sckLine, bytWhat + bytIs[5:])
        objNow = read_steam(bytIs)
        if objNow.intPlayers:
            # Some do not tell names.
            with contextlib.suppress(OSError, NoAnswer):
                bytIs = ask(sckLine, _ALL + b"U" + _ALL)
                if len(bytIs) == 9 and bytIs[4:5] == b"A":
                    bytIs = ask(sckLine, _ALL + b"U" + bytIs[5:])
                objNow.lstHere = read_names(bytIs)
    return objNow


def read_steam(bytIs: bytes) -> Now:
    """The answer to who it is: name, map, folder, game, number, players, most, bots, kind, system, lock, guard, version."""
    objIs = _Reader(bytIs)
    if objIs.take(5)[4:] != b"I":
        raise NoAnswer("another answer")
    objIs.one()
    strTitle, strMap = objIs.text(), objIs.text()
    objIs.text(), objIs.text(), objIs.take(2)
    intPlayers, intMost = objIs.one(), objIs.one()
    objIs.take(5)
    return Now(strTitle, strMap, intPlayers, intMost, "" if objIs.empty else objIs.text())


def read_names(bytIs: bytes) -> list[Player]:
    """The answer to who plays: a number, the name, points and time for each.

    Many games that have no points send 0 for everybody, which is the same as telling none.
    """
    objIs = _Reader(bytIs)
    if objIs.take(5)[4:] != b"D":
        raise NoAnswer("another answer")
    lstHere: list[Player] = []
    for _intOne in range(objIs.one()):
        if objIs.empty or len(lstHere) >= _MOST:
            break
        objIs.one()
        strName = objIs.text()
        (intPoints, _dblSince) = struct.unpack("<if", objIs.take(8))
        if strName:
            lstHere.append(Player(strName, intPoints))
    return lstHere


def _quake(intPort: int) -> Now:
    """Games made with the engines of id: one line with names and values, and then one for each player."""
    with line(intPort) as sckLine:
        return read_quake(ask(sckLine, _ALL + b"getstatus"))


def read_quake(bytIs: bytes) -> Now:
    """Their answer."""
    if not bytIs.startswith(_ALL + b"statusResponse"):
        raise NoAnswer("another answer")
    lstLines = bytIs[4:].decode("utf-8", "replace").split("\n")
    lstPairs = lstLines[1].split("\\")[1:] if len(lstLines) > 1 else []
    dicIs = {
        strKey.casefold(): clean(_PAINT.sub("", strIs)) for strKey, strIs in zip(lstPairs[::2], lstPairs[1::2], strict=False)
    }
    lstHere = []
    for strOne in lstLines[2:]:
        # Points, ping, and the name between quotation marks.
        strNumbers, strMark, strName = strOne.partition('"')
        if strMark:
            lstNumbers = [whole(strIs) for strIs in [*strNumbers.split(), "", ""][:2]]
            lstHere.append(Player(clean(_PAINT.sub("", strName.rstrip().rstrip('"'))), *lstNumbers))
    strMost, strVersion = dicIs.get("sv_maxclients", ""), dicIs.get("shortversion") or dicIs.get("version", "")
    intMost = int(strMost) if strMost.isdecimal() else 0
    return Now(dicIs.get("sv_hostname", ""), dicIs.get("mapname", ""), len(lstHere), intMost, strVersion, lstHere[:_MOST])


def _packed(intIs: int) -> bytes:
    """A number the way Minecraft writes it."""
    intLeft, bytOut = intIs & 0xFFFFFFFF, b""
    while intLeft > 127:
        bytOut += bytes([intLeft & 127 | 128])
        intLeft >>= 7
    return bytOut + bytes([intLeft])


def _java(intPort: int) -> Now:
    """Minecraft's list of servers asks this way. It names at most twelve of the players."""
    bytHost = _LOCAL.encode()
    bytHello = b"\0" + _packed(-1) + _packed(len(bytHost)) + bytHost + struct.pack(">H", intPort) + b"\1"
    with socket.create_connection((_LOCAL, intPort), timeout=_WAIT) as sckLine, sckLine.makefile("rb") as filIn:
        sckLine.sendall(_packed(len(bytHello)) + bytHello + b"\1\0")
        intLong = 0
        for intAt in range(5):
            bytOne = filIn.read(1)
            if not bytOne:
                raise NoAnswer("cut off")
            intLong |= (bytOne[0] & 127) << (7 * intAt)
            if bytOne[0] < 128:
                break
        if not 2 < intLong < 1_000_000:
            raise NoAnswer("another answer")
        return read_java(filIn.read(intLong))


def read_java(bytIs: bytes) -> Now:
    """Its answer, which is JSON."""
    objIs = _Reader(bytIs)
    objIs.number()
    dicIs = json.loads(objIs.take(objIs.number()))
    dicPlayers, varText = dicIs.get("players") or {}, dicIs.get("description")
    strTitle = str(varText.get("text", "")) if isinstance(varText, dict) else str(varText or "")
    lstNames = [clean(str(dicOne.get("name", ""))) for dicOne in dicPlayers.get("sample") or ()]
    return Now(
        clean(_PAINT.sub("", strTitle)),
        "",
        int(dicPlayers.get("online") or 0),
        int(dicPlayers.get("max") or 0),
        clean(str((dicIs.get("version") or {}).get("name", ""))),
        [Player(strOne) for strOne in lstNames if strOne][:_MOST],
    )


def _bedrock(intPort: int) -> Now:
    """Minecraft for phones and consoles."""
    bytMagic = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
    with line(intPort) as sckLine:
        bytIs = ask(sckLine, b"\1" + bytes(7) + b"\1" + bytMagic + bytes(7) + b"\2")
    lstIs = bytIs[35:].decode("utf-8", "replace").split(";") if bytIs[:1] == b"\x1c" else []
    if len(lstIs) < 6:
        raise NoAnswer("another answer")
    return Now(clean(_PAINT.sub("", lstIs[1])), "", int(lstIs[4]), int(lstIs[5]), clean(lstIs[3]))


def _halo(intPort: int) -> Now:
    """Halo 1 answers the question that every list of servers of its time asked."""
    with line(intPort) as sckLine:
        bytIs = ask(sckLine, b"\\query")
        sckLine.settimeout(0.25)
        with contextlib.suppress(OSError):
            # In several parts when many play. The last one says "final".
            while len(bytIs) < 16000 and not bytIs.endswith(b"\\final\\"):
                bytIs += sckLine.recv(65536)
    return read_halo(bytIs)


def _points(strIs: str) -> int | None:
    """Points, or the seconds somebody held the ball or the hill, which it writes as 1:23."""
    mchTime = re.fullmatch(r"(\d{1,4}):(\d\d)", strIs.strip())
    return int(mchTime[1]) * 60 + int(mchTime[2]) if mchTime else whole(strIs)


def read_halo(bytIs: bytes) -> Now:
    """Its answer: names and values, all between strokes."""
    lstIs = bytIs.decode("latin-1").split("\\")[1:]
    dicIs = {strKey.casefold(): strIs for strKey, strIs in zip(lstIs[::2], lstIs[1::2], strict=False)}
    if "hostname" not in dicIs:
        raise NoAnswer("another answer")
    # Everybody has a team in the answer, also when nobody plays in teams.
    dicTeams = {"0": "Red", "1": "Blue"} if dicIs.get("teamplay", "0") not in ("", "0") else {}
    lstHere = [
        Player(
            clean(dicIs[f"player_{intWho}"]),
            _points(dicIs.get(f"score_{intWho}", "")),
            whole(dicIs.get(f"ping_{intWho}", "")),
            dicTeams.get(dicIs.get(f"team_{intWho}", ""), ""),
        )
        for intWho in range(64)
        if f"player_{intWho}" in dicIs
    ]
    strPlayers, strMost = dicIs.get("numplayers", ""), dicIs.get("maxplayers", "")
    return Now(
        clean(dicIs["hostname"]),
        clean(dicIs.get("mapname", "")),
        int(strPlayers) if strPlayers.isdecimal() else len(lstHere),
        int(strMost) if strMost.isdecimal() else 0,
        clean(dicIs.get("gamever", "")),
        lstHere,
    )


def _team(varIs: object, blnTeams: bool) -> str:
    """The name of a team, out of its name or its number. Nothing when nobody plays in teams."""
    if not blnTeams or isinstance(varIs, bool) or varIs is None:
        return ""
    strIs = str(varIs).strip()
    if strIs.isdecimal():
        return TEAMS[int(strIs)] if int(strIs) < len(TEAMS) else ""
    return clean(strIs, 20).capitalize()


def _count(varIs: object) -> int | None:
    """A whole number out of JSON, or nothing."""
    return int(varIs) if isinstance(varIs, int | float) and not isinstance(varIs, bool) and abs(varIs) < 1e9 else None


def read_halos(dicNow: dict, varWho: object) -> Now:
    """What the newer servers of Halo tell in JSON: the game in ``dicNow``, and the players in a list or beside others."""
    varAll = varWho.get("players") if isinstance(varWho, dict) else varWho
    lstAll = [dicOne for dicOne in varAll if isinstance(dicOne, dict)][:_MOST] if isinstance(varAll, list) else []
    # Halo Online names a team for everybody, and the points of the teams only when there are some.
    blnTeams = "teamScores" in dicNow if "eldewritoVersion" in dicNow else dicNow.get("teams") is not False
    lstHere = [
        Player(
            strName,
            _count(dicOne.get("score")),
            _count(dicOne.get("ping")),
            _team(dicOne.get("team"), blnTeams),
        )
        for dicOne in lstAll
        if (strName := clean(str(dicOne.get("name") or "")))
    ]
    strMap, strType = (
        clean(str(dicNow.get(strKey) or "")) for strKey in ("map", "variant" if "variant" in dicNow else "mode")
    )
    return Now(
        clean(str(dicNow.get("name") or "")),
        strMap if strType in ("", "none") else f"{strMap}, {strType}",
        max(len(lstHere), _count(dicNow.get("numPlayers")) or _count(dicNow.get("players")) or 0),
        _count(dicNow.get("maxPlayers")) or _count(dicNow.get("max_players")) or 0,
        clean(str(dicNow.get("eldewritoVersion") or dicNow.get("build") or dicNow.get("version") or "")),
        lstHere,
    )


def _dewrito(intPort: int) -> Now:
    """Halo Online has a page with everything, which anybody may open."""
    objLine = http.client.HTTPConnection(_LOCAL, intPort, timeout=_WAIT)
    with contextlib.closing(objLine):
        objLine.request("GET", "/")
        dicIs = json.loads(objLine.getresponse().read(1_000_000))
    if not isinstance(dicIs, dict) or "eldewritoVersion" not in dicIs:
        raise NoAnswer("another answer")
    return read_halos(dicIs, dicIs)


def look(objGame: Game, intPort: int) -> Now | None:
    """Who plays. Nothing when it does not answer: it still starts, or its game does not tell."""
    if not intPort:
        return None
    strTalk = objGame.text("talk")
    fncAsk = (
        _java
        if objGame.strId in ("minecraft-java", "mohist", "ketting")
        else _bedrock
        if objGame.strId in _BEDROCK
        else _quake
        if strTalk == "quake"
        else _halo
        if strTalk == "sapp"
        else _dewrito
        if strTalk == "dewrito"
        else _steam
    )
    try:
        return fncAsk(intPort)
    except (OSError, ValueError, LookupError, AttributeError, TypeError, NoAnswer, http.client.HTTPException):
        return None
