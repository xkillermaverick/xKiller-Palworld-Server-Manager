"""What a server of Halo plays: its maps with their game types, in the file or the settings where each server wants them.

SAPP          sapp/mapcycle.txt: bloodgulch:ctf:0:16, with the fewest and the most players
without SAPP  init.txt: sv_mapcycle_add bloodgulch "ctf", and sv_mapcycle_begin behind them
Halo 2        a playlist .hpl with a part [Match] for each. What else stands in it, like game types of one's own, stays
Halo 2 Recomp server.ini, a part [playlist]: 1=Team Slayer | Lockout. Rules behind that stay
Reclaimer     a playlist, JSON. Players vote. What this app does not know of a game stays, and so do missions
OpenCE        one setting: bloodgulch:ctf, sidewinder:team_slayer
Halo Online   voting.json: each game type with its maps. Players vote
Halo 4        two settings: the maps, and the game type of each

Each is written from its description, and the same as in xKiller Command.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..files import write_atomic
from ..paths import asset
from . import sheets, talking

if TYPE_CHECKING:
    from .server import GameServer

MOST = 100
_LARGEST = 2_000_000
_MANY = 16
# The server, and the part of halo.json with its names.
_BOOKS = {
    "halo-pc": "one",
    "halo-ce": "one",
    "halo-2": "two",
    "halo-2-lan": "two",
    "halo-2-recomp": "recomp",
    "halo3-project-reclaimer": "reclaimer",
    "halo-opence": "opence",
    "halo-online": "dewrito",
    "halo-4": "lumen",
}
# The setting that names the file, and the file when there is none yet.
_FILES = {
    "two": ("server_playlist", "outpost.hpl"),
    "reclaimer": ("playlist", "playlists/outpost.playlist.json"),
    "dewrito": ("Server.VotingJsonPath", "mods/server/voting.json"),
}
# What tells a server that runs to take the new order.
_TAKE = {"reclaimer": "reload", "opence": "sv_reload", "dewrito": "Server.ReloadVotingJson"}
# What may stand in a name, so that it never becomes a second setting or leads to another folder.
_GOOD = {
    "reclaimer": (re.compile(r"(?!.*\.\.)[^\x00-\x1f\"\\;\[\]=]{1,200}"),) * 2,
    "opence": (
        re.compile(r"(?!.*\.\.)[^\x00-\x1f:\",;\[\]=#]{1,200}"),
        re.compile(r"[\w.\-]{1,60}(?:\+\w{1,40}=[\w.\-]{1,40}){0,48}", re.ASCII),
    ),
    "": (re.compile(r"(?!.*\.\.)[^\x00-\x1f:\"\\/;\[\]=,]{1,64}"),) * 2,
}
_ADDS = re.compile(r'\s*sv_mapcycle_add\s+(?:"([^"]+)"|(\S+))\s+(?:"([^"]+)"|(\S.*?))\s*', re.IGNORECASE)
_SIZES = re.compile(r"\s*(\d{1,3})\s*(?:-\s*(\d{1,3}))?\s*")
# Files beside the maps that nobody can play.
_SHARED = frozenset(("bitmaps", "sounds", "loc", "ui", "shared", "single_player_shared", "mainmenu"))
# A server with a playlist must not name one map as well.
_ONE_MAP = re.compile(r"\s*(map|game|variant|base_map)\s*=")


class RoundsError(RuntimeError):
    """Why an order was not read or not kept, in words the user can read."""


@dataclass(frozen=True)
class Round:
    """One game: a map, its game type, and for how many players it is. 0 stands for any number."""

    strMap: str
    strKind: str
    intLow: int = 0
    intHigh: int = 0


@cache
def _book() -> dict[str, Any]:
    """The names of the maps and game types that come with each Halo."""
    dicAll = json.loads(asset("halo.json").read_text(encoding="utf-8"))
    return dicAll | {"recomp": dicAll["two"]}


def possible(strGame: str) -> bool:
    """Has this game an order of maps the app can write?"""
    return strGame in _BOOKS


def _number(varIs: object) -> int:
    """A whole number, or 0."""
    strIs = str(varIs or "").strip()
    return int(strIs) if strIs.isdecimal() else 0


def _plain(strText: str) -> list[str]:
    """The lines of a file, whatever ends them."""
    return strText.replace("\r\n", "\n").split("\n")


def _cut(lstLines: list[str]) -> list[str]:
    """Without the empty lines at the end."""
    while lstLines and not lstLines[-1].strip():
        lstLines.pop()
    return lstLines


def _is(strLine: str, *tupWords: str) -> bool:
    """Is this line one of these commands?"""
    return strLine.strip().casefold() in tupWords


# Halo 1


def _read_cycle(strText: str) -> Iterator[Round]:
    """The order of SAPP."""
    for strLine in _plain(strText):
        lstParts = [strPart.strip() for strPart in strLine.split(":")]
        if len(lstParts) > 1 and lstParts[0] and lstParts[1]:
            intHigh = _number(lstParts[3]) if len(lstParts) > 3 else 0
            yield Round(lstParts[0], lstParts[1], _number(lstParts[2]) if len(lstParts) > 2 else 0, intHigh % _MANY)


def _write_cycle(lstRounds: Sequence[Round], _strOld: str) -> str:
    """And back."""
    return "".join(
        f"{objRound.strMap}:{objRound.strKind}:{objRound.intLow}:{objRound.intHigh or _MANY}\r\n" for objRound in lstRounds
    )


def _read_lines(strText: str) -> Iterator[Round]:
    """The order of Halo itself."""
    for strLine in _plain(strText):
        if mchLine := _ADDS.fullmatch(strLine):
            yield Round(mchLine[1] or mchLine[2], mchLine[3] or mchLine[4])


def _write_lines(lstRounds: Sequence[Round], strOld: str) -> str:
    """Only these lines change, and they stay where they were."""
    lstLines = _plain(strOld)
    lstOurs = [bool(_ADDS.fullmatch(strLine)) or _is(strLine, "sv_mapcycle_begin") for strLine in lstLines]
    intAt = lstOurs.index(True) if True in lstOurs else len(lstLines)
    lstKept = _cut([strLine for strLine, blnOurs in zip(lstLines, lstOurs, strict=True) if not blnOurs])
    if lstRounds:
        lstNew = [f'sv_mapcycle_add {objRound.strMap} "{objRound.strKind}"' for objRound in lstRounds]
        lstKept[intAt:intAt] = [*lstNew, "sv_mapcycle_begin"]
    return "\r\n".join([*lstKept, ""])


def _begun(strOld: str) -> str:
    """init.txt with the start of SAPP and of its order at the end, in place of Halo's own."""
    tupOurs = ("load", "mapcycle_begin", "sv_mapcycle_begin")
    lstHas = [strLine.strip().casefold() for strLine in _plain(strOld) if _is(strLine, *tupOurs)]
    if lstHas == ["load", "mapcycle_begin"]:
        return strOld
    return "\r\n".join([*_cut([strLine for strLine in _plain(strOld) if not _is(strLine, *tupOurs)]), *tupOurs[:2], ""])


