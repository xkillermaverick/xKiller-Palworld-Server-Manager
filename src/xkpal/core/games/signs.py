"""Signs of cheating, out of what a server and the anti-cheats in it write down. Nothing here looks into a game.

How a line has to look, how much it counts, and when it is enough is not in this code. It comes from the website inside
of its signed file, so nobody can soften it in a copy of this app, and a new cheat needs no new version. Without that
file nothing is judged.

A sign weighs more the surer the server is. Only what it is certain of can end in a ban. Everything else ends with a
kick at most, because a bad line looks a lot like a bad player.
"""

from __future__ import annotations

import re
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from .catalog import Game

# What the website calls them, and what people read.
CHEATS = {
    "xray": "X-ray",
    "aim": "an aimbot",
    "reach": "a longer reach",
    "clicks": "an auto clicker",
    "speed": "a speed hack",
    "move": "flying or walking through walls",
    "items": "made-up items",
    "level": "a changed level",
    "packets": "a modified game",
    "break": "an attack on the server",
    "other": "a cheat",
}
DAY = 86400
KEEP_DAYS = 30
WATCH, KICK, BAN = "watch", "kick", "ban"
_LONGEST_RULE, _MOST_RULES, _LONGEST_LINE = 2000, 60, 1000


@dataclass(slots=True)
class Sign:
    """One sign: who, when, which cheat, who says so, what was said, and how much it counts."""

    strWho: str
    dblAt: float
    strCheat: str
    strFrom: str
    strText: str
    dblWeight: float


@dataclass(frozen=True, slots=True)
class _Line:
    """A line that says something about a player."""

    rgxFind: re.Pattern[str]
    setGames: frozenset[str]
    strFrom: str
    dblWeight: float


@dataclass(frozen=True, slots=True)
class Advice:
    """What to do about somebody, and why."""

    strDo: str
    strCheat: str
    intSigns: int


