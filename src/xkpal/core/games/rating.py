"""A rank from 1 to 50 that goes up and down with each round, for the games that tell points. Halo 2 counted like this.

Everybody is compared with everybody they played against. A win over somebody with a higher rank brings more, and a loss
against somebody with a lower rank costs more. At the start losses cost nothing, and near the top wins bring less.
"""

from __future__ import annotations

from collections.abc import Sequence

TOP = 50
_EVEN = 100
# What so many ranks between two people change about a win or a loss.
_GAP = (0, 8, 15, 21, 26, 30, 34, 37, 40, 42, 44, 46, 47, 48, 49, 50)


def begins(intRank: int) -> int:
    """With how much experience a rank begins: 100 more for each up to 13, then 200, and 250 from 18 on."""
    return 100 * (min(intRank, 13) - 1) + 200 * max(min(intRank, 17) - 13, 0) + 250 * max(intRank - 17, 0)


def rank(intXp: int, intWas: int) -> int:
    """The rank for it. Nobody loses one right away: only below the middle of the one before it."""
    intIs = max(intOne for intOne in range(1, TOP + 1) if begins(intOne) <= max(intXp, 0))
    if intIs < intWas and intXp * 2 >= begins(intWas - 1) + begins(intWas):
        return intWas
    return intIs


def _loss_counts(intRank: int) -> float:
    """How much of a loss counts: nothing at rank 1, 40 percent at 10, and all of it from 29 on."""
    return min((intRank - 1) * 0.4 / 9 if intRank <= 10 else 0.4 + (intRank - 10) * 0.6 / 19, 1.0)


def _win_counts(intRank: int) -> float:
    """How much of a win counts: all of it up to rank 41, and half at 50."""
    return 1.0 - max(intRank - 41, 0) * 0.5 / 9


def change(intRank: int, lstAgainst: Sequence[tuple[int, int]], intWorth: int = 100, intLossPart: int = 100) -> int:
    """What a round changes, from the rank of each opponent and 1 for a win, -1 for a loss or 0 for neither.

    ``intWorth`` is what a win over an equal is worth, and ``intLossPart`` how much of that a loss costs, in percent.
    """
    dblSum = 0.0
    for intOther, intHow in lstAgainst:
        intGap = intOther - intRank
        intBonus = _GAP[min(abs(intGap), len(_GAP) - 1)] * (1 if intGap > 0 else -1)
        if intHow > 0:
            dblSum += (_EVEN + intBonus) * _win_counts(intRank)
        elif intHow < 0:
            dblSum -= (_EVEN - intBonus) * _loss_counts(intRank) * intLossPart / 100
    return round(dblSum * intWorth / 100 / len(lstAgainst)) if lstAgainst else 0
