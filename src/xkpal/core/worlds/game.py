"""Palworld's own names and numbers: Pals, items, attacks, passive skills, and what a level takes.

The list is made by ``tools/game_data.py`` from the tables of PalworldSaveTools. A mod can bring Pals and items of its
own, and a newer Palworld as well. Those are not in the list, so they show under their ID and are never changed or
refused because of that.
"""

from __future__ import annotations

import json
import math
import re
from bisect import bisect_right
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any

from xkpal.core.paths import asset

ALPHA = "BOSS_"
# What the game allows.
MOST_LEVEL, MOST_TALENT, MOST_SOUL, MOST_STARS = 80, 100, 20, 4
MOST_PASSIVES, MOST_MOVES, MOST_WORK = 4, 3, 10
_AS_ID = "EPalWazaID::"
# A Pal made for a tower, a raid, a mission or the police.
_STAGED = re.compile(r"^(?:gym|raid|summon|predator|quest|police)_(.+?)(?:_(?:\d+|otomo|avatar))*$")
# The ones the game lets nobody catch. A tower's Pal that was won in a mission ends with "otomo".
_NEVER_CAUGHT = re.compile(r"^(?:gym_(?!.*_otomo)|raid_|predator_)")
# Where a word ends in an ID such as PalSphere_Mega.
_WORDS = re.compile(r"_+|(?<=[a-z])(?=[A-Z0-9])")


def never_caught(strId: str) -> bool:
    """Says if a Pal is one that nobody can get without cheating."""
    return bool(_NEVER_CAUGHT.match(strId.lower().removeprefix(ALPHA.lower())))


@dataclass(slots=True)
class Kind:
    """One kind of Pal, or a person who was caught."""

    strId: str
    strName: str
    intNumber: int = -1
    lstElements: list[str] = field(default_factory=list)
    intHealth: int = 0
    dblTrust: float = 0.0
    intStomach: int = 100
    dicWork: dict[str, int] = field(default_factory=dict)
    lstMoves: list[str] = field(default_factory=list)
    blnPerson: bool = False
    # There is an Alpha of it, which a Lucky one is as well.
    blnAlpha: bool = True


class Game:
    """The list, read when somebody first asks for it."""

    @cached_property
    def dicAll(self) -> dict[str, Any]:
        """Everything as it stands in the file."""
        return json.loads(asset("game.json").read_text(encoding="utf-8"))

    @cached_property
    def _dicKinds(self) -> dict[str, Kind]:
        """Every kind of Pal and person, by its ID in small letters, as the game does not care about capitals."""
        dicKinds = {strId.lower(): Kind(strId, strName, blnPerson=True) for strId, strName in self.dicAll["people"].items()}
        for strId, dicOne in self.dicAll["pals"].items():
            dicKinds[strId.lower()] = Kind(
                strId,
                dicOne["name"],
                dicOne["number"],
                dicOne["elements"],
                dicOne["health"],
                dicOne["trust"],
                dicOne["stomach"],
                dicOne["work"],
                dicOne["moves"],
                blnAlpha=dicOne["alpha"],
            )
        return dicKinds

    def kind(self, strId: str) -> Kind:
        """The kind behind an ID. An Alpha is the same Pal. Unknown ones are known by their ID."""
        strPlain = strId[len(ALPHA) :] if strId.upper().startswith(ALPHA) else strId
        dicKinds = self._dicKinds
        if objKnown := dicKinds.get(strPlain.lower()) or dicKinds.get(strId.lower()):
            return objKnown
        # It looks like the ordinary one, but nobody knows how much health it has.
        if (objStaged := _STAGED.match(strPlain.lower())) and (objLike := dicKinds.get(objStaged[1])):
            return replace(objLike, strId=strId, intHealth=0)
        return Kind(strId, _WORDS.sub(" ", strPlain) or "Unknown")

    def kinds(self) -> list[Kind]:
        """The Pals somebody can choose from, each once."""
        dicByName: dict[str, Kind] = {}
        for objKind in self._dicKinds.values():
            if objKind.intNumber > 0 and not objKind.blnPerson:
                objOther = dicByName.get(objKind.strName)
                if objOther is None or len(objKind.strId) < len(objOther.strId):
                    dicByName[objKind.strName] = objKind
        return sorted(dicByName.values(), key=lambda objKind: objKind.strName.lower())

    def item(self, strId: str) -> dict[str, Any]:
        """What is known about an item. Capitals do not count here either."""
        dicItem = self._dicItems.get(strId.lower())
        # An item from a mod or a newer game is called by its ID, with room between the words.
        return dicItem or {"name": _WORDS.sub(" ", strId), "kind": "", "rarity": 0, "most": 0}

    @cached_property
    def _dicItems(self) -> dict[str, dict[str, Any]]:
        """Every item, by its ID in small letters."""
        return {strId.lower(): dicOne | {"id": strId} for strId, dicOne in self.dicAll["items"].items()}

    def move(self, strId: str) -> str:
        """The name of an attack."""
        strPlain = strId.removeprefix(_AS_ID)
        return self.dicAll["moves"].get(strPlain, {}).get("name", strPlain)

    def passive(self, strId: str) -> str:
        """The name of a passive skill."""
        return self.dicAll["passives"].get(strId, {}).get("name", strId)

    def building(self, strId: str) -> str:
        """The name of something people build. One from a mod is called by its ID."""
        return self.dicAll["buildings"].get(strId) or _WORDS.sub(" ", strId)

    # Levels

    def exp(self, intLevel: int, *, blnPerson: bool) -> int:
        """The experience somebody has who just reached a level."""
        lstExp = self.dicAll["person_exp" if blnPerson else "pal_exp"]
        return lstExp[max(1, min(intLevel, len(lstExp))) - 1]

    def level(self, intExp: int, *, blnPerson: bool) -> int:
        """The level that experience is enough for."""
        return bisect_right(self.dicAll["person_exp" if blnPerson else "pal_exp"], intExp)

    def trust(self, intPoints: int) -> int:
        """The rank of trust that points are enough for."""
        return max((intRank for intRank, intNeeded in self.dicAll["trust"] if intPoints >= intNeeded), default=-3)

    def health(self, objKind: Kind, intLevel: int, intTalent: int, intSoul: int, intRank: int, intTrust: int) -> int:
        """The most health a Pal can have. The way to work it out comes from PalworldSaveTools.

        Passive skills and food come on top in the game, which works it out again by itself. Too little is no harm.
        """
        dblStars = 1 + max(0, intRank - 1) * 0.05
        intBase = math.floor(500 + 5 * intLevel + objKind.intHealth * 0.5 * intLevel * (1 + intTalent * 0.003))
        intBonus = int(intLevel * max(0, intTrust) * objKind.dblTrust * 0.65 * dblStars + 0.5)
        return math.floor((math.floor(intBase * dblStars) + intBonus) * (1 + intSoul * 0.03))


objGame = Game()