class Rules:
    """What the website says about it."""

    def __init__(self, dicRaw: dict[str, Any]) -> None:
        """Reads everything, or raises ValueError, LookupError or TypeError."""
        self._lstKinds = [(_pattern(dicOne["words"]), CHEATS[dicOne["id"]]) for dicOne in dicRaw["kinds"][:_MOST_RULES]]
        self._lstLines = [
            _Line(
                _pattern(dicOne["find"]),
                frozenset(map(str, dicOne.get("games") or ())),
                str(dicOne.get("from") or "")[:60],
                float(dicOne["weight"]),
            )
            for dicOne in dicRaw["lines"][:_MOST_RULES]
        ]
        # A word about cheating in the same line as the name of somebody who plays.
        self._rgxNear = _pattern(dicRaw["near"]) if dicRaw.get("near") else None
        self._dblNear = float(dicRaw.get("near_weight") or 1)
        self._dblSure, self._intBan = float(dicRaw["sure"]), int(dicRaw["ban"])
        self._dblDay, self._dblMonth = float(dicRaw["day"]), float(dicRaw["month"])
        # For Minecraft: this many diamonds, with fewer stones for each of them. And when to begin again.
        dicOre = dicRaw.get("ore") or {}
        self._intDiamonds, self._dblStones = int(dicOre.get("diamonds") or 0), float(dicOre.get("stones") or 0)
        self._intAnew, self._dblOre = int(dicOre.get("anew") or 1500), float(dicOre.get("weight") or 1)
        if min(self._dblSure, self._intBan, self._dblDay, self._dblMonth) <= 0 or self._intBan < 2:
            raise ValueError  # That would ban somebody for nothing.

    def _kind(self, strText: str) -> str:
        """What it is called."""
        return next((strName for rgxWords, strName in self._lstKinds if rgxWords.search(strText)), CHEATS["other"])

    def read(self, objGame: Game, strLine: str, lstNames: Collection[str], dblNow: float) -> Sign | None:
        """What a line says about a player. What players write to each other never counts."""
        strChat = objGame.says("chat")
        if not 8 <= len(strLine) <= _LONGEST_LINE or (strChat and re.search(strChat, strLine)):
            return None
        for objRule in self._lstLines:
            if objRule.setGames and objGame.strId not in objRule.setGames:
                continue
            if (mchLine := objRule.rgxFind.search(strLine)) and (strWho := (mchLine["name"] or "").strip()):
                dicSaid = mchLine.groupdict()
                strText = (dicSaid.get("text") or strLine).strip()[:200]
                strFrom = dicSaid.get("by") or objRule.strFrom or objGame.strName
                return Sign(strWho, dblNow, self._kind(strText), strFrom, strText, objRule.dblWeight)
        # Without a way to tell the chat apart, anybody could write a word that gets another one kicked.
        if not strChat or self._rgxNear is None or not self._rgxNear.search(strLine):
            return None
        # The longest name first, so that Ben is not found in Benno.
        for strName in sorted((strOne for strOne in lstNames if len(strOne) > 2), key=len, reverse=True):
            rgxName = re.compile(rf"(?<!\w){re.escape(strName)}(?!\w)", re.IGNORECASE)
            if rgxName.search(strLine):
                # The name itself may be Speedy. It must not decide what it is.
                strRest = rgxName.sub("", strLine)
                if self._rgxNear.search(strRest):
                    return Sign(strName, dblNow, self._kind(strRest), objGame.strName, strLine.strip()[:200], self._dblNear)
                return None
        return None

    def dig(self, tupWas: tuple[int, int], tupIs: tuple[int, int]) -> tuple[bool, str]:
        """What somebody mined between two looks. Says if the count begins anew, and what is odd about it.

        It begins anew after a while, so that an honest day does not hide a dishonest hour.
        """
        intDiamonds, intStones = tupIs[0] - tupWas[0], tupIs[1] - tupWas[1]
        if self._intDiamonds and intDiamonds >= self._intDiamonds and intStones < intDiamonds * self._dblStones:
            return True, f"{intDiamonds} diamonds in only {intStones} stones"
        return intStones > self._intAnew or intStones < 0, ""

    def dug(self, strWho: str, strText: str, dblNow: float) -> Sign:
        """The sign for that. It is a hint and no proof."""
        return Sign(strWho, dblNow, CHEATS["xray"], "Minecraft", strText, self._dblOre)

    def told(self, strWho: str, strSeen: str, blnSure: bool, dblNow: float) -> Sign:
        """The sign for what a server tells by itself. It is certain only when it threw somebody out."""
        return Sign(strWho, dblNow, self._kind(strSeen), "The server", strSeen, self._dblSure if blnSure else self._dblNear)

    def judge(self, lstSigns: Sequence[Sign], dblNow: float) -> Advice:
        """What to do about somebody with these signs."""
        dicCheats: dict[str, float] = {}
        for objSign in lstSigns:
            dicCheats[objSign.strCheat] = dicCheats.get(objSign.strCheat, 0) + objSign.dblWeight
        strCheat = max(dicCheats, key=lambda strOne: dicCheats[strOne])
        intSure = sum(objSign.dblWeight >= self._dblSure for objSign in lstSigns)
        dblDay = sum(objSign.dblWeight for objSign in lstSigns if objSign.dblAt > dblNow - DAY)
        blnKick = intSure or dblDay >= self._dblDay or sum(dicCheats.values()) >= self._dblMonth
        return Advice(BAN if intSure >= self._intBan else KICK if blnKick else WATCH, strCheat, len(lstSigns))


def _pattern(strRule: object) -> re.Pattern[str]:
    """A rule from the website, which writes the names of its parts as most languages do."""
    if not isinstance(strRule, str) or not 0 < len(strRule) <= _LONGEST_RULE:
        raise ValueError
    return re.compile(re.sub(r"\(\?<(?=[A-Za-z])", "(?P<", strRule), re.IGNORECASE)


def read_rules(varRaw: object) -> Rules | None:
    """The rules, or nothing when there are none or this app does not understand them."""
    try:
        return Rules(varRaw) if isinstance(varRaw, dict) else None
    except (LookupError, TypeError, ValueError, re.error):
        return None


def fresh(lstSigns: Sequence[Sign], dblNow: float | None = None) -> list[Sign]:
    """Those that still count."""
    dblOldest = (time.time() if dblNow is None else dblNow) - KEEP_DAYS * DAY
    return [objSign for objSign in lstSigns if objSign.dblAt > dblOldest]
