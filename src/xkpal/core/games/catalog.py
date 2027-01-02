"""The list of games: what starts each server, its ports, its settings and how it talks."""

from __future__ import annotations

import json
import lzma
import platform
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache, cached_property
from typing import Any

from ..layout import LINUX, WINDOWS
from ..paths import asset

_FILE = "games.json.xz"
SYSTEM = "win" if WINDOWS else "lin" if LINUX else "mac"
# What the server itself has, and not its form: the ports, the most players and the password for commands.
MOST, PASSWORD = "$MaxUsers", "$RemoteAdminPassword"
# What people need to play there, when the game alone is not enough or there are several of them.
_REPOSITORY = re.compile(r"https://github\.com/[^/]+/[^/]+/?")
# What the servers of Halo are, because several of them have the same game.
_ABOUT = {
    "halo-pc": "The first Halo, as it was sold for PC.",
    "halo-ce": "The free edition of the first Halo, for maps that players made.",
    "halo-opence": "The first Halo, rebuilt by fans for the computers of today.",
    "halo-2-lan": "The PC game of 2007 as it was sold. Only for your home network.",
    "halo-2": "The PC game of 2007, with the free mod that brought it back online.",
    "halo-2-recomp": "The Xbox game of 2004, rebuilt by fans for PC. With bots.",
    "halo3-project-reclaimer": "The games from The Master Chief Collection, in one server by fans. With bots and campaigns.",
    "halo-4": "The game from The Master Chief Collection, in a server by fans that is not finished.",
    "halo-online": "The multiplayer of Halo 3 as a free PC game, kept alive by fans.",
}
# And what their players need.
_NEEDS = {
    "halo-pc": "Halo: Combat Evolved for Windows or Mac, without mods.",
    "halo-ce": "Halo: Custom Edition, without mods.",
    "halo-opence": "OpenCE, and the maps of their own Halo.",
    "halo-2-lan": "Halo 2 for Windows, without mods, in the same network.",
    "halo-2": "Halo 2 for Windows with Project Cartographer.",
    "halo-2-recomp": "Halo 2 Recomp and their own disc of Halo 2, or an Xbox in the same network.",
    "halo3-project-reclaimer": "Project Reclaimer, and The Master Chief Collection on Steam.",
    "halo-4": "Lumen Core, and The Master Chief Collection on Steam.",
    "halo-online": "ElDewrito.",
}
# And what the host has to have, when its server arrives without it.
_HAVE = {
    "halo-2-recomp": "Your own disc of Halo 2 for Xbox. After the download, start halo2_recomp.exe in its folder once. It asks for it.",
    "halo3-project-reclaimer": "The Master Chief Collection on this computer. Choose its folder in the settings.",
    "halo-4": "The Master Chief Collection on Steam.",
}


def _text(dicRow: Mapping[str, Any], strKey: str) -> str:
    """A text of a row, or nothing."""
    varIs = dicRow.get(strKey)
    return "" if varIs is None else str(varIs)


def _number(dicRow: Mapping[str, Any], strKey: str) -> float | None:
    """A number of a row, or nothing."""
    varIs = dicRow.get(strKey)
    return float(varIs) if isinstance(varIs, int | float) else None


