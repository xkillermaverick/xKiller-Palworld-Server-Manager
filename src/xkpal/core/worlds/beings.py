"""What can be seen and changed about a player's character or a Pal, in plain words.

The save has names such as ``Talent_Shot``, and leaves out what is still at its start. Here all of it becomes a small
dictionary such as ``{"level": 50, "talents": {"attack": 90, ...}}``, for the window and the control panel alike.
`change` takes the same dictionary, with only what is to be different.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from xkpal.core.worlds import game, values
from xkpal.core.worlds.game import ALPHA, objGame
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.tags import NOBODY, id_text
from xkpal.core.worlds.values import Fields, Value

type Details = dict[str, Any]

TALENTS = {"health": "Talent_HP", "attack": "Talent_Shot", "defense": "Talent_Defense"}
SOULS = {"health": "Rank_HP", "attack": "Rank_Attack", "defense": "Rank_Defence", "work": "Rank_CraftSpeed"}
# The points a player put into something. The save uses the Japanese names.
STATS = {
    "health": "最大HP",
    "stamina": "最大SP",
    "attack": "攻撃力",
    "weight": "所持重量",
    "work": "作業速度",
}
_MOVE, _WORK, _GENDER = "EPalWazaID", "EPalWorkSuitability", "EPalGenderType"
# What an ill or hungry Pal has more than a healthy one.
_ILLS = ("PhysicalHealth", "WorkerSick", "HungerType")
_MOST_NAME, _MOST_POINTS = 24, 65_535
# A player begins with this much health, and gets more with every point.
_PERSON_HEALTH, _POINT_HEALTH = 500, 100


def get(dicFields: Fields, strName: str, varElse: Any = None) -> Any:
    """A plain value, or something else where the save leaves it out."""
    objValue = dicFields.get(strName)
    return varElse if objValue is None or isinstance(objValue.varData, values.Kept) else objValue.varData


def put(dicFields: Fields, strName: str, objNew: Value) -> None:
    """Sets a value. One that is there keeps the form it has in this save, as older worlds use larger numbers."""
    objOld = dicFields.get(strName)
    if objOld is not None and not isinstance(objNew.varData, (dict, list)):
        objNew.strType, objNew.strKind = objOld.strType, objOld.strKind
    dicFields[strName] = objNew


def _small(dicFields: Fields, intValue: int) -> Value:
    """A small number, in the form this save uses."""
    objLevel = dicFields.get("Level")
    return values.number(intValue) if objLevel and objLevel.strType == "IntProperty" else values.small(intValue)


def whole(varValue: Any, intLeast: int, intMost: int, strWhat: str) -> int:
    """A number somebody asked for. One the game does not allow is refused, not quietly bent."""
    if isinstance(varValue, bool) or not isinstance(varValue, int | float) or varValue != int(varValue):
        raise SaveError(f"{strWhat} has to be a whole number.")
    if not intLeast <= varValue <= intMost:
        raise SaveError(f"{strWhat} goes from {intLeast} to {intMost}.")
    return int(varValue)


def _plain_name(varName: Any) -> str:
    """A name somebody typed."""
    strName = " ".join(str(varName).split())
    if len(strName) > _MOST_NAME or not strName.isprintable():
        raise SaveError(f"A name has at most {_MOST_NAME} letters.")
    return strName


def _health_name(dicFields: Fields) -> str:
    """Health was written in capitals before 2026."""
    return "HP" if "HP" in dicFields else "Hp"


def _points(dicFields: Fields) -> dict[str, int]:
    """The points a player put into health, stamina and so on."""
    dicPoints = {
        get(dicOne, "StatusName", ""): get(dicOne, "StatusPoint", 0)
        for dicOne in get(dicFields, "GotStatusPointList", [])
        if isinstance(dicOne, dict)
    }
    return {strName: dicPoints[strGame] for strName, strGame in STATS.items() if strGame in dicPoints}


def _work(dicFields: Fields) -> dict[str, int]:
    """The ranks of work a Pal learned on top of its own."""
    return {
        get(dicOne, "WorkSuitability", "").split("::")[-1]: get(dicOne, "Rank", 0)
        for dicOne in get(dicFields, "GotWorkSuitabilityAddRankList", [])
        if isinstance(dicOne, dict)
    }


def is_alpha(strKind: str) -> bool:
    """Says if an ID is the Alpha of a Pal."""
    return strKind.upper().startswith(ALPHA)


# Reading


def person(dicFields: Fields) -> Details:
    """A player's character."""
    return {
        "name": str(get(dicFields, "NickName", "")),
        "level": get(dicFields, "Level", 1),
        "exp": get(dicFields, "Exp", 0),
        "points": get(dicFields, "UnusedStatusPoint", 0),
        "stats": _points(dicFields),
        "food": round(get(dicFields, "FullStomach", 100.0), 1),
        "health": _health(dicFields),
    }


