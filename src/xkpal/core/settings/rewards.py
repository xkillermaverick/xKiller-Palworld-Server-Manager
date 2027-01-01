"""Settings of the points players collect, and of the shop where they spend them."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class Pack:
    """Something in the shop. A price of 0 makes it a present."""

    strId: str = ""
    strName: str = ""
    intPrice: int = 0
    # How many of each item, and the level of each Pal, by their IDs.
    dicItems: dict[str, int] = field(default_factory=dict)
    dicPals: dict[str, int] = field(default_factory=dict)
    intExp: int = 0
    # Technology points, and those for ancient technology.
    intPoints: int = 0
    intAncient: int = 0
    # Each player gets it only once in this world, or again after so many hours.
    blnOnce: bool = False
    intWait: int = 0


@dataclass(slots=True)
class RewardSettings:
    """What players get for being here, and what they can have for it."""

    # Points for an hour online, and for the first visit of a day.
    intHour: int = 10
    intDay: int = 0
    lstPacks: list[Pack] = field(default_factory=list)
