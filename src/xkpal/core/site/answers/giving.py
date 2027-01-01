"""Giving players items, Pals, experience and points, from the page of a player."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import giving
from ...guard import GuardError
from ...rest import RestError
from ...worlds.game import MOST_LEVEL
from ..people import SiteError
from . import Asked, Route, number_of, text_of, worldedit

if TYPE_CHECKING:
    from ..host import Caller, Host


MOST = {
    "count": giving.MOST_COUNT,
    "level": MOST_LEVEL,
    "exp": giving.MOST_EXP,
    "points": giving.MOST_POINTS,
}


def about(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """If something can be given now, and how much."""
    return {"ready": giving.ready(objHost.objEngine), "why": giving.NEEDED, "most": MOST}


def gift_of(dicAsked: Asked) -> giving.Gift:
    """What somebody put together in the browser. What the game does not know is refused later, when it is checked."""
    try:
        return giving.Gift(
            dicItems={str(strId)[:100]: int(varMany) for strId, varMany in dict(dicAsked.get("items") or {}).items()},
            lstPals=[(str(varPal["id"])[:100], int(varPal["level"])) for varPal in list(dicAsked.get("pals") or [])[:200]],
            intExp=int(number_of(dicAsked, "exp")),
            intPoints=int(number_of(dicAsked, "points")),
            intAncient=int(number_of(dicAsked, "ancient")),
        )
    except (TypeError, ValueError, KeyError, AttributeError) as excError:
        raise SiteError("That is not something to give.") from excError


def give(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Any:
    """Gives it to one player who is online, or to everybody."""
    strWho, objGift = text_of(dicAsked, "who", 100), gift_of(dicAsked)

    def work() -> dict[str, str]:
        """Gives it in the name of the caller."""
        objEngine = objHost.objEngine
        lstWho = [
            (objOne.strUserId, objOne.strName)
            for objOne in objEngine.client().players()
            if strWho in ("all", objOne.strUserId)
        ]
        if not lstWho and strWho != "all":
            raise ValueError("This player is not online any more.")
        return {"said": giving.give(objEngine, lstWho, objGift)}

    try:
        return objHost.do(objCaller, work)
    except (GuardError, RestError, ValueError) as excError:
        raise SiteError(str(excError)) from excError


ROUTES = (
    Route("GET", "/api/give", about, "give", "players"),
    Route("GET", "/api/give/lists", worldedit.lists, "give", "players"),
    Route("POST", "/api/give", give, "give", "players"),
)