def _health(dicFields: Fields) -> int:
    """The health somebody has left."""
    dicHealth = get(dicFields, _health_name(dicFields), {})
    return get(dicHealth, "Value", 0) // 1000 if isinstance(dicHealth, dict) else 0


def pal(dicFields: Fields) -> Details:
    """A Pal."""
    strKind = str(get(dicFields, "CharacterID", ""))
    objKind = objGame.kind(strKind)
    intTrust = get(dicFields, "FriendshipPoint", 0)
    return {
        "kind": objKind.strId,
        "species": objKind.strName,
        "elements": objKind.lstElements,
        "name": str(get(dicFields, "NickName", "")),
        "gender": str(get(dicFields, "Gender", "")).split("::")[-1],
        "level": get(dicFields, "Level", 1),
        "exp": get(dicFields, "Exp", 0),
        "stars": max(0, get(dicFields, "Rank", 1) - 1),
        "talents": {strName: get(dicFields, strGame, 0) for strName, strGame in TALENTS.items()},
        "souls": {strName: get(dicFields, strGame, 0) for strName, strGame in SOULS.items()},
        "passives": list(get(dicFields, "PassiveSkillList", [])),
        "moves": [strMove.split("::")[-1] for strMove in get(dicFields, "EquipWaza", [])],
        "known": [strMove.split("::")[-1] for strMove in get(dicFields, "MasteredWaza", [])],
        "trust": intTrust,
        "trust_rank": objGame.trust(intTrust),
        "alpha": is_alpha(strKind),
        "lucky": bool(get(dicFields, "IsRarePal", False)),
        "awake": bool(get(dicFields, "bIsAwakening", False)),
        "work": _work(dicFields),
        "food": round(get(dicFields, "FullStomach", float(objKind.intStomach)), 1),
        "sanity": round(get(dicFields, "SanityValue", 100.0), 1),
        "ill": any(strName in dicFields for strName in _ILLS),
        "health": _health(dicFields),
        "owner": id_text(get(dicFields, "OwnerPlayerUId", NOBODY)),
    }


def odd(dicShown: Details) -> str:
    """Why a Pal cannot exist in an ordinary game, or nothing. What the list does not know is never held against it."""
    objKind = objGame.kind(dicShown["kind"])
    if objKind.intNumber < 0 and not objKind.blnPerson:
        return ""
    lstWhy = []
    if game.never_caught(dicShown["kind"]):
        lstWhy.append("It can't be caught in the game.")
    if dicShown["level"] > game.MOST_LEVEL:
        lstWhy.append(f"Level {dicShown['level']} is above {game.MOST_LEVEL}.")
    if max(dicShown["talents"].values()) > game.MOST_TALENT:
        lstWhy.append(f"A talent is above {game.MOST_TALENT}.")
    if max(dicShown["souls"].values()) > game.MOST_SOUL:
        lstWhy.append(f"A soul upgrade is above {game.MOST_SOUL}.")
    if dicShown["stars"] > game.MOST_STARS:
        lstWhy.append(f"More than {game.MOST_STARS} stars.")
    if len(dicShown["passives"]) > game.MOST_PASSIVES:
        lstWhy.append(f"More than {game.MOST_PASSIVES} passive skills.")
    if len(dicShown["moves"]) > game.MOST_MOVES:
        lstWhy.append(f"More than {game.MOST_MOVES} attacks at once.")
    if dicShown["alpha"] and not objKind.blnAlpha:
        lstWhy.append(f"There is no Alpha of {objKind.strName}.")
    return " ".join(lstWhy)


