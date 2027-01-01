"""What everybody mined in Minecraft, out of the game's own count. How many stones for a diamond are too few is not in
this code: it comes with the other rules, see ``signs``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..files import read_json

GAMES = frozenset({"minecraft-java", "mohist", "ketting"})
_STONES = (
    "stone",
    "deepslate",
    "granite",
    "diorite",
    "andesite",
    "tuff",
    "cobblestone",
    "cobbled_deepslate",
    "gravel",
    "dirt",
    "calcite",
    "netherrack",
)
_ORES = ("diamond_ore", "deepslate_diamond_ore")


def mined(varStats: Any) -> tuple[int, int]:
    """How many diamonds and how many stones somebody has mined so far."""
    dicAll = varStats.get("stats") if isinstance(varStats, dict) else None
    dicMined = dicAll.get("minecraft:mined") if isinstance(dicAll, dict) else None

    def many(lstNames: tuple[str, ...]) -> int:
        """All of these together."""
        lstIs = [dicMined.get(f"minecraft:{strOne}", 0) for strOne in lstNames] if isinstance(dicMined, dict) else []
        return sum(intIs for intIs in lstIs if isinstance(intIs, int))

    return many(_ORES), many(_STONES)


def counts(pthRoot: Path, pthWorld: Path, lstNames: list[str]) -> dict[str, tuple[int, int]]:
    """The same for these people. The server writes it down every few minutes."""
    varKnown = read_json(pthRoot / "usercache.json")
    dicMarks = {
        str(dicOne.get("name", "")).casefold(): str(dicOne.get("uuid", ""))
        for dicOne in (varKnown if isinstance(varKnown, list) else ())
        if isinstance(dicOne, dict)
    }
    dicCounts = {}
    for strName in lstNames:
        strMark = dicMarks.get(strName.casefold(), "")
        if (
            strMark
            and strMark.replace("-", "").isalnum()
            and (varStats := read_json(pthWorld / "stats" / f"{strMark}.json"))
        ):
            dicCounts[strName] = mined(varStats)
    return dicCounts
