"""Giving players items, Pals, experience and technology points.

Palworld has no command for that. PalDefender has one, so it has to run in the server with its private line open. It gives
all of one kind or nothing, for example when a bag is full.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import text
from .events import Kind, Level
from .guard import GuardError
from .worlds.game import MOST_LEVEL, never_caught, objGame

if TYPE_CHECKING:
    from .engine import Engine

MOST_COUNT = 9999  # Of one item at a time.
MOST_THINGS = 30  # Different items, or Pals, in one gift.
MOST_EXP = 100_000_000
MOST_POINTS = 9999
NEEDED = "Giving needs PalDefender in the server, with its private line open. Both are on the page PalDefender."


class Partly(GuardError):
    """Somebody got a part of it, and the rest was refused."""


@dataclass(slots=True)
class Gift:
    """What somebody gets."""

    # How many of each item, by its ID.
    dicItems: dict[str, int] = field(default_factory=dict)
    # Each Pal with its level.
    lstPals: list[tuple[str, int]] = field(default_factory=list)
    intExp: int = 0
    intPoints: int = 0
    intAncient: int = 0

    @property
    def words(self) -> str:
        """All of it in one line."""
        lstWords = [f"{intCount:,} {objGame.item(strId)['name']}" for strId, intCount in self.dicItems.items()]
        lstWords += [f"{objGame.kind(strId).strName}, level {intLevel}" for strId, intLevel in self.lstPals]
        lstWords += [f"{self.intExp:,} XP"] if self.intExp else []
        lstWords += [text.count(self.intPoints, "technology point")] if self.intPoints else []
        lstWords += [text.count(self.intAncient, "ancient technology point")] if self.intAncient else []
        return "; ".join(lstWords)

    def check(self) -> None:
        """Refuses what the game would not understand. Raises ValueError with words for people."""
        if not self.words:
            raise ValueError("Choose something to give.")
        if len(self.dicItems) > MOST_THINGS or len(self.lstPals) > MOST_THINGS:
            raise ValueError(f"At most {MOST_THINGS} different things at a time.")
        for strId, intCount in self.dicItems.items():
            dicItem = objGame.dicAll["items"].get(strId)
            if dicItem is None or dicItem.get("old") or dicItem.get("wears") == "unknown":
                raise ValueError(f"There is nothing called {strId}.")
            if not 1 <= intCount <= MOST_COUNT:
                raise ValueError(f"The number has to be from 1 to {MOST_COUNT}.")
        for strId, intLevel in self.lstPals:
            if strId not in objGame.dicAll["pals"] or never_caught(strId):
                raise ValueError(f"There is nothing called {strId}.")
            if not 1 <= intLevel <= MOST_LEVEL:
                raise ValueError(f"The level has to be from 1 to {MOST_LEVEL}.")
        if not (0 <= self.intExp <= MOST_EXP and min(self.intPoints, self.intAncient) >= 0):
            raise ValueError("The number is too large.")
        if max(self.intPoints, self.intAncient) > MOST_POINTS:
            raise ValueError("The number is too large.")


def find(dicAll: Mapping[str, Mapping[str, object]], strTyped: str) -> str:
    """The ID of the one thing with this name or ID. A doubt is never settled by guessing."""
    strWanted = " ".join(strTyped.casefold().split())
    dicNames = {strId: str(dicOne["name"]).casefold() for strId, dicOne in dicAll.items() if not dicOne.get("old")}
    tupWays: tuple[Callable[[str, str], bool], ...] = (
        lambda strId, _strName: strId.casefold() == strWanted,
        lambda _strId, strName: strName == strWanted,
        lambda _strId, strName: strWanted in strName,
    )
    for fncFits in tupWays:
        lstFound = [strId for strId, strName in dicNames.items() if fncFits(strId, strName)]
        # Better versions of a thing have the same name. The first one is the plain one.
        if lstFound and len({dicNames[strId] for strId in lstFound}) == 1:
            return lstFound[0]
        if lstFound:
            strSome = ", ".join(sorted({str(dicAll[strId]["name"]) for strId in lstFound})[:5])
            raise ValueError(f"Several fit that name: {strSome}.")
    raise ValueError(f"There is nothing called {strTyped}.")


def ready(objEngine: Engine) -> bool:
    """Says if PalDefender can give something now."""
    return objEngine.private_line() is not None


def give(objEngine: Engine, itrWho: Iterable[tuple[str, str]], objGift: Gift) -> str:
    """Gives something to one player or several, each by ID and name. Says how it went."""
    objGift.check()
    objLine = objEngine.private_line()
    if objLine is None:
        raise GuardError(NEEDED)
    dicProgress = {
        strName: intMany
        for strName, intMany in (
            ("EXP", objGift.intExp),
            ("TechnologyPoints", objGift.intPoints),
            ("AncientTechnologyPoints", objGift.intAncient),
        )
        if intMany
    }
    lstDone, lstProblems = [], []
    typProblem: type[GuardError] = GuardError
    for strUserId, strName in itrWho:
        objHas = Gift()
        try:
            if objGift.dicItems:
                objLine.give_items(strUserId, objGift.dicItems)
                objHas.dicItems = objGift.dicItems
            if objGift.lstPals:
                objLine.give_pals(strUserId, objGift.lstPals)
                objHas.lstPals = objGift.lstPals
            if dicProgress:
                objLine.give_progress(strUserId, dicProgress)
            lstDone.append(strName or strUserId)
        except GuardError as excError:
            # Who tries again has to know what is there already, or somebody gets it twice.
            lstSaid = [f"{strName or strUserId}: {excError}"]
            if strWords := objHas.words:
                lstSaid.append(f"Already given: {strWords}.")
                typProblem = Partly
            lstProblems.append(" ".join(lstSaid))
    if lstDone:
        strWho = lstDone[0] if len(lstDone) == 1 else text.count(len(lstDone), "player")
        objEngine.announce_event(Kind.NOTE, f"{strWho} got something", objGift.words, Level.INFO)
    if lstProblems:
        raise typProblem("\n".join(lstProblems[:5]))
    if not lstDone:
        raise ValueError("Nobody is playing right now.")
    return f"{', '.join(lstDone[:5])}: {objGift.words}."