# Changing: one small function for each word


def _set_level(dicFields: Fields, varLevel: Any) -> None:
    """The level, with the experience that belongs to it. Experience that already fits stays."""
    blnPerson = bool(get(dicFields, "IsPlayer", False))
    intLevel = whole(varLevel, 1, game.MOST_LEVEL, "The level")
    intExp = get(dicFields, "Exp", 0)
    if objGame.level(intExp, blnPerson=blnPerson) != intLevel:
        put(dicFields, "Exp", values.number(objGame.exp(intLevel, blnPerson=blnPerson), blnLong=True))
    put(dicFields, "Level", _small(dicFields, intLevel))


def _set_name(dicFields: Fields, varName: Any) -> None:
    """The name. The game keeps a second one, with bad words taken out."""
    strName = _plain_name(varName)
    if get(dicFields, "IsPlayer", False) and not strName:
        raise SaveError("A player needs a name.")
    for strField in ("NickName", "FilteredNickName"):
        if strField == "NickName" or strField in dicFields:
            put(dicFields, strField, values.words(strName))


def _set_kind(dicFields: Fields, varKind: Any) -> None:
    """Makes another Pal of it. It stays an Alpha if it was one and the new one has any."""
    objKind = objGame.kind(str(varKind))
    if objKind.intNumber < 0 or objKind.blnPerson:
        raise SaveError("This Pal is not known.")
    blnAlpha = is_alpha(get(dicFields, "CharacterID", "")) and objKind.blnAlpha
    put(dicFields, "CharacterID", values.name(ALPHA * blnAlpha + objKind.strId))
    # A look belongs to one kind of Pal only.
    for strName in ("SkinName", "SkinAppliedCharacterId"):
        dicFields.pop(strName, None)


def _set_alpha(dicFields: Fields, varOn: Any) -> None:
    """Makes an Alpha of a Pal, or an ordinary one."""
    objKind = objGame.kind(get(dicFields, "CharacterID", ""))
    if varOn and not objKind.blnAlpha:
        raise SaveError(f"There is no Alpha of {objKind.strName}.")
    put(dicFields, "CharacterID", values.name(ALPHA * bool(varOn) + objKind.strId))
    if not varOn and get(dicFields, "IsRarePal", False):
        put(dicFields, "IsRarePal", values.flag(False))


def _set_lucky(dicFields: Fields, varOn: Any) -> None:
    """Makes a Pal Lucky. The game writes those as an Alpha with a mark."""
    if varOn:
        _set_alpha(dicFields, True)
    put(dicFields, "IsRarePal", values.flag(bool(varOn)))


def _set_gender(dicFields: Fields, varGender: Any) -> None:
    """Male or female."""
    if varGender not in {"Male", "Female"}:
        raise SaveError("A Pal is male or female.")
    put(dicFields, "Gender", values.choice(_GENDER, varGender))


def _set_stars(dicFields: Fields, varStars: Any) -> None:
    """The stars a Pal gets when others are given to it."""
    put(dicFields, "Rank", _small(dicFields, whole(varStars, 0, game.MOST_STARS, "The number of stars") + 1))


