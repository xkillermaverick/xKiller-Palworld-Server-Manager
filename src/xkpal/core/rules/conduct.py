"""Follows what players do from one look to the next: how much they write, how fast they move, and if they are away."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..rest import Player

# The game counts in centimetres.
_METRE = 100.0
# Fast travel and coming back to life are single jumps with a wait after them. Only a row of jumps is unnatural.
ROW = 4
# A look that comes too long after the last one says nothing about speed.
_FRESH = 15.0
# Somebody who moved less than this between two looks did not walk.
_STILL = 50.0


@dataclass(slots=True)
class Trail:
    """What is remembered about one player who is online."""

    dblX: float
    dblY: float
    dblAt: float
    dblMovedAt: float
    # How often in a row the player was too fast, and the slowest of these speeds in metres per second.
    intRow: int = 0
    dblSpeed: float = 0.0
    # When the last messages were written, and what they said.
    lstSaid: deque[tuple[float, str]] = field(default_factory=lambda: deque(maxlen=60))


class Conduct:
    """Remembers a little about everybody who is online, and forgets them when they leave."""

    def __init__(self) -> None:
        """Starts without knowing anybody."""
        self._dicTrails: dict[str, Trail] = {}

    def look(self, lstOnline: Sequence[Player], dblNow: float) -> None:
        """Takes in where everybody is now."""
        setHere = {objPlayer.strUserId for objPlayer in lstOnline}
        for strGone in [strId for strId in self._dicTrails if strId not in setHere]:
            del self._dicTrails[strGone]
        for objPlayer in lstOnline:
            objTrail = self._dicTrails.get(objPlayer.strUserId)
            if objTrail is None:
                self._dicTrails[objPlayer.strUserId] = Trail(objPlayer.dblX, objPlayer.dblY, dblNow, dblNow)
                continue
            dblWay = math.hypot(objPlayer.dblX - objTrail.dblX, objPlayer.dblY - objTrail.dblY)
            dblTime = dblNow - objTrail.dblAt
            if dblTime <= 0:
                continue
            if dblWay > _STILL:
                objTrail.dblMovedAt = dblNow
            objTrail.dblSpeed = dblWay / _METRE / dblTime if dblTime < _FRESH else 0.0
            objTrail.dblX, objTrail.dblY, objTrail.dblAt = objPlayer.dblX, objPlayer.dblY, dblNow

    def too_fast(self, objPlayer: Player, dblLimit: float) -> bool:
        """Says once if a player was faster than this many metres per second, several looks in a row."""
        objTrail = self._dicTrails[objPlayer.strUserId]
        objTrail.intRow = objTrail.intRow + 1 if objTrail.dblSpeed > dblLimit else 0
        if objTrail.intRow < ROW:
            return False
        objTrail.intRow = 0
        return True

    def speed(self, objPlayer: Player) -> float:
        """How fast a player was at the last look, in metres per second."""
        return self._dicTrails[objPlayer.strUserId].dblSpeed

    def away(self, objPlayer: Player, dblNow: float) -> float:
        """For how many seconds a player neither moved nor wrote anything."""
        return dblNow - self._dicTrails[objPlayer.strUserId].dblMovedAt

    def said(self, objPlayer: Player, strText: str, dblNow: float) -> None:
        """Remembers a message. Somebody who writes is not away."""
        objTrail = self._dicTrails.get(objPlayer.strUserId)
        if objTrail is not None:
            objTrail.lstSaid.append((dblNow, " ".join(strText.casefold().split())))
            objTrail.dblMovedAt = dblNow

    def floods(self, objPlayer: Player, intMost: int, intSeconds: int, dblNow: float) -> str:
        """In what way a player writes too much, or nothing. The count starts again after it was noticed."""
        objTrail = self._dicTrails.get(objPlayer.strUserId)
        if objTrail is None:
            return ""
        lstFresh = [strText for dblAt, strText in objTrail.lstSaid if dblNow - dblAt <= intSeconds]
        strHow = ""
        if len(lstFresh) > intMost:
            strHow = f"{objPlayer.strName} wrote {len(lstFresh)} messages in {intSeconds} seconds"
        elif intMost > 2 and len(lstFresh) >= 3 and len(set(lstFresh[-3:])) == 1:
            strHow = f"{objPlayer.strName} wrote the same three times in a row"
        if strHow:
            objTrail.lstSaid.clear()
        return strHow
