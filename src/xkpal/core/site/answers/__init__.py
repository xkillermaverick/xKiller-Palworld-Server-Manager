"""What the pages of the control panel can ask for. Each module here has one part of the site and lists its routes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..host import Caller, Host

type Asked = Mapping[str, Any]
type Answer = Callable[[Host, Caller, Asked], Any]
# Says in words what is asked for on which server, for the second person who has to agree.
type Words = Callable[[Host, str, Asked], str]

# The one thing that somebody who looks at the site as a customer can do.
END_LOOK = "/api/look/end"


@dataclass(frozen=True, slots=True)
class Route:
    """One thing a page can ask for."""

    strWay: str
    strPath: str
    fncAnswer: Answer
    # The right it takes. Without one, being signed in is enough.
    strRight: str = ""
    # The page it belongs to. When that page is hidden, this is off as well.
    strPage: str = ""
    # The password has to be typed again first.
    blnProof: bool = False
    # Dangerous enough for a second person, when the owner wants that.
    fncSecond: Words | None = None


def text_of(dicAsked: Asked, strName: str, intMost: int = 500) -> str:
    """A text that came along, never longer than makes sense."""
    varValue = dicAsked.get(strName, "")
    return varValue[:intMost] if isinstance(varValue, str) else ""


def number_of(dicAsked: Asked, strName: str, dblUsual: float = 0.0) -> float:
    """A number that came along."""
    try:
        dblValue = float(dicAsked.get(strName, dblUsual))
    except (TypeError, ValueError):
        return dblUsual
    return dblValue if abs(dblValue) < 1e15 else dblUsual


def routes() -> list[Route]:
    """Every route of every module."""
    from . import (
        account,
        brand,
        customers,
        design,
        files,
        friends,
        games,
        giving,
        help,
        license,
        linked,
        managers,
        modfind,
        people,
        report,
        rewards,
        second,
        server,
        shop,
        timetable,
        websites,
        world,
        worldedit,
    )

    lstParts = (
        account,
        server,
        report,
        help,
        giving,
        rewards,
        world,
        modfind,
        worldedit,
        timetable,
        websites,
        games,
        files,
        design,
        people,
        friends,
        customers,
        shop,
        managers,
        linked,
        license,
        brand,
        second,
    )
    return [objRoute for objPart in lstParts for objRoute in objPart.ROUTES]


def for_every_server() -> list[Route]:
    """What this website also passes on to the other servers of whoever signed in."""
    from . import giving, help, modfind, report, rewards, server, timetable, world, worldedit

    lstAll = [
        objRoute
        for objPart in (server, report, help, giving, rewards, world, modfind, worldedit, timetable)
        for objRoute in objPart.ROUTES
        if objRoute.fncAnswer not in (server.hold, server.allow)
    ]
    # These two are answered piece by piece, so they do not stand in a list of routes.
    lstAll.append(Route("GET", "/api/live", lambda *_: None, "view"))
    lstAll.append(Route("PUT", "/api/mods/upload", lambda *_: None, "mods", "mods"))
    return lstAll
