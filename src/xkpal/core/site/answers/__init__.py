"""What the pages of the control panel can ask for. Each module here has one part of the site and lists its routes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..host import Caller, Host

type Asked = Mapping[str, Any]
type Answer = Callable[[Host, Caller, Asked], Any]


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
    from . import account, design, files, managers, people, server, world

    lstParts = (account, server, world, files, design, people, managers)
    return [objRoute for objPart in lstParts for objRoute in objPart.ROUTES]