# Halo 2


def _parts(strText: str) -> Iterator[tuple[str, list[str]]]:
    """The parts of a playlist, each with its lines. What stands above the first one has no name."""
    strPart, lstLines = "", list[str]()
    for strLine in _plain(strText):
        strBare = strLine.partition(";")[0].strip()
        if strBare.startswith("[") and strBare.endswith("]"):
            yield strPart, lstLines
            strPart, lstLines = strBare[1:-1].strip().casefold(), [strLine]
        else:
            lstLines.append(strLine)
    yield strPart, lstLines


def _match(lstLines: Sequence[str]) -> tuple[Round, str]:
    """One game of a playlist, and how often it comes."""
    dicIs = dict[str, str]()
    for strLine in lstLines:
        strName, strSign, strIs = strLine.partition(";")[0].partition("=")
        if strSign:
            dicIs[" ".join(strName.replace("_", " ").split()).casefold()] = strIs.strip()
    strKind = dicIs.get("variant") or dicIs.get("base variant", "")
    intLow, intHigh = _number(dicIs.get("minimum players")), _number(dicIs.get("maximum players"))
    return Round(dicIs.get("map", ""), strKind, min(intLow, _MANY), intHigh % _MANY), dicIs.get("weight", "")


def _read_playlist(strText: str) -> Iterator[Round]:
    """The games of a playlist."""
    return (_match(lstLines)[0] for strPart, lstLines in _parts(strText) if strPart == "match")