def _set_each(dicNames: Mapping[str, str], intMost: int, strWhat: str) -> Callable[[Fields, Any], None]:
    """Several small numbers that belong together."""

    def setter(dicFields: Fields, varWanted: Any) -> None:
        """Sets those that are named."""
        for strName, varValue in dict(varWanted).items():
            if strName not in dicNames:
                raise SaveError(f"{strWhat} has no part called {strName}.")
            put(dicFields, dicNames[strName], _small(dicFields, whole(varValue, 0, intMost, strWhat)))

    return setter


def _known(lstWanted: Any, setKnown: Mapping[str, Any], lstOld: list[str], intMost: int, strWhat: str) -> list[str]:
    """A list of the game's own names, each once. What was there already may stay, also when it is not known here."""
    lstNames = list(dict.fromkeys(str(varOne) for varOne in lstWanted))
    if len(lstNames) > max(intMost, len(lstOld)):
        raise SaveError(f"A Pal has at most {intMost} {strWhat}.")
    for strName in lstNames:
        if strName not in setKnown and strName not in lstOld:
            raise SaveError(f"Palworld has no {strName}.")
    return lstNames


def _set_passives(dicFields: Fields, varWanted: Any) -> None:
    """The passive skills."""
    lstOld = list(get(dicFields, "PassiveSkillList", []))
    lstNew = _known(varWanted, objGame.dicAll["passives"], lstOld, game.MOST_PASSIVES, "passive skills")
    put(dicFields, "PassiveSkillList", values.names(lstNew))


def _set_moves(dicFields: Fields, varWanted: Any) -> None:
    """The attacks in use. A Pal knows every attack it uses."""
    lstOld = [strMove.split("::")[-1] for strMove in get(dicFields, "EquipWaza", [])]
    lstNew = _known(varWanted, objGame.dicAll["moves"], lstOld, game.MOST_MOVES, "attacks at once")
    put(dicFields, "EquipWaza", values.choices([f"{_MOVE}::{strMove}" for strMove in lstNew]))
    lstKnown = list(get(dicFields, "MasteredWaza", []))
    lstMore = [f"{_MOVE}::{strMove}" for strMove in lstNew if f"{_MOVE}::{strMove}" not in lstKnown]
    put(dicFields, "MasteredWaza", values.choices(lstKnown + lstMore))


def _set_trust(dicFields: Fields, varPoints: Any) -> None:
    """How much a Pal trusts its owner."""
    lstTrust = objGame.dicAll["trust"]
    intMost = max(lstTrust[-1][1], get(dicFields, "FriendshipPoint", 0))
    put(dicFields, "FriendshipPoint", values.number(whole(varPoints, lstTrust[0][1], intMost, "Trust")))


def _set_awake(dicFields: Fields, varOn: Any) -> None:
    """Wakes the hidden strength of a Pal."""
    put(dicFields, "bIsAwakening", values.flag(bool(varOn)))


def _set_work(dicFields: Fields, varWanted: Any) -> None:
    """The ranks of work on top of the Pal's own."""
    dicWork = _work(dicFields)
    for strWork, varRank in dict(varWanted).items():
        if strWork not in objGame.dicAll["work"]:
            raise SaveError(f"Palworld has no {strWork}.")
        dicWork[strWork] = whole(varRank, 0, game.MOST_WORK, "A rank of work")
    lstWork = [
        {"WorkSuitability": values.choice(_WORK, strWork), "Rank": values.number(intRank)}
        for strWork, intRank in dicWork.items()
        if intRank
    ]
    strList = "GotWorkSuitabilityAddRankList"
    if lstWork:
        put(dicFields, strList, values.groups(strList, "PalWorkSuitabilityInfo", lstWork))
    else:
        dicFields.pop(strList, None)


def _set_points(dicFields: Fields, varPoints: Any) -> None:
    """The points a player has not used yet."""
    objNew = Value("UInt16Property", whole(varPoints, 0, _MOST_POINTS, "The number of free points"))
    put(dicFields, "UnusedStatusPoint", objNew)


