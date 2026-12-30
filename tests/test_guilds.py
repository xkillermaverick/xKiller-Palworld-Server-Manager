"""Guilds and the chests of a base in the save editor, on real worlds from before and after guilds got roles."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from xkpal.core.worlds.chests import GUILD_CHEST
from xkpal.core.worlds.edit import WorldEdit
from xkpal.core.worlds.editing import Session
from xkpal.core.worlds.groups import Member
from xkpal.core.worlds.guilds import Guild, write
from xkpal.core.worlds.people import LEVEL
from xkpal.core.worlds.savefile import SaveError, open_file
from xkpal.core.worlds.splice import Splice
from xkpal.core.worlds.tags import id_bytes

WORLDS = Path(__file__).parent / "worlds"


@pytest.fixture(params=["small", "now"])
def world(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    """A copy of a real world with one guild of one player: from an old Palworld, and as 1.1.1 saved it."""
    return Path(shutil.copytree(WORLDS / request.param, tmp_path / "world"))


def only(objEdit: WorldEdit) -> Guild:
    """The one guild there is."""
    (objGuild,) = objEdit.objNow.dicGuilds.values()
    return objGuild


def test_a_guild_gets_another_name_and_level(world: Path) -> None:
    """A longer name moves everything behind it, and the world still says the rest as before."""
    objEdit = WorldEdit(world)
    objGuild = only(objEdit)
    assert (objGuild.strName, objGuild.intLevel) == ("Local Loot Goblins", 1)
    assert [strName for _strId, strName in objGuild.tupMembers] == ["Deathsnacks"]
    for strName in ("The much longer name of 日本語", "x"):
        objEdit = WorldEdit(world)
        objEdit.apply({"do": "guild", "id": objGuild.strId, "set": {"name": f"  {strName} ", "level": 20}})
        objEdit.write(world)
        objNow = only(WorldEdit(world))
        assert (objNow.strName, objNow.intLevel, objNow.strLeader) == (strName, 20, objGuild.strLeader)


@pytest.mark.parametrize(
    "dicSet",
    [
        {"name": ""},
        {"name": "x" * 33},
        {"name": 5},
        {"level": 0},
        {"level": 36},
        {"level": True},
        {"leader": "A" * 32},
        {"bases": 3},
    ],
)
def test_what_no_guild_can_be(dicSet: dict[str, object]) -> None:
    """Whatever the game does not allow is refused, and nothing is left half done."""
    objEdit = WorldEdit(WORLDS / "now")
    objGuild = only(objEdit)
    with pytest.raises(SaveError):
        objEdit.apply({"do": "guild", "id": objGuild.strId, "set": dicSet})
    assert only(objEdit) == objGuild
    assert not objEdit.lstChanges


def test_another_leader_gets_the_role_too() -> None:
    """The one who led becomes the deputy, so that a guild never has two leaders."""
    objEdit = WorldEdit(WORLDS / "now")
    objGuild, bytData = only(objEdit), objEdit.objSave.bytData
    objFirst = objGuild.objAt.lstMembers[0]
    assert bytData[objFirst.intRoleAt] == 1
    # The world has one player only. The second one's role is put behind the first one's.
    intLast = objFirst.intRoleAt + 1
    strOther = "0" * 31 + "7"
    objGuild.objAt.lstMembers.append(Member(id_bytes(strOther), "Other", 0, intLast))
    objNew = Guild(objGuild.strId, objGuild.strName, strOther, 1, objGuild.tupMembers, objGuild.objAt, objGuild.lstSizes)
    objSplice = Splice(bytData)
    write(objSplice, {objGuild.strId: objGuild}, {objGuild.strId: objNew})
    bytNew = objSplice.done()
    assert len(bytNew) == len(bytData)
    assert bytNew[objGuild.objAt.intLeaderAt : objGuild.objAt.intLeaderAt + 16] == id_bytes(strOther)
    assert (bytNew[objFirst.intRoleAt], bytNew[intLast]) == (2, 1)


def test_the_chests_of_a_base(world: Path) -> None:
    """What was built at the base is found with its name, treasure around it is not, and an item in it is saved."""
    objEdit = WorldEdit(world)
    objSession = Session(None, objEdit, world)  # type: ignore[arg-type]
    strBox = objEdit.lstBases[0].strBox
    dicChests = dict(objSession.chests(strBox))
    blnShared = any(objChest.strKind == GUILD_CHEST for objChest in objEdit.lstChests)
    assert list(dicChests) == ["Workbench"] + ["Guild Chest"] * blnShared
    assert objSession.chests("nobody's") == []
    for objStore in dicChests.values():
        objEdit.apply({"do": "item", "in": objStore.strId, "item": "Wood", "count": 77})
    objEdit.write(world)
    objAgain = Session(None, WorldEdit(world), world)  # type: ignore[arg-type]
    for _strName, objStore in objAgain.chests(strBox):
        assert [(objStack.strItem, objStack.intCount) for objStack in objStore.dicStacks.values()] == [("Wood", 77)]
    assert open_file(world / LEVEL).bytData != objEdit.objSave.bytData


def test_two_of_a_kind_get_a_number() -> None:
    """Nobody could tell two wooden chests apart otherwise."""
    objEdit = WorldEdit(WORLDS / "small")
    objSession = Session(None, objEdit, WORLDS)  # type: ignore[arg-type]
    objEdit.lstChests *= 2
    assert [strName for strName, _objStore in objSession.chests(objEdit.lstBases[0].strBox)] == [
        "Workbench 1",
        "Workbench 2",
    ]