@dataclass(frozen=True, slots=True)
class Field:
    """One setting of a game."""

    strId: str
    strName: str
    strGroup: str
    strHelp: str
    # yes, choice, number, text, secret, long, list or hidden.
    strKind: str
    strDefault: str
    # Each with its value and its name. A "yes" has two: what is written for off and for on.
    tupChoices: tuple[tuple[str, str], ...]
    # It is a word of the start line, under this name.
    blnStart: bool
    strWord: str
    # Only the value itself is a word, without a name in front.
    blnBare: bool
    # Left out while it is empty.
    blnSkip: bool
    dblLow: float | None
    dblHigh: float | None
    strUnit: str
    blnHidden: bool
    # It names a folder or a file of the game.
    blnPlace: bool

    @property
    def ours(self) -> bool:
        """Says if it is a port, the most players or the password, which the server has and not the form."""
        return self.strId.startswith("$")

    @property
    def off(self) -> str:
        """What is written for off."""
        return self.tupChoices[0][0] if len(self.tupChoices) == 2 else "false"

    @property
    def on(self) -> str:
        """What is written for on."""
        return self.tupChoices[1][0] if len(self.tupChoices) == 2 else "true"

    def yes(self, strIs: str) -> bool:
        """Says if a value means on."""
        strPlain = strIs.strip().casefold()
        if strPlain == self.on.casefold():
            return True
        return strPlain != self.off.casefold() and strPlain in ("true", "1", "yes", "on")

    def wrong(self, strNew: str) -> str:
        """Why a value cannot be used, or nothing."""
        if len(strNew) > 4000:
            return f"{self.strName}: that is too long."
        if self.strKind not in ("long", "list") and any(ord(strOne) < 32 for strOne in strNew):
            return f"{self.strName}: one line, without special signs."
        if self.blnStart and '"' in strNew:
            return f"{self.strName}: without quotes."
        if self.blnPlace and any(strOne in '<>:"|?*' for strOne in strNew):
            return f'{self.strName}: without < > : " | ? *, because a folder gets this name.'
        if self.strKind == "choice" and strNew not in [strValue for strValue, _strName in self.tupChoices]:
            return f"{self.strName}: choose one from the list."
        if self.strKind != "number" or not strNew:
            return ""
        try:
            dblIs = float(strNew)
        except ValueError:
            return f"{self.strName}: a number."
        if self.dblLow is not None and dblIs < self.dblLow:
            return f"{self.strName}: {self.dblLow:g} or more."
        if self.dblHigh is not None and dblIs > self.dblHigh:
            return f"{self.strName}: {self.dblHigh:g} or less."
        return ""


@dataclass(frozen=True, slots=True)
class Sheet:
    """A file of a game with settings in it."""

    strPath: str
    # line, ini, toml, json or xml.
    strKind: str
    # Each starts with the name of the setting. What follows says where it stands.
    tupRules: tuple[tuple[Any, ...], ...]
    # What is in it when it is new. None means that only the game can make it.
    strNew: str | None
    # Only what is there already is changed.
    blnOnly: bool
    # Spaces around the sign between name and value.
    blnGap: bool


def _rules(dicRow: Mapping[str, Any]) -> tuple[tuple[Any, ...], ...]:
    """Where each setting of a file stands. What cannot be told apart is left out, so that nothing is written wrongly."""
    lstRules = [tuple(lstRule) for lstRule in dicRow.get("r") or ()]
    if _text(dicRow, "t") != "line":
        return tuple(lstRules)
    lstGood, dicKeys = [], dict[str, set[str]]()
    for strId, strBefore, strAfter in lstRules:
        if strBefore.startswith("<?xml"):
            continue
        # A quote that is opened is closed again.
        strClose = strBefore[-1:] if strBefore[-1:] in ('"', "'") and strBefore[-1:] not in strAfter else ""
        lstGood.append((strId, strBefore, strClose + strAfter))
        dicKeys.setdefault(strBefore.strip().casefold(), set()).add(strId)
    return tuple(tupRule for tupRule in lstGood if len(dicKeys[tupRule[1].strip().casefold()]) == 1)


@dataclass(frozen=True, slots=True)
class Port:
    """A port of a game."""

    strRef: str
    intPort: int
    # udp, tcp or both.
    strKind: str
    strName: str
    # It always lies this many above another one.
    strOf: str
    intOffset: int


# The texts of a step, in the order of the class below.
_STEP = ("do", "on", "from", "to", "what", "as", "name", "sub", "v", "only", "then")


@dataclass(frozen=True, slots=True)
class Step:
    """One step on the way of a server that Steam does not have."""

    strDo: str
    strOn: str
    strFrom: str
    strTo: str
    strWhat: str
    strAs: str
    strName: str
    strSub: str
    strVersion: str
    strOnly: str
    strThen: str
    blnOpen: bool
    blnUp: bool
    blnKeep: bool
    tupIf: tuple[str, str] | None

    @property
    def here(self) -> bool:
        """Says if it is meant for this system."""
        return self.strOn in ("", SYSTEM)


