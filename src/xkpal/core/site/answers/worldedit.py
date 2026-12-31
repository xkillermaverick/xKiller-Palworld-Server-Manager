"""The save editor on the control panel. It shares one open world with the window, so both always show the same changes.

Only the world the server loads can be changed here. Whatever else is on this computer stays with whoever sits at it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ...worlds import beings, game, guilds, marks, palfile, recall, sources
from ...worlds.breeding import objBreeding
from ...worlds.edit import Being
from ...worlds.editing import Place, Session
from ...worlds.game import objGame
from ...worlds.goods import Store, item_of
from ...worlds.savefile import SaveError
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host

# What a page has to know about a Pal. Its experience, its health and whose it is are left out.
_SHOWN = (
    *("kind", "species", "elements", "name", "gender", "level", "stars", "talents", "souls", "passives", "moves"),
    *("trust_rank", "alpha", "lucky", "awake", "ill", "work"),
)
# The most Pals one change may be about. A Palbox has room for 960.
_MOST_AT_ONCE = 5000


def _session(objHost: Host) -> Session:
    """The open world. It is opened when nobody has it open."""
    try:
        objSession = objHost.objEngine.objEditing.join()
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    if objSession.objFound.enmPlace is not sources.Place.SERVER or not objSession.objFound.blnActive:
        raise SiteError("Somebody has another world open in the app. Close it there first.")
    objSession.touch()
    return objSession


def _place_row(objPlace: Place) -> dict[str, Any]:
    """A team, a Palbox or a base."""
    return {
        "id": objPlace.strId,
        "kind": objPlace.strKind,
        "name": objPlace.strName,
        "pals": objPlace.intPals,
        "size": objPlace.intSize,
    }


def look(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The world, and everybody in it."""
    objSession = _session(objHost)
    with objSession.objLock:
        lstPlaces = objSession.places()
        lstPeople: list[dict[str, Any]] = [
            {
                "id": objFolk.strId,
                "kind": "player",
                "name": objSession.name_of(objFolk.strId),
                "level": objSession.objEdit.body(objFolk.strId).dicShown["level"],
                "places": [_place_row(objPlace) for objPlace in lstPlaces if objPlace.strPlayer == objFolk.strId],
            }
            for objFolk in objSession.players()
        ]
        lstPeople += [
            {"id": objPlace.strId, "kind": "base", "name": objPlace.strName, "places": [_place_row(objPlace)]}
            for objPlace in lstPlaces
            if objPlace.strKind == "base"
        ]
        return {
            "world": objSession.objFound.strShown,
            "day": objSession.objEdit.objInfo.intDay,
            "people": lstPeople,
            "told": " ".join(objHost.objEngine.objEditing.lstTold),
            **_changes(objHost, objSession),
        }


def _changes(objHost: Host, objSession: Session) -> dict[str, Any]:
    """How many changes wait, and a mark that tells the page if it still shows the newest ones."""
    return {"changes": objSession.intChanges, "mark": objHost.objEngine.objEditing.mark}


def _pal_row(objPal: Being) -> dict[str, Any]:
    """One Pal."""
    dicShown = objPal.dicShown
    return {
        "id": objPal.strId,
        "box": objPal.strBox,
        **{strName: dicShown[strName] for strName in _SHOWN},
        "odd": beings.odd(dicShown),
    }


def _bag_row(objSession: Session, strName: str, objStore: Store) -> dict[str, Any]:
    """One bag with everything in it. A name is sent along, because a mod can bring items nobody knows."""
    lstStacks = []
    for intPlace, objStack in sorted(objStore.dicStacks.items()):
        dicItem = item_of(objStack.strItem)
        lstStacks.append(
            {
                "place": intPlace,
                "item": objStack.strItem,
                "name": dicItem["name"],
                "kind": dicItem["kind"],
                "rarity": dicItem["rarity"],
                "single": bool(dicItem.get("wears")),
                "count": objStack.intCount,
                "wear": objSession.wear(objStack.strThing, objStack.strItem),
            }
        )
    return {"id": objStore.strId, "name": strName, "size": objStore.intSize, "stacks": lstStacks}