def _write_playlist(lstRounds: Sequence[Round], strOld: str) -> str:
    """And back. Everything that is no game stays as it was."""
    lstLines, dicOften = list[str](), dict[tuple[str, str], str]()
    for strPart, lstPart in _parts(strOld):
        if strPart == "match":
            objOld, strOften = _match(lstPart)
            dicOften[objOld.strMap.casefold(), objOld.strKind.casefold()] = strOften
        else:
            lstLines += lstPart
    if not any(strPart == "playlist" for strPart, _lstPart in _parts(strOld)):
        lstLines = ["[Playlist]", "", *lstLines]
    _cut(lstLines)
    for objRound in lstRounds:
        strOften = dicOften.get((objRound.strMap.casefold(), objRound.strKind.casefold()), "")
        lstLines += ["", "[Match]", f"Variant = {objRound.strKind}", f"Map = {objRound.strMap}"]
        lstLines += [f"Weight = {strOften}"] if strOften else []
        lstLines += [f"Minimum Players = {objRound.intLow}"] if objRound.intLow else []
        lstLines += [f"Maximum Players = {objRound.intHigh}"] if objRound.intHigh else []
    return "\r\n".join([*lstLines, ""])


def _recomp(strText: str) -> Iterator[tuple[Round, str]]:
    """The games of Halo 2 Recomp, each with the rules behind it."""
    for strPart, lstLines in _parts(strText) if strText else ():
        for strLine in lstLines if strPart == "playlist" else ():
            strNumber, _strSign, strIs = strLine.partition(";")[0].partition("=")
            lstParts = [strOne.strip() for strOne in strIs.split("|")]
            if strNumber.strip().isdecimal() and len(lstParts) > 1 and all(lstParts[:2]):
                yield Round(lstParts[1], lstParts[0]), "".join(f" | {strOne}" for strOne in lstParts[2:])


def _read_recomp(strText: str) -> Iterator[Round]:
    """The games without those rules."""
    return (objRound for objRound, _strRules in _recomp(strText))


def _write_recomp(lstRounds: Sequence[Round], strOld: str) -> str:
    """And back. The part keeps its place in the file."""
    dicRules = {
        (objRound.strMap.casefold(), objRound.strKind.casefold()): strRules for objRound, strRules in _recomp(strOld)
    }
    lstNew = ["[playlist]"]
    for intAt, objRound in enumerate(lstRounds, 1):
        strRules = dicRules.get((objRound.strMap.casefold(), objRound.strKind.casefold()), "")
        lstNew.append(f"{intAt}={objRound.strKind} | {objRound.strMap}{strRules}")
    lstLines, blnDone = list[str](), False
    for strPart, lstPart in _parts(strOld):
        if strPart != "playlist":
            lstLines += lstPart
        elif not blnDone:
            lstLines, blnDone = [*lstLines, *lstNew, ""], True
    return "\r\n".join([*_cut(lstLines), *([] if blnDone else ["", *lstNew]), ""])


# The newer ones


def _top(strText: str) -> dict[str, Any]:
    """What stands in a file with JSON."""
    try:
        varTop = json.loads(strText) if strText.strip() else {}
    except (ValueError, RecursionError) as excError:
        raise RoundsError("Its file with the maps cannot be read.") from excError
    if not isinstance(varTop, dict):
        raise RoundsError("Its file with the maps cannot be read.")
    return varTop


def _rows(varIs: object) -> list[dict[str, Any]]:
    """The entries of a list that are any."""
    return [dicOne for dicOne in varIs if isinstance(dicOne, dict)] if isinstance(varIs, list) else []


def _text(dicOne: dict[str, Any], strKey: str) -> str:
    """A text of an entry, or nothing."""
    varIs = dicOne.get(strKey)
    return varIs if isinstance(varIs, str) else ""


def _read_games(strText: str) -> Iterator[Round]:
    """The playlist of Project Reclaimer. Missions have no map and are not shown."""
    for dicOne in _rows(_top(strText).get("games")):
        if strMap := _text(dicOne, "map"):
            mchSize = _SIZES.fullmatch(str(dicOne.get("players", "")))
            intLow = int(mchSize[1]) if mchSize else 0
            intHigh = int(mchSize[2] or intLow) % 127 if mchSize else 0
            yield Round(strMap, _text(dicOne, "game") or "Slayer", intLow, intHigh)