class Game:
    """One game. What is not needed for a list is only read once somebody wants it."""

    def __init__(self, dicRaw: Mapping[str, Any]) -> None:
        """Keeps the facts of one game."""
        self._dicRaw: Mapping[str, Any] = dicRaw
        self._dicForm: Mapping[str, Any] = dicRaw.get("form") or {}
        self.strId, self.strName = str(dicRaw["id"]), str(dicRaw["name"])

    def text(self, strKey: str) -> str:
        """A plain fact of the game: talk, say, save, stop, kick, ban, unban, home, world, in, top, docs or shopInto."""
        return _text(self._dicRaw, strKey)

    def number(self, strKey: str) -> int:
        """A number of the game: port, query, talkPort, shop or play."""
        return int(self._dicRaw.get(strKey) or 0)

    def flag(self, strKey: str) -> bool:
        """A yes or no of the game: open, shopOpen or screen."""
        return bool(self._dicRaw.get(strKey))

    @property
    def program(self) -> str:
        """The program of its server, from the folder of the game. Nothing when there is none for this system."""
        # shortcut: the few with a Mac server are not offered, until somebody asks for one.
        return self.text("win" if WINDOWS else "linux") if SYSTEM != "mac" or self.strId == "minecraft-java" else ""

    @property
    def needs(self) -> str:
        """What people need to play there, when that is worth saying."""
        return _NEEDS.get(self.strId, "")

    @property
    def page(self) -> str:
        """The page with the newest version of its server."""
        strHome = self.text("home")
        return f"{strHome.rstrip('/')}/releases/latest" if _REPOSITORY.fullmatch(strHome) else strHome

    @property
    def have(self) -> str:
        """What the host has to have for it."""
        return _HAVE.get(self.strId, "")

    @property
    def about(self) -> str:
        """What it is, when its name alone does not say that."""
        return _ABOUT.get(self.strId, "")

    @property
    def steam(self) -> int:
        """Its number at Steam for this system, or 0."""
        return (0 if WINDOWS else self.number("steamLinux")) or self.number("steam")

    @cached_property
    def actions(self) -> tuple[tuple[str, str], ...]:
        """Commands worth a button, each with its name."""
        return tuple((str(strName), str(strLine)) for strName, strLine in self._dicRaw.get("do") or ())

    @cached_property
    def fields(self) -> tuple[Field, ...]:
        """Every setting."""
        strPaths = " ".join(_text(dicRow, "f") for dicRow in self._dicForm.get("w") or ())
        return tuple(self._field(dicRow, strPaths) for dicRow in self._dicForm.get("f") or ())

    @staticmethod
    def _field(dicRow: Mapping[str, Any], strPaths: str) -> Field:
        """Reads one setting."""
        strKind, lstOptions = _text(dicRow, "k"), dicRow.get("o") or []
        tupChoices = tuple(
            (str(varOne[0]), str(varOne[1])) if isinstance(varOne, list) else (str(varOne), "") for varOne in lstOptions
        )
        strDefault = _text(dicRow, "d")
        if strKind == "yes":
            tupPair = tupChoices if len(tupChoices) == 2 else (("false", ""), ("true", ""))
            strDefault = tupPair[1 if strDefault == "1" else 0][0]
        return Field(
            _text(dicRow, "i"),
            _text(dicRow, "n"),
            _text(dicRow, "g"),
            _text(dicRow, "s"),
            strKind,
            strDefault,
            tupChoices,
            bool(dicRow.get("c")),
            _text(dicRow, "p") or _text(dicRow, "i"),
            bool(dicRow.get("q")),
            bool(dicRow.get("e")),
            _number(dicRow, "lo"),
            _number(dicRow, "hi"),
            _text(dicRow, "u"),
            bool(dicRow.get("b")) or strKind == "hidden",
            f"{{{{{_text(dicRow, 'i')}}}}}" in strPaths,
        )

    @cached_property
    def shown(self) -> tuple[Field, ...]:
        """The settings for the form: those that reach the server in some way."""
        strPlaces = json.dumps(self._dicForm)
        setPlaces = {str(tupRule[0]) for objSheet in self.sheets for tupRule in objSheet.tupRules}
        setPlaces |= {objStep.tupIf[0] for objStep in self.steps if objStep.tupIf}
        if self.strId == "minecraft-java":
            # Chosen before the download, see ``fetch``.
            setPlaces |= {"Maker", "Version"}
        return tuple(
            objField
            for objField in self.fields
            if not objField.blnHidden
            and not objField.ours
            and (objField.blnStart or objField.strId in setPlaces or f"{{{{{objField.strId}}}}}" in strPlaces)
        )

    def field(self, strId: str) -> Field | None:
        """One setting, or nothing."""
        return next((objField for objField in self.fields if objField.strId == strId), None)

    @cached_property
    def sheets(self) -> tuple[Sheet, ...]:
        """The files with settings. Of two that only differ in the system, the one of this system."""
        lstAll = [
            Sheet(
                _text(dicRow, "f"),
                _text(dicRow, "t"),
                _rules(dicRow),
                None if dicRow.get("new") is None else str(dicRow["new"]),
                bool(dicRow.get("x")),
                bool(dicRow.get("gap")),
            )
            for dicRow in self._dicForm.get("w") or ()
        ]
        strOther, strOurs = ("/LinuxServer/", "/WindowsServer/") if WINDOWS else ("/WindowsServer/", "/LinuxServer/")
        setPaths = {objSheet.strPath for objSheet in lstAll}
        return tuple(
            objSheet
            for objSheet in lstAll
            if (objSheet.tupRules or objSheet.strNew)
            and (strOther not in objSheet.strPath or objSheet.strPath.replace(strOther, strOurs) not in setPaths)
        )

    @cached_property
    def ports(self) -> tuple[Port, ...]:
        """Its ports."""
        return tuple(
            Port(
                str(lstRow[0]),
                int(lstRow[1]),
                str(lstRow[2]),
                str(lstRow[3]),
                str(lstRow[4]) if len(lstRow) > 5 else "",
                int(lstRow[5]) if len(lstRow) > 5 else 0,
            )
            for lstRow in self._dicForm.get("p") or ()
        )

    @cached_property
    def steps(self) -> tuple[Step, ...]:
        """How to get the server, or what has to be done after Steam brought it."""
        return tuple(
            Step(
                *(_text(dicRow, strKey) for strKey in _STEP),
                blnOpen=bool(dicRow.get("open")),
                blnUp=bool(dicRow.get("up")),
                blnKeep=bool(dicRow.get("keep")),
                tupIf=(str(dicRow["if"][0]), str(dicRow["if"][1])) if len(dicRow.get("if") or ()) == 2 else None,
            )
            for dicRow in self._dicForm.get("get") or ()
        )

    @cached_property
    def talk(self) -> str:
        """How it takes commands. Without a place for the password nobody can sign in, so they are typed into it."""
        strTalk = self.text("talk")
        blnDoor = strTalk in ("reclaimer", "opence", "dewrito") or PASSWORD in json.dumps(self._dicForm)
        return strTalk if strTalk and blnDoor else "sapp" if strTalk in ("sapp", "h2admin") else "console"

    @property
    def line(self) -> str:
        """The words behind the program, with places in them."""
        dicWords = self._dicForm.get("a") or {}
        return _text(dicWords, SYSTEM) or _text(dicWords, "win")

    @property
    def pattern(self) -> tuple[str, str]:
        """How a setting is written into the start line, and what stands between two of them."""
        return _text(self._dicForm, "fmt") or "-{0} {1}", _text(self._dicForm, "sep") or " "

    @property
    def surroundings(self) -> dict[str, str]:
        """What the program finds in its surroundings."""
        return {str(strKey): str(varIs) for strKey, varIs in (self._dicForm.get("env") or {}).items()}

    @property
    def most(self) -> int:
        """The most players when nobody chose."""
        return int(self._dicForm.get("most") or 16)

    @property
    def patience(self) -> int:
        """Seconds the server may take to stop."""
        return max(20, int(self._dicForm.get("wait") or 0))

    def says(self, strWhat: str) -> str:
        """The pattern for a line of its log: ready, in, out or chat. Nothing when it does not tell."""
        return _text(self._dicForm, strWhat)

    @property
    def elsewhere(self) -> bool:
        """Says if its maker has the server for this system, without Steam."""
        return any(objStep.strDo in ("url", "git", "jq", "page", "list") and objStep.here for objStep in self.steps)

    @property
    def installs(self) -> bool:
        """Says if the app can get the server."""
        return (
            bool(self.program)
            and not self._dicForm.get("no")
            and (self.strId == "minecraft-java" or self.elsewhere or bool(self.steam))
        )

    @property
    def needs_account(self) -> bool:
        """Says if Steam gives the server, or files it needs, only to an account that owns the game."""
        if any(objStep.strDo == "steam" and objStep.here and objStep.strVersion != "free" for objStep in self.steps):
            return True
        return bool(self.steam) and not self.flag("open") and not self.elsewhere and self.strId != "minecraft-java"


