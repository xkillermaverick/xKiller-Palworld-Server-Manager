"""The points of the players and the shop, in the control panel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import giving
from ...parts import rewards
from ...settings import Pack
from ...settings.limits import LIMITS
from ..people import SiteError
from . import Asked, Route, number_of, text_of
from .giving import MOST, gift_of

if TYPE_CHECKING:
    from ...parts.rewards import Rewards
    from ..host import Caller, Host


def _row(objPack: Pack) -> dict[str, Any]:
    """One pack for the browser."""
    objGift = rewards.gift(objPack)
    return {
        "id": objPack.strId,
        "name": objPack.strName,
        "price": objPack.intPrice,
        "once": objPack.blnOnce,
        "wait": objPack.intWait,
        "items": objPack.dicItems,
        "pals": [{"id": strPal, "level": intLevel} for strPal, intLevel in objPack.dicPals.items()],
        "exp": objPack.intExp,
        "points": objPack.intPoints,
        "ancient": objPack.intAncient,
        "words": objGift.words,
    }


def about(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Everything the page shows."""
    objEngine = objHost.objEngine
    objOptions, objRewards = objEngine.settings.objRewards, objEngine.objFeatures.get("rewards")
    lstPurses = sorted(objRewards.dicPurses.values(), key=lambda objOne: -objOne.dblPoints) if objRewards else []
    return {
        "on": objEngine.objFeatures.is_on("rewards"),
        "ready": giving.ready(objEngine),
        "why": giving.NEEDED,
        "hour": objOptions.intHour,
        "day": objOptions.intDay,
        "packs": [_row(objPack) for objPack in objOptions.lstPacks],
        "players": [
            {"id": objOne.strUserId, "name": objOne.strName, "points": int(objOne.dblPoints)} for objOne in lstPurses[:500]
        ],
        "most": MOST | {"price": rewards.MOST_PRICE, "wait": rewards.MOST_WAIT},
    }


def change(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Turns it on or off, or changes how many points there are."""
    objEngine = objHost.objEngine
    if isinstance(dicAsked.get("on"), bool):
        objEngine.settings.dicFeatures["rewards"] = dicAsked["on"]
    objOptions = objEngine.settings.objRewards
    for strAsked, strName in (("hour", "intHour"), ("day", "intDay")):
        if strAsked in dicAsked:
            dblLeast, dblMost = LIMITS[(type(objOptions), strName)]
            setattr(objOptions, strName, int(min(max(number_of(dicAsked, strAsked), dblLeast), dblMost)))
    objEngine.save_settings()
    objHost.note(objCaller, "The points and the shop were changed")


def put(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Adds a pack or changes one."""
    objGift = gift_of(dicAsked)
    objPack = Pack(
        text_of(dicAsked, "id", 20),
        " ".join(text_of(dicAsked, "name", 60).split()),
        int(number_of(dicAsked, "price")),
        dict(objGift.dicItems),
        dict(objGift.lstPals),
        objGift.intExp,
        objGift.intPoints,
        objGift.intAncient,
        dicAsked.get("once") is True,
        int(number_of(dicAsked, "wait")),
    )
    lstPacks = objHost.objEngine.settings.objRewards.lstPacks
    if objPack.strId and all(objOne.strId != objPack.strId for objOne in lstPacks):
        raise SiteError("The shop has nothing with that name.")
    try:
        rewards.put(objHost.objEngine, objPack)
    except ValueError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, "The points and the shop were changed", objPack.strName)
    return {"id": objPack.strId}


def take_away(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Takes a pack out of the shop."""
    rewards.take_away(objHost.objEngine, text_of(dicAsked, "id", 20))
    objHost.note(objCaller, "The points and the shop were changed")


def points(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Changes how many points a player has."""
    objRewards: Rewards | None = objHost.objEngine.objFeatures.get("rewards")
    strId = text_of(dicAsked, "id", 80)
    if objRewards is None or strId not in objRewards.dicPurses:
        raise SiteError("Nobody has points yet.")
    try:
        objRewards.set_points(strId, int(number_of(dicAsked, "points")))
    except ValueError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, "The points of a player were changed", objRewards.dicPurses[strId].strName)


ROUTES = (
    Route("GET", "/api/rewards", about, "give", "players"),
    Route("POST", "/api/rewards", change, "give", "players"),
    Route("POST", "/api/rewards/pack", put, "give", "players"),
    Route("POST", "/api/rewards/remove", take_away, "give", "players"),
    Route("POST", "/api/rewards/points", points, "give", "players"),
)