def _write_games(lstRounds: Sequence[Round], strOld: str) -> str:
    """And back. What is known of a game that was there already stays: its rules, and how often it comes."""
    dicTop = _top(strOld) or {"version": 2, "name": "xKiller Outpost"}
    lstOld = _rows(dicTop.get("games"))
    dicOld = {(_text(dicOne, "map").casefold(), _text(dicOne, "game").casefold()): dicOne for dicOne in lstOld}
    lstNew = []
    for objRound in lstRounds:
        dicOne = dict(dicOld.get((objRound.strMap.casefold(), objRound.strKind.casefold()), {}))
        dicOne |= {"map": objRound.strMap, "game": objRound.strKind}
        dicOne.pop("players", None)
        if objRound.intLow > 1 or objRound.intHigh:
            dicOne["players"] = f"{max(1, objRound.intLow)}-{objRound.intHigh or 127}"
        lstNew.append(dicOne)
    dicTop["games"] = lstNew + [dicOne for dicOne in lstOld if not _text(dicOne, "map")]
    return json.dumps(dicTop, ensure_ascii=False, indent=2) + "\n"


def _read_votes(strText: str) -> Iterator[Round]:
    """What the players of Halo Online vote on. A type without maps of its own has all of them."""
    dicTop = _top(strText)
    lstAll = [_text(dicMap, "mapName") for dicMap in _rows(dicTop.get("Maps"))]
    for dicKind in _rows(dicTop.get("Types")):
        lstOwn = [_text(dicMap, "mapName") for dicMap in _rows(dicKind.get("SpecificMaps"))]
        for strMap in filter(None, lstOwn or lstAll):
            yield Round(strMap, _text(dicKind, "typeName"))


def _write_votes(lstRounds: Sequence[Round], strOld: str) -> str:
    """And back. A map or a type that was there keeps its name for players, and its commands."""
    dicTop = _top(strOld)
    lstKinds = _rows(dicTop.get("Types"))
    lstMaps = _rows(dicTop.get("Maps")) + [dicMap for dicKind in lstKinds for dicMap in _rows(dicKind.get("SpecificMaps"))]
    dicMaps = {_text(dicMap, "mapName").casefold(): dicMap for dicMap in lstMaps}
    dicKinds = {_text(dicKind, "typeName").casefold(): dicKind for dicKind in lstKinds}

    def entry(strMap: str) -> dict[str, Any]:
        """One map."""
        return dicMaps.get(strMap.casefold()) or {"displayName": shown_map("halo-online", strMap), "mapName": strMap}

    dicNew: dict[str, list[str]] = {}
    for objRound in lstRounds:
        dicNew.setdefault(objRound.strKind, []).append(objRound.strMap)
    dicTop["Maps"] = [entry(strMap) for strMap in dict.fromkeys(objRound.strMap for objRound in lstRounds)]
    dicTop["Types"] = [
        (dicKinds.get(strKind.casefold()) or {"displayName": strKind, "typeName": strKind})
        | {"SpecificMaps": [entry(strMap) for strMap in lstOf]}
        for strKind, lstOf in dicNew.items()
    ]
    return json.dumps(dicTop, ensure_ascii=False, indent=2) + "\n"


_WAYS = {
    "sapp": (_read_cycle, _write_cycle),
    "one": (_read_lines, _write_lines),
    "two": (_read_playlist, _write_playlist),
    "recomp": (_read_recomp, _write_recomp),
    "reclaimer": (_read_games, _write_games),
    "dewrito": (_read_votes, _write_votes),
}


# The maps that are there


def _look(pthFile: Path) -> str:
    """The name that stands in a map of Halo 1, or the file's for Halo 2. Nothing when several cannot play on it."""
    try:
        with pthFile.open("rb") as filMap:
            bytHead = filMap.read(2048)
    except OSError:
        return ""
    if len(bytHead) < 2048 or bytHead[:4] != b"daeh" or bytHead[2044:] != b"toof":
        return ""
    intMade = int.from_bytes(bytHead[4:8], "little")
    if intMade == 8:
        return pthFile.stem if bytHead[0x14C] == 1 else ""
    strName = bytHead[0x20:0x40].partition(b"\0")[0].decode("latin-1")
    return strName if intMade in (7, 609) and bytHead[0x60] == 1 else ""


