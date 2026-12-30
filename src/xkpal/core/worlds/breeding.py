"""Which Pal comes out of which two, and the way to a Pal with the fewest eggs.

Every Pal has a number, its breeding power. The child is the one whose number is nearest to the middle of its parents'.
Some pairs have a child of their own instead, and some Pals only come from such a pair. The numbers and pairs in
``assets/breeding.json`` are made from PalCalc, whose license stands in the file.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import cached_property
from typing import NamedTuple

from xkpal.core.paths import asset


class Pair(NamedTuple):
    """Two parents and their child, as IDs."""

    strOne: str
    strOther: str
    strChild: str
    # Only when the first one is female and the second one male.
    blnFemaleOne: bool = False


class Breeding:
    """The table, worked out when somebody first asks for it."""

    @cached_property
    def lstPairs(self) -> list[Pair]:
        """Every pair there is, each once."""
        dicFile = json.loads(asset("breeding.json").read_text(encoding="utf-8"))
        # The ID, the power, which one wins a tie, and whether it can come from ordinary pairs.
        lstPals: list[tuple[str, int, int, int]] = [tuple(lstOne) for lstOne in dicFile["pals"]]
        dicOwn: dict[tuple[str, str], list[Pair]] = {}
        for lstOne in dicFile["pairs"]:
            # [one, other, child], or [one, gender, other, gender, child]
            if len(lstOne) == 3:
                objPair = Pair(*lstOne)
            elif lstOne[1] == "F":
                objPair = Pair(lstOne[0], lstOne[2], lstOne[4], True)
            else:
                objPair = Pair(lstOne[2], lstOne[0], lstOne[4], True)
            for tupKey in {(objPair.strOne, objPair.strOther), (objPair.strOther, objPair.strOne)}:
                dicOwn.setdefault(tupKey, []).append(objPair)
        lstCommon = [tupOne for tupOne in lstPals if tupOne[3]]
        dicMiddle: dict[int, str] = {}

        def middle(intPower: int) -> str:
            """The Pal whose number is nearest."""
            if intPower not in dicMiddle:
                dicMiddle[intPower] = min(lstCommon, key=lambda tupOne: (abs(tupOne[1] - intPower), -tupOne[2]))[0]
            return dicMiddle[intPower]

        lstAll: list[Pair] = []
        for intAt, (strOne, intOne, _intFirst, _intCommon) in enumerate(lstPals):
            for strOther, intOther, _intFirst2, _intCommon2 in lstPals[intAt:]:
                lstAll += dicOwn.get((strOne, strOther)) or [Pair(strOne, strOther, middle((intOne + intOther + 1) // 2))]
        return lstAll

    @cached_property
    def dicKnown(self) -> dict[str, str]:
        """The IDs that can have children, by their small letters."""
        return {objPair.strOne.lower(): objPair.strOne for objPair in self.lstPairs} | {
            objPair.strOther.lower(): objPair.strOther for objPair in self.lstPairs
        }

    def children(self, strOne: str, strOther: str) -> list[Pair]:
        """What two Pals can have. Two answers when it depends on which of them is female."""
        setBoth = {strOne.lower(), strOther.lower()}
        return [objPair for objPair in self.lstPairs if {objPair.strOne.lower(), objPair.strOther.lower()} == setBoth]

    def parents(self, strChild: str) -> list[Pair]:
        """Every pair a Pal comes from."""
        return [objPair for objPair in self.lstPairs if objPair.strChild.lower() == strChild.lower()]

    def pairs_for(self, strChild: str, setHave: set[str]) -> list[tuple[Pair, int]]:
        """Every pair a Pal comes from, with how many of the two somebody has. What can be done right now is first."""
        setSmall = {strOne.lower() for strOne in setHave}
        lstPairs = [
            (objPair, (objPair.strOne.lower() in setSmall) + (objPair.strOther.lower() in setSmall))
            for objPair in self.parents(strChild)
        ]
        return sorted(lstPairs, key=lambda tupOne: -tupOne[1])

    def way(self, itrHave: Iterable[str], strTo: str) -> list[Pair] | None:
        """The way with the fewest eggs from the Pals somebody has, in the order to do it.

        Empty when that Pal is there already, and nothing at all when no way leads to it.
        """
        dicCost = {self.dicKnown[strOne.lower()]: 0 for strOne in itrHave if strOne.lower() in self.dicKnown}
        strGoal = self.dicKnown.get(strTo.lower(), strTo)
        if strGoal in dicCost:
            return []
        dicFrom: dict[str, Pair] = {}
        # A child costs what its parents cost, and one more egg. Asked again until nothing gets cheaper.
        blnMore = True
        while blnMore:
            blnMore = False
            for objPair in self.lstPairs:
                intOne, intOther = dicCost.get(objPair.strOne), dicCost.get(objPair.strOther)
                if intOne is None or intOther is None:
                    continue
                intNew = 1 + intOne + (0 if objPair.strOne == objPair.strOther else intOther)
                if intNew < dicCost.get(objPair.strChild, 1_000_000):
                    dicCost[objPair.strChild], dicFrom[objPair.strChild], blnMore = intNew, objPair, True
        if strGoal not in dicFrom:
            return None
        lstSteps: list[Pair] = []

        def step(strId: str) -> None:
            """Its parents come first."""
            objPair = dicFrom.get(strId)
            if objPair is not None and objPair not in lstSteps:
                step(objPair.strOne)
                step(objPair.strOther)
                lstSteps.append(objPair)

        step(strGoal)
        return lstSteps


objBreeding = Breeding()
