"""Makes the small list of Palworld's own names and numbers that the save editor needs.

    python tools/game_data.py FOLDER

FOLDER is ``resources/game_data`` of PalworldSaveTools (MIT license), which reads the game's own tables after each
update. Only what the editor uses is taken: names, kinds, limits, and one line about each passive skill. No pictures.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

TARGET = Path(__file__).resolve().parent.parent / "src" / "xkpal" / "assets" / "game.json"
# Beginnings of names that belong to one place or one fight, and not to a Pal somebody can own.
_STAGED = ("GYM_", "RAID_", "SUMMON_", "PREDATOR_", "QUEST_", "POLICE_", "BOSS_")
_NOTHING = {"", "None", "---", "-"}

_LESS = re.compile("reduction|penalty|extension", re.IGNORECASE)
# An item the game never shows has no name, only its ID: letters run together, a line under the letters, or a number.
_UNNAMED = re.compile(r"_|[a-z][A-Z]|[a-z]\d+$")
# These kinds have no name in the tables.
_KINDS = {"SpecialWeapon": "Sphere", "Ammo": "Ammo", "Blueprint": "Schematic"}
# The second or third of the same kind.
_RANK = re.compile(r"([23])$")
_OTHER = re.compile(r"\{Group_[^}]*\}")


def _load(pthFolder: Path, strName: str) -> Any:
    """One of the tables."""
    return json.loads((pthFolder / f"{strName}.json").read_text(encoding="utf-8"))


def _pals(dicTables: dict[str, Any], dicMoves: dict[str, Any]) -> dict[str, Any]:
    """Every Pal: name, number, elements, health, trust, stomach, and what it is good at."""
    dicPals = {}
    setAlphas = {dicOne["asset"][5:].lower() for dicOne in dicTables["pals"] if dicOne["asset"].upper().startswith("BOSS_")}
    for dicOne in dicTables["pals"]:
        strId, dicStats = dicOne["asset"], dicOne["stats"]
        if strId.upper().startswith(_STAGED) or dicOne["name"] in _NOTHING:
            continue
        dicPals[strId] = {
            "name": dicOne["name"],
            "number": dicStats.get("zukan_index", -1),
            "elements": [strKind for strKind in dicOne.get("elements", {}) if strKind not in _NOTHING],
            "health": dicOne.get("scaling", dicStats).get("hp", 0),
            "trust": dicOne.get("friendship_hp", 0),
            "stomach": dicStats.get("max_full_stomach", 100),
            "work": {strWork: intRank for strWork, intRank in dicOne.get("work_suitabilities", {}).items() if intRank},
            "moves": sorted({dicMove["WazaID"].split("::")[-1] for dicMove in dicMoves.get(strId, [])}),
            "alpha": strId.lower() in setAlphas,
        }
    return dict(sorted(dicPals.items(), key=lambda tupOne: tupOne[1]["name"].lower()))


def _items(dicTables: dict[str, Any]) -> dict[str, Any]:
    """Every item with a name of its own: name, kind, largest stack, and what wears out."""
    dicItems = {}
    for dicOne in dicTables["items"]:
        strKind = dicOne["type_a_display"] or _KINDS.get(dicOne["type_a"].split("::")[-1], "")
        if dicOne["name"] in _NOTHING or not strKind or "_" in dicOne["name"] or "en_text" in dicOne["name"]:
            continue
        if dicOne["name"] == dicOne["asset"] and _UNNAMED.search(dicOne["name"]):
            continue
        if dicOne["asset"].startswith("PalSummon_"):
            strKind = "Material"
        dicWears = dicTables["items_dynamic"].get(dicOne["asset"], {}).get("dynamic", {})
        dicItems[dicOne["asset"]] = {
            "name": dicOne["name"],
            "kind": strKind,
            "rarity": dicOne["rarity"],
            "most": dicOne["max_stack"],
        } | ({"wears": dicWears["type"], "lasts": dicWears["durability"]} if dicWears else {})
    # The best plans of hats were named by a machine in the tables. Their name follows from the plain one.
    for strId, dicOne in dicItems.items():
        if strId.startswith("Blueprint_Head0") and (dicPlain := dicItems.get(f"{strId[:-1]}1")):
            dicOne["name"] = f"{dicPlain['name'][:-1]}{strId[-1]}"
            if strId.endswith("_5"):
                dicOne["old"] = True
        # Palworld 1.0 took "+1" and "+2" of an accessory out of the game. Old worlds still have some.
        if dicOne["kind"] == "Accessory" and (mchRank := _RANK.search(strId)) and f"{strId[:-1]}1" in dicItems:
            dicOne |= {"name": f"{dicOne['name']} +{int(mchRank[1]) - 1}", "old": True}
    return dict(sorted(dicItems.items(), key=lambda tupOne: (tupOne[1]["name"].lower(), tupOne[1]["rarity"])))


def _effect(dicOne: dict[str, Any]) -> str:
    """What a passive skill does, in one line and with its numbers in it."""
    strWhat = ""
    for strLine in filter(None, map(str.strip, dicOne["description"].splitlines())):
        strWhat += (" " if strWhat.endswith((".", ",")) else ", ") * bool(strWhat) + strLine
        for intNumber in range(1, 5):
            strMark, dblValue = f"{{EffectValue{intNumber}}}", dicOne[f"effect{intNumber}"]
            # Where the text already says plus or less, the number has no sign of its own.
            blnSaid = f"+{strMark}" in strLine or _LESS.search(strLine)
            strWhat = strWhat.replace(strMark, f"{abs(dblValue) if blnSaid else dblValue:g}")
    # Some numbers belong to another skill, which is not in this table.
    return _OTHER.sub("?", strWhat)


def _passives(lstPassives: list[dict[str, Any]]) -> dict[str, Any]:
    """The passive skills a Pal can have: name, rank, and whether a Pal can be born with it."""
    return {
        dicOne["asset"]: {
            "name": dicOne["name"],
            "rank": dicOne["rank"],
            "what": _effect(dicOne),
            "born": bool(dicOne["add_pal"] or dicOne["add_rare_pal"] or dicOne["add_world_tree_pal"]),
        }
        for dicOne in sorted(lstPassives, key=lambda dicOne: dicOne["name"].lower())
        if dicOne["category"].endswith("::SortDisplayable")
        and (dicOne["name"] != dicOne["asset"] or "_" not in dicOne["asset"])
    }


def _moves(lstMoves: list[dict[str, Any]]) -> dict[str, Any]:
    """The attacks: name, element and power."""
    return {
        dicOne["asset"]: {"name": dicOne["name"], "element": dicOne["element"], "power": dicOne["power"]}
        for dicOne in sorted(lstMoves, key=lambda dicOne: dicOne["name"].lower())
        if dicOne["name"] not in _NOTHING and (dicOne["name"] != dicOne["asset"] or "_" not in dicOne["asset"])
    }


def _buildings(lstBuildings: list[dict[str, Any]]) -> dict[str, str]:
    """What people build, except walls and floors, which hold nothing: only the name."""
    return {
        dicOne["asset"]: dicOne["name"]
        for dicOne in sorted(lstBuildings, key=lambda dicOne: dicOne["name"].lower())
        if dicOne["type_a"] and not dicOne["type_a"].endswith(("::Foundation", "::Light")) and dicOne["name"] not in _NOTHING
    }


def make(pthFolder: Path) -> dict[str, Any]:
    """Everything together."""
    dicLevels = _load(pthFolder, "pal_exp_table")
    lstLevels = [dicLevels[strLevel] for strLevel in sorted(dicLevels, key=int)]
    dicCharacters, dicSkills = _load(pthFolder, "characters"), _load(pthFolder, "skills")
    return {
        "pals": _pals(dicCharacters, _load(pthFolder, "pals_learnset")["learnset"]),
        "people": {dicOne["asset"]: dicOne["name"] for dicOne in dicCharacters["npcs"] if dicOne["name"] not in _NOTHING},
        "items": _items(_load(pthFolder, "items")),
        "passives": _passives(dicSkills["passives"]),
        "moves": _moves(dicSkills["skills"]),
        "work": {dicOne["id"]: dicOne["display_name"] for dicOne in _load(pthFolder, "work_suitability")["work_types"]},
        "buildings": _buildings(_load(pthFolder, "world")["structures"]),
        "person_exp": [dicOne["TotalEXP"] for dicOne in lstLevels],
        "pal_exp": [dicOne["PalTotalEXP"] for dicOne in lstLevels],
        "trust": sorted(
            [dicOne["FriendshipRank"], dicOne["RequiredPoint"]] for dicOne in _load(pthFolder, "friendship").values()
        ),
    }


if __name__ == "__main__":
    dicGame = make(Path(sys.argv[1]))
    TARGET.write_text(
        json.dumps(dicGame, ensure_ascii=False, indent=None, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
    )
    for strPart, varPart in dicGame.items():
        print(strPart, len(varPart))