def own(dicFacts: Mapping[str, str]) -> Game:
    """A server that is not on the list, from what its host says: name, steam, program, line, port, stop and say."""
    strPort, strSteam = dicFacts.get("port", ""), dicFacts.get("steam", "")
    strName = dicFacts.get("name", "") or dicFacts.get("program", "")
    return Game(
        {
            "id": "own-" + re.sub(r"[^a-z0-9]+", "-", strName.casefold()).strip("-"),
            "name": strName,
            "steam": int(strSteam) if strSteam.isdecimal() else 0,
            "open": True,
            "win" if WINDOWS else "linux": dicFacts.get("program", ""),
            "stop": dicFacts.get("stop", ""),
            "say": dicFacts.get("say", ""),
            "form": {
                "a": {SYSTEM: dicFacts.get("line", "").replace("{port}", "{{$Port}}")},
                "p": [["Port", int(strPort), "both", "Game"]] if strPort.isdecimal() else [],
            },
        }
    )


def wrong(dicFacts: Mapping[str, str]) -> str:
    """Why such a server cannot be, or nothing."""
    strProgram, strPort = dicFacts.get("program", ""), dicFacts.get("port", "")
    if not dicFacts.get("name"):
        return "Give it a name."
    if not strProgram or re.match(r"[/\\]|[A-Za-z]:", strProgram) or ".." in re.split(r"[/\\]", strProgram):
        return "Type the program as it is called in the folder of the server."
    if strPort and not (strPort.isdecimal() and 0 < int(strPort) < 65536):
        return "Port: a number."
    if (strSteam := dicFacts.get("steam", "")) and not strSteam.isdecimal():
        return "Number at Steam: a number."
    return ""


@cache
def all_games() -> tuple[Game, ...]:
    """Every game, by name. Palworld is not among them, because the app has more for it."""
    dicAll = json.loads(lzma.decompress(asset(_FILE).read_bytes()))
    lstGames = [Game(dicRow) for dicRow in dicAll["games"] if dicRow["id"] != "palworld"]
    return tuple(sorted(lstGames, key=lambda objGame: objGame.strName.casefold()))


@cache
def _by_id() -> dict[str, Game]:
    """The same, to look one up."""
    return {objGame.strId: objGame for objGame in all_games()}


def of(strId: str) -> Game | None:
    """One game, or nothing."""
    return _by_id().get(strId)


def offered() -> tuple[Game, ...]:
    """The games whose server the app can get for this system."""
    # Steam has nearly nothing for ARM on Linux, and what is there is for Intel.
    blnArm = LINUX and platform.machine().lower() in ("aarch64", "arm64")
    return tuple(
        objGame for objGame in all_games() if objGame.installs and not (blnArm and not objGame.elsewhere and objGame.steam)
    )
