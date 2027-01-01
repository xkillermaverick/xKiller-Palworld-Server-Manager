"""What each server costs and what it earns in a month.

A computer costs its rent and its electricity. Its servers share that by what they really used in the last seven days:
one half by the processor, the other by the memory, because either of them can be what runs out first. A server that
was off most of the time pays less. Everything else, such as somebody's time, is not in here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

_HOURS = 24 * 365 / 12


@dataclass(slots=True)
class Computer:
    """What one computer costs."""

    dblRent: float = 0.0
    dblWatts: float = 0.0


@dataclass(slots=True)
class Costs:
    """Everything that somebody typed."""

    strMoney: str = "$"
    # For a kilowatt-hour.
    dblPower: float = 0.0
    dicRents: dict[str, float] = field(default_factory=dict)
    dicWatts: dict[str, float] = field(default_factory=dict)
    # What a customer pays in a month, by the ID of the server.
    dicPrices: dict[str, float] = field(default_factory=dict)

    def computer(self, strWhere: str) -> Computer:
        """One of them."""
        return Computer(self.dicRents.get(strWhere, 0.0), self.dicWatts.get(strWhere, 0.0))

    def month(self, strWhere: str) -> float:
        """What a computer costs in a month, with its electricity."""
        objComputer = self.computer(strWhere)
        return objComputer.dblRent + objComputer.dblWatts / 1000 * _HOURS * self.dblPower


@dataclass(frozen=True, slots=True)
class Use:
    """What a server used on average, counting the time it was off as nothing."""

    strId: str
    strTitle: str
    strWhere: str
    dblCpu: float = 0.0
    dblMemory: float = 0.0


def used(strId: str, strTitle: str, strWhere: str, varRows: object, dblNow: float) -> Use:
    """The same from the rows of a server's graph: when, processor, memory, and at the end a 1 after a pause."""
    lstRows = [
        lstOne
        for lstOne in (varRows if isinstance(varRows, list) else ())
        if isinstance(lstOne, list) and len(lstOne) > 5 and all(isinstance(varOne, int | float) for varOne in lstOne)
    ]
    if not lstRows:
        return Use(strId, strTitle, strWhere)
    dblOn = sum(lstNext[0] - lstOne[0] for lstOne, lstNext in pairwise(lstRows) if not lstNext[5])
    # Before its first reading it may not have been there. After the last one it is off.
    dblPart = min(1.0, dblOn / max(dblNow - lstRows[0][0], 1.0)) if len(lstRows) > 1 else 0.0
    dblCpu, dblMemory = (sum(lstOne[intAt] for lstOne in lstRows) / len(lstRows) * dblPart for intAt in (1, 2))
    return Use(strId, strTitle, strWhere, dblCpu, dblMemory)


def shares(lstUse: Sequence[Use], objCosts: Costs) -> Mapping[str, float]:
    """What each server costs in a month. Servers nobody has numbers for share alike."""
    dicCosts: dict[str, float] = {}
    for strWhere in {objUse.strWhere for objUse in lstUse}:
        lstHere = [objUse for objUse in lstUse if objUse.strWhere == strWhere]
        dblCpu, dblMemory = sum(objUse.dblCpu for objUse in lstHere), sum(objUse.dblMemory for objUse in lstHere)
        for objUse in lstHere:
            dblByCpu = objUse.dblCpu / dblCpu if dblCpu else 1 / len(lstHere)
            dblByMemory = objUse.dblMemory / dblMemory if dblMemory else 1 / len(lstHere)
            dicCosts[objUse.strId] = objCosts.month(strWhere) * (dblByCpu + dblByMemory) / 2
    return dicCosts