def _set_stats(dicFields: Fields, varWanted: Any) -> None:
    """The points a player put into something."""
    lstStats = get(dicFields, "GotStatusPointList", [])
    for strName, varPoints in dict(varWanted).items():
        intPoints = whole(varPoints, 0, 999, "The number of points")
        for dicOne in lstStats:
            if isinstance(dicOne, dict) and get(dicOne, "StatusName") == STATS.get(strName):
                put(dicOne, "StatusPoint", values.number(intPoints))
                break
        else:
            raise SaveError(f"This player has no points for {strName}.")


def _heal(dicFields: Fields, varOn: Any) -> None:
    """Makes somebody healthy, fed and calm."""
    if not varOn:
        return
    for strName in _ILLS:
        dicFields.pop(strName, None)
    if get(dicFields, "IsPlayer", False):
        put(dicFields, "FullStomach", values.decimal(100.0))
        intFull = _PERSON_HEALTH + _POINT_HEALTH * _points(dicFields).get("health", 0)
    else:
        objKind = objGame.kind(get(dicFields, "CharacterID", ""))
        put(dicFields, "FullStomach", values.decimal(float(objKind.intStomach)))
        put(dicFields, "SanityValue", values.decimal(100.0))
        intFull = _full(dicFields)
    if intFull > _health(dicFields):
        dicFields[_health_name(dicFields)] = values.fixed(intFull)


def _full(dicFields: Fields) -> int:
    """The most health a Pal can have. Zero for one this list does not know."""
    dicNow, objKind = pal(dicFields), objGame.kind(get(dicFields, "CharacterID", ""))
    if not objKind.intHealth:
        return 0
    return objGame.health(
        objKind,
        dicNow["level"],
        dicNow["talents"]["health"],
        dicNow["souls"]["health"],
        dicNow["stars"] + 1,
        dicNow["trust_rank"],
    )


def _fit_health(dicFields: Fields, intBefore: int) -> None:
    """A healthy Pal stays healthy when its most changes, and nobody has more than that."""
    intNow, intFull = _health(dicFields), _full(dicFields)
    if intFull and intFull != intBefore and (intNow > intFull or intNow >= intBefore > 0):
        dicFields[_health_name(dicFields)] = values.fixed(intFull)


# What is on or off, and nothing in between.
_SWITCHES = frozenset(["alpha", "lucky", "awake", "heal"])
_BOTH = {"level": _set_level, "name": _set_name, "heal": _heal}
_PERSON = _BOTH | {"points": _set_points, "stats": _set_stats}
_PAL = _BOTH | {
    "kind": _set_kind,
    "alpha": _set_alpha,
    "lucky": _set_lucky,
    "gender": _set_gender,
    "stars": _set_stars,
    "talents": _set_each(TALENTS, game.MOST_TALENT, "A talent"),
    "souls": _set_each(SOULS, game.MOST_SOUL, "A soul upgrade"),
    "passives": _set_passives,
    "moves": _set_moves,
    "trust": _set_trust,
    "awake": _set_awake,
    "work": _set_work,
}


def change(dicFields: Fields, dicWanted: Details) -> None:
    """Changes what is named. The kind goes first and healing last, as they depend on each other."""
    blnPerson = bool(get(dicFields, "IsPlayer", False))
    dicSetters = _PERSON if blnPerson else _PAL
    intBefore = 0 if blnPerson else _full(dicFields)
    for strName in dicWanted:
        if strName not in dicSetters:
            raise SaveError(f"{strName} cannot be changed.")
        # A browser can send anything, and the word "no" would count as yes.
        typNeeded = str if strName == "name" else bool if strName in _SWITCHES else object
        if not isinstance(dicWanted[strName], typNeeded):
            raise SaveError(f"{strName} cannot be changed.")
    for strName, fncSet in sorted(dicSetters.items(), key=lambda tupOne: (tupOne[0] != "kind", tupOne[0] == "heal")):
        if strName in dicWanted:
            fncSet(dicFields, dicWanted[strName])
    if not blnPerson:
        _fit_health(dicFields, intBefore)