def _lying(strBook: str, pthRoot: Path) -> list[str]:
    """The maps in the folders of a server."""
    lstFolders = [pthRoot / ("custom_maps" if strBook == "opence" else "maps")]
    if strBook == "two":
        lstFolders.append(Path.home() / "Documents" / "My Games" / "Halo 2" / "Maps")
    lstFound = []
    for pthFolder in lstFolders:
        for pthFile in sorted(pthFolder.glob("*.map"))[:3000]:
            if pthFile.stem.casefold() not in _SHARED and (strName := _look(pthFile)):
                strName = _book()["two"]["files"].get(strName.casefold(), strName) if strBook == "two" else strName
                lstFound.append(strName)
    return lstFound


def shown_map(strGame: str, strMap: str) -> str:
    """The name people know."""
    dicNames = {strId.casefold(): strName for strId, strName in _book()[_BOOKS[strGame]]["maps"]}
    return dicNames.get(strMap.casefold(), strMap)


class Rounds:
    """The order of one server."""

    def __init__(self, objServer: GameServer) -> None:
        """Changes nothing yet."""
        self.objServer = objServer
        self.strGame = objServer.objGame.strId
        self._strBook = _BOOKS[self.strGame]

    @property
    def _way(self) -> str:
        """Halo 1 keeps it somewhere else once SAPP is there."""
        blnSapp = self._strBook == "one" and any(
            pthFile.name.casefold() == "sapp.dll" for pthFile in self.objServer.root.glob("*.[dD][lL][lL]")
        )
        return "sapp" if blnSapp else self._strBook

    @property
    def voted(self) -> bool:
        """Players vote, so the order says nothing."""
        return self._strBook in ("reclaimer", "dewrito")

    @property
    def sized(self) -> int:
        """The most players a game can be for, or 0 when this server does not ask."""
        return {"sapp": _MANY, "two": _MANY, "reclaimer": 127}.get(self._way, 0)

    @property
    def file(self) -> Path:
        """Where it stands."""
        pthRoot, strWay = self.objServer.root, self._way
        if strWay == "recomp":
            return pthRoot / "server" / "server.ini"
        if strWay in ("sapp", "one"):
            return pthRoot / "sapp" / "mapcycle.txt" if strWay == "sapp" else pthRoot / "init.txt"
        strSetting, strElse = _FILES[strWay]
        return pthRoot / (self._now(strSetting) or strElse)

    def _now(self, strId: str) -> str:
        """A setting of the server as it is now."""
        objServer = self.objServer
        return sheets.read(objServer.objGame, objServer.root, objServer.choices()).dicValues.get(strId, "")

    def _old(self) -> str:
        """What is in the file already."""
        pthFile = self.file
        if not pthFile.is_file():
            return ""
        if pthFile.stat().st_size > _LARGEST:
            raise RoundsError("Its file with the maps cannot be read.")
        return pthFile.read_bytes().decode("utf-8-sig", "replace")

    def read(self) -> list[Round]:
        """What it plays."""
        if self._strBook == "opence":
            lstPairs = [strOne.partition(":") for strOne in re.split(r"[,;\n]", self._now("rotation"))]
            return [Round(tupOne[0].strip(), tupOne[2].strip() or "slayer") for tupOne in lstPairs if tupOne[0].strip()]
        if self._strBook == "lumen":
            lstPairs = [strOne.partition(":") for strOne in self._now("map_variants").split(",")]
            dicKinds = {tupOne[0].strip(): tupOne[2].strip() for tupOne in lstPairs}
            lstMaps = [strOne.strip() for strOne in self._now("map_pool").split(",")]
            return [Round(strMap, dicKinds.get(strMap) or "slayer") for strMap in lstMaps if strMap]
        try:
            return list(_WAYS[self._way][0](self._old()))
        except OSError as excError:
            raise RoundsError(excError.strerror or str(excError)) from excError

    def names(self) -> tuple[list[tuple[str, str]], list[str]]:
        """What can be chosen: maps, each with the name people know, and game types. What this server has comes first."""
        objServer, dicBook = self.objServer, _book()[self._strBook]
        lstLive, lstKinds = list[str](), list[str]()
        if objServer.objRunner.running:
            lstLive, lstKinds = talking.has(objServer.objGame.talk, objServer.talk_port, objServer.password())
        lstMaps = list(dict.fromkeys([*lstLive, *_lying(self._strBook, objServer.root)]))
        setSeen = {strMap.casefold() for strMap in lstMaps}
        lstMaps += [strId for strId, strName in dicBook["maps"] if not {strId.casefold(), strName.casefold()} & setSeen]
        return [(strMap, shown_map(self.strGame, strMap)) for strMap in lstMaps], list(
            dict.fromkeys([*lstKinds, *dicBook["types"]])
        )

    def wrong(self, lstRounds: Sequence[Round]) -> str:
        """Why this cannot be kept, or nothing."""
        rgxMap, rgxKind = _GOOD.get(self._strBook, _GOOD[""])
        if len(lstRounds) > MOST:
            return f"{MOST} games at most."
        for objRound in lstRounds:
            if not rgxMap.fullmatch(objRound.strMap) or not rgxKind.fullmatch(objRound.strKind):
                return "Choose a map and a game type."
            if objRound.intHigh and objRound.intLow > objRound.intHigh:
                return "Fewest players is higher than most players."
        lstMaps = [objRound.strMap.casefold() for objRound in lstRounds]
        if self._strBook == "lumen" and len(set(lstMaps)) < len(lstMaps):
            return "On this server each map can be there once."
        if self.voted and len({(objRound.strMap.casefold(), objRound.strKind.casefold()) for objRound in lstRounds}) < len(
            lstRounds
        ):
            return "This game is there already."
        if self._strBook in ("opence", "lumen") and not lstRounds:
            return "The server needs at least one."
        return ""

    def keep(self, lstRounds: Sequence[Round]) -> None:
        """Writes it where the server reads it."""
        if strWhy := self.wrong(lstRounds):
            raise RoundsError(strWhy)
        try:
            dicNew = self._write(lstRounds)
        except OSError as excError:
            raise RoundsError(excError.strerror or str(excError)) from excError
        if dicNew and (strWhy := self.objServer.change(dicNew, blnHidden=True)):
            raise RoundsError(strWhy)

    def _write(self, lstRounds: Sequence[Round]) -> dict[str, str]:
        """Writes the file, and gives the settings that belong to it."""
        if self._strBook == "opence":
            return {"rotation": ", ".join(f"{objRound.strMap}:{objRound.strKind}" for objRound in lstRounds)}
        if self._strBook == "lumen":
            return {
                "map_pool": ",".join(objRound.strMap for objRound in lstRounds),
                "map_variants": ",".join(f"{objRound.strMap}:{objRound.strKind}" for objRound in lstRounds),
                "map": lstRounds[0].strMap,
                "game_variant": lstRounds[0].strKind,
            }
        strWay, pthFile, strOld = self._way, self.file, self._old()
        if strOld:
            write_atomic(pthFile.with_name(f"{pthFile.name}.before"), strOld.encode())
        write_atomic(pthFile, _WAYS[strWay][1](lstRounds, strOld).encode())
        pthInit, pthToml = self.objServer.root / "init.txt", self.objServer.root / "dedicated.toml"
        if strWay == "sapp" and pthInit.is_file():
            strInit = pthInit.read_bytes().decode("utf-8-sig", "replace")
            if (strBegun := _begun(strInit)) != strInit:
                write_atomic(pthInit, strBegun.encode())
        if strWay == "reclaimer" and pthToml.is_file():
            _without_map(pthToml)
        strSetting, strElse = _FILES.get(strWay, ("", ""))
        blnNamed = self.objServer.objGame.field(strSetting) is not None and not self._now(strSetting)
        return {strSetting: strElse} if blnNamed else {}

    @property
    def take(self) -> str:
        """The command that makes a server which runs take the new order, or nothing."""
        if self._strBook == "two":
            return f'play "{self.file}"'
        return "mapcycle_begin" if self._way == "sapp" else _TAKE.get(self._strBook, "")


def _without_map(pthToml: Path) -> None:
    """A server of Project Reclaimer plays a playlist or one map. With both it does not start."""
    lstLines = pthToml.read_text(encoding="utf-8").split("\n")
    lstKept, blnOurs, intServers = list[str](), False, 0
    for strLine in lstLines:
        if strLine.strip().startswith("["):
            intServers += strLine.strip().startswith("[[server]]")
            blnOurs = strLine.strip().startswith("[[server]]") and intServers == 1
        if not (blnOurs and _ONE_MAP.match(strLine)):
            lstKept.append(strLine)
    if lstKept != lstLines:
        write_atomic(pthToml, "\n".join(lstKept).encode())