def _guild_row(objSession: Session, strWho: str) -> dict[str, Any] | None:
    """The guild of a player or a base, or nothing for somebody who is alone."""
    objGuild = objSession.guild_of(strWho)
    if objGuild is None:
        return None
    return {
        "id": objGuild.strId,
        "name": objGuild.strName,
        "leader": objGuild.strLeader,
        "level": objGuild.intLevel,
        "most": max(guilds.MOST_LEVEL, objGuild.intLevel),
        "members": [{"id": strId, "name": strName} for strId, strName in objGuild.tupMembers],
    }


def somebody(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """The Pals, the bags and the numbers of a player, or the Pals and the chests of a base. Both have a guild."""
    objSession, strId = _session(objHost), text_of(dicAsked, "id")
    with objSession.objLock:
        lstPlaces = [objPlace for objPlace in objSession.places() if strId in {objPlace.strPlayer, objPlace.strId}]
        if not lstPlaces:
            raise SiteError("That is not there any more.")
        dicSaid: dict[str, Any] = {
            "id": strId,
            "places": [
                _place_row(objPlace) | {"list": [_pal_row(objPal) for objPal in objSession.objEdit.pals_in(objPlace.strId)]}
                for objPlace in lstPlaces
            ],
            "bags": [_bag_row(objSession, strName, objStore) for strName, objStore in objSession.chests(strId)],
            "guild": _guild_row(objSession, strId),
            **_changes(objHost, objSession),
        }
        objFolk = objSession.objEdit.objNow.dicFolks.get(strId)
        if objFolk is not None:
            dicBody = objSession.objEdit.body(strId).dicShown
            dicSaid["bags"] = [_bag_row(objSession, strName, objStore) for strName, objStore in objSession.bags(strId)]
            dicSaid["player"] = {
                "name": dicBody["name"],
                "level": dicBody["level"],
                "points": dicBody["points"],
                "stats": dicBody["stats"],
                **objFolk.dicPoints,
            }
        return dicSaid


def as_file(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Some Pals, the way they stand in a file."""
    objSession, varIds = _session(objHost), dicAsked.get("ids")
    with objSession.objLock:
        dicBeings = objSession.objEdit.objNow.dicBeings
        lstPals = [dicBeings[strId] for strId in varIds if strId in dicBeings] if isinstance(varIds, list) else []
        if not 0 < len(lstPals) <= palfile.MOST or any(objPal.blnPerson for objPal in lstPals):
            raise SiteError("That is not there any more.")
        return palfile.content(objPal.dicShown for objPal in lstPals)


def breeding(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """What two Pals can have, or the shortest way to one and every pair it comes from.

    A pair is [one, other, child, whether the first has to be female], and for parents how many of them are there.
    """
    if strOne := text_of(dicAsked, "one"):
        return {"children": objBreeding.children(strOne, text_of(dicAsked, "other"))}
    objSession, strTo = _session(objHost), text_of(dicAsked, "to")
    with objSession.objLock:
        setHave = objSession.kinds_of(text_of(dicAsked, "who"))
    return {
        "way": objBreeding.way(setHave, strTo),
        "parents": [[*objPair, intThere] for objPair, intThere in objBreeding.pairs_for(strTo, setHave)],
    }


def lists(_objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Everything somebody can choose from: Pals, passive skills, attacks and items, and what the game allows."""
    dicAll = objGame.dicAll
    dicItems: dict[tuple[str, str, int], dict[str, Any]] = {}
    for strId, dicOne in dicAll["items"].items():
        # An egg needs a Pal in it. A few things are in the game twice, with nothing that tells them apart.
        if dicOne.get("wears") != "unknown" and not dicOne.get("old"):
            dicRow = {"id": strId, "single": bool(dicOne.get("wears"))}
            dicRow |= {strName: dicOne[strName] for strName in ("name", "kind", "rarity")}
            dicItems.setdefault((dicOne["name"], dicOne["kind"], dicOne["rarity"]), dicRow)
    return {
        "pals": [
            {
                "id": objKind.strId,
                "name": objKind.strName,
                "number": objKind.intNumber,
                "elements": objKind.lstElements,
                "work": objKind.dicWork,
                "alpha": objKind.blnAlpha,
                "first": objKind.lstMoves[:1],
            }
            for objKind in objGame.kinds()
        ],
        "passives": [{"id": strId, **dicOne} for strId, dicOne in dicAll["passives"].items()],
        "moves": [{"id": strId, **dicOne} for strId, dicOne in dicAll["moves"].items()],
        "items": list(dicItems.values()),
        "work": list(dicAll["work"]),
        "trust": dicAll["trust"],
        "marks": {"elements": marks.ELEMENTS, "work": marks.WORK, "items": marks.ITEMS, "rare": marks.RARE},
        "most": {
            "level": game.MOST_LEVEL,
            "talents": game.MOST_TALENT,
            "souls": game.MOST_SOUL,
            "stars": game.MOST_STARS,
            "passives": game.MOST_PASSIVES,
            "moves": game.MOST_MOVES,
            "work": game.MOST_WORK,
        },
    }


def change(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """One change, or several that belong together. The world itself is only touched by saving."""
    lstWanted = dicAsked.get("changes")
    if not isinstance(lstWanted, list) or not 0 < len(lstWanted) <= _MOST_AT_ONCE:
        raise SiteError("Nothing was changed.")
    if objHost.objEngine.objEditing.saving:
        raise SiteError("The changes are being saved. Wait a moment.")
    objSession = _session(objHost)
    with objSession.objLock:
        intDone = 0
        try:
            for dicOne in lstWanted:
                varIds = dicOne.get("ids", []) if isinstance(dicOne, dict) else None
                # A player only comes back out of a copy that is on this computer.
                if not isinstance(varIds, list) or len(varIds) > _MOST_AT_ONCE or dicOne.get("do") == "recall":
                    raise SiteError("That was not understood.")
                # The editor chooses the IDs of new Pals and items itself.
                objSession.change({strName: varValue for strName, varValue in dicOne.items() if strName != "made"})
                intDone += 1
        except (SaveError, SiteError) as excWhy:
            # All of them or none, so that nobody has to find out which ones were made.
            for _intStep in range(intDone):
                objSession.take_back()
            raise SiteError(str(excWhy)) from excWhy
        return _changes(objHost, objSession)


def copies(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> list[dict[str, Any]]:
    """The older copies of the world that a player is in."""
    _session(objHost)
    try:
        lstCopies = objHost.objEngine.objEditing.copies_of(text_of(dicAsked, "id"))
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    return [{"id": objCopy.pthFrom.name, "at": objCopy.dblMadeAt} for objCopy in lstCopies]


def bring_back(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Brings a player back out of an older copy. Like every change, it counts when somebody saves."""
    objEditing, varParts = objHost.objEngine.objEditing, dicAsked.get("parts")
    if objEditing.saving:
        raise SiteError("The changes are being saved. Wait a moment.")
    if not isinstance(varParts, list) or not varParts or not all(strPart in recall.PARTS for strPart in varParts):
        raise SiteError("That was not understood.")
    objSession, strPlayer = _session(objHost), text_of(dicAsked, "id")
    try:
        for objCopy in objEditing.copies_of(strPlayer):
            if objCopy.pthFrom.name == text_of(dicAsked, "copy"):
                return {"said": objEditing.recall(objCopy, strPlayer, set(varParts)), **_changes(objHost, objSession)}
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    raise SiteError("That is not there any more.")


def take_back(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Takes the last change back."""
    if objHost.objEngine.objEditing.saving:
        raise SiteError("The changes are being saved. Wait a moment.")
    objSession = _session(objHost)
    objSession.take_back()
    return _changes(objHost, objSession)


def save(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, str]:
    """Writes the changes into the world. The server stops for a moment, and the world is backed up first."""
    _session(objHost)
    try:
        objHost.objEngine.objEditing.save()
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    return {"said": "Changing the world"}


ROUTES = (
    Route("GET", "/api/worldtools", look, "edit", "worldtools"),
    Route("GET", "/api/worldtools/somebody", somebody, "edit", "worldtools"),
    Route("GET", "/api/worldtools/lists", lists, "edit", "worldtools"),
    Route("GET", "/api/worldtools/breeding", breeding, "edit", "worldtools"),
    Route("POST", "/api/worldtools/file", as_file, "edit", "worldtools"),
    Route("POST", "/api/worldtools/change", change, "edit", "worldtools"),
    Route("GET", "/api/worldtools/copies", copies, "edit", "worldtools"),
    Route("POST", "/api/worldtools/recall", bring_back, "edit", "worldtools"),
    Route("POST", "/api/worldtools/back", take_back, "edit", "worldtools"),
    Route("POST", "/api/worldtools/save", save, "edit", "worldtools", blnProof=True),
)
