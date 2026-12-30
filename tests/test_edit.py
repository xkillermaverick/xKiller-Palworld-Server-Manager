"""Checks the save editor's engine on three real worlds: reading, every change, writing, and what must stay as it was."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog

from conftest import Bench, spin, until
from xkpal.core import backup
from xkpal.core.worlds import beings, editing, sources, values
from xkpal.core.worlds.edit import Being, WorldEdit
from xkpal.core.worlds.game import MOST_LEVEL, objGame
from xkpal.core.worlds.goods import Stack
from xkpal.core.worlds.people import LEVEL
from xkpal.core.worlds.savefile import SaveError, open_file
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.splice import Splice
from xkpal.core.worlds.tools import Target
from xkpal.ui.widgets import Ask
from xkpal.ui.worldedit import pickers
from xkpal.ui.worldedit.palsheet import PalSheet
from xkpal.ui.worldedit.pickers import Pick, PickItem
from xkpal.ui.worldedit.screen import newborn
from xkpal.ui.worldedit.tiles import ItemPaint, Tiles, say_item

WORLDS = Path(__file__).parent / "worlds"


@pytest.fixture(params=["small", "now"])
def world(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    """A copy of a real world with one player and a few Pals: from an old Palworld, and as 1.1.1 saved it."""
    return Path(shutil.copytree(WORLDS / request.param, tmp_path / "world"))


def pals(objEdit: WorldEdit) -> list[Being]:
    """All Pals of a world."""
    return [objOne for objOne in objEdit.objNow.dicBeings.values() if not objOne.blnPerson]


def again(objEdit: WorldEdit, pthWorld: Path) -> WorldEdit:
    """Writes the changes, and opens the world once more."""
    objEdit.write(pthWorld)
    return WorldEdit(pthWorld)


# Values


def test_values_are_written_as_they_were_read() -> None:
    """Every player and Pal, taken apart and put together again, gives the same bytes."""
    for strName in ("small", "unicode", "now"):
        objEdit = WorldEdit(WORLDS / strName)
        bytData = objEdit.objSave.bytData
        for objBeing in objEdit.objNow.dicBeings.values():
            dicPair, intNext = values.take_apart(bytData, objBeing.intStart, objBeing.intEnd)
            bytPair = values.write_fields(dicPair)
            assert bytPair == bytes(bytData[objBeing.intStart : intNext])


@pytest.mark.parametrize("strText", ["", "Maverick", "Größe", "日本語", "🤬🇺🇸"])
def test_text_of_every_kind(strText: str) -> None:
    """The game writes plain letters in one way and all others in another."""
    bytText = values.text(strText)
    assert values.text_at(bytText, 0) == (strText, len(bytText))


def test_a_splice_changes_sizes_and_counts() -> None:
    """Several pieces are put in at once, given by where they were before."""
    objSplice = Splice(bytearray(b"\x02\x00\x00\x00abcdef"))
    objSplice.put(4, 6, b"XYZ", ())
    objSplice.put(8, 9, b"", ())
    objSplice.count(0, 5)
    assert objSplice.done() == b"\x07\x00\x00\x00XYZcdf"


# Changes


def test_a_world_nobody_changed_stays_the_same() -> None:
    """Without a change not one byte is different."""
    for strName in ("small", "unicode", "now"):
        objEdit = WorldEdit(WORLDS / strName)
        assert objEdit.written() == open_file(WORLDS / strName / LEVEL).bytData


def test_a_pal_is_changed_and_read_again(world: Path) -> None:
    """Everything the editor offers for a Pal is in the save afterwards, and nobody else is different."""
    objEdit = WorldEdit(world)
    objPal, objOther = pals(objEdit)
    dicWish: dict[str, Any] = {
        "name": "Größe 日本",
        "level": 50,
        "gender": "Male",
        "stars": 4,
        "talents": {"health": 100, "attack": 90, "defense": 80},
        "souls": {"work": 5},
        "passives": ["Legend"],
        "moves": ["AcidRain"],
        "alpha": True,
        "work": {"Handcraft": 2},
    }
    objEdit.apply({"do": "pal", "id": objPal.strId, "set": dicWish | {"heal": True}})
    objSeen = again(objEdit, world)
    dicSeen = objSeen.objNow.dicBeings[objPal.strId].dicShown
    for strName, varWish in dicWish.items():
        varSeen = dicSeen[strName]
        assert (varSeen | varWish if isinstance(varWish, dict) else varWish) == varSeen, strName
    assert dicSeen["exp"] == objGame.exp(50, blnPerson=False)
    assert "AcidRain" in dicSeen["known"]
    assert not dicSeen["ill"]
    assert dicSeen["sanity"] == 100
    assert objSeen.objNow.dicBeings[objOther.strId].dicShown == objOther.dicShown


@pytest.mark.parametrize(
    ("dicSet", "strWhy"),
    [
        ({"level": MOST_LEVEL + 1}, "The level"),
        ({"level": "many"}, "The level"),
        ({"stars": 5}, "stars"),
        ({"talents": {"health": 101}}, "talent"),
        ({"talents": {"luck": 1}}, "luck"),
        ({"passives": ["Legend", "Rare", "Nocturnal", "Deffence_up3", "ElementBoost_Fire_2_PAL"]}, "at most 4"),
        ({"passives": ["Nonsense"]}, "Nonsense"),
        ({"moves": ["Nonsense"]}, "Nonsense"),
        ({"kind": "Nonsense"}, "not known"),
        ({"gender": "Both"}, "male or female"),
        ({"owner": "me"}, "owner"),
    ],
)
def test_impossible_wishes_change_nothing(dicSet: dict[str, Any], strWhy: str) -> None:
    """A wish the game does not allow is refused with a reason, and the world is as it was."""
    objEdit = WorldEdit(WORLDS / "small")
    objPal = pals(objEdit)[0]
    with pytest.raises(SaveError, match=strWhy):
        objEdit.apply({"do": "pal", "id": objPal.strId, "set": {"name": "Not kept", **dicSet}})
    assert objEdit.objNow == objEdit.objFirst
    assert not objEdit.lstChanges


def test_unknown_changes_are_refused() -> None:
    """The control panel sends changes too, so anything may come."""
    objEdit = WorldEdit(WORLDS / "small")
    for dicWrong in ({}, {"do": "explode"}, {"do": "pal"}, {"do": "pal", "id": "x", "set": {}}, {"do": "item", "in": "x"}):
        with pytest.raises(SaveError):
            objEdit.apply(dicWrong)
    assert objEdit.objNow == objEdit.objFirst


def test_pals_are_added_copied_moved_and_removed(world: Path) -> None:
    """New Pals belong to the owner of the box, and boxes, Pals and guild agree with each other."""
    objEdit = WorldEdit(world)
    (objFolk,) = objEdit.objNow.dicFolks.values()
    objFirst, objSecond = pals(objEdit)
    dicAdded = objEdit.apply({"do": "add", "to": objFolk.strPalbox, "set": {"kind": "Anubis", "level": 30}})
    dicCopied = objEdit.apply({"do": "clone", "id": objFirst.strId, "times": 3, "to": objFolk.strPalbox})
    objEdit.apply({"do": "move", "id": objFirst.strId, "to": objFolk.strPalbox})
    objEdit.apply({"do": "remove", "id": objSecond.strId})
    objSeen = again(objEdit, world)
    lstIds = [objPal.strId for objPal in objSeen.pals_in(objFolk.strPalbox)]
    assert set(lstIds) == {*dicAdded["made"], *dicCopied["made"], objFirst.strId}
    assert objSecond.strId not in objSeen.objNow.dicBeings
    objNew = objSeen.objNow.dicBeings[dicAdded["made"][0]]
    assert objNew.dicShown["species"] == "Anubis"
    assert objNew.dicShown["owner"] == objFolk.strId
    assert objNew.dicShown["passives"] == []
    assert objNew.strGroup == objSeen.body(objFolk.strId).strGroup
    assert not beings.odd(objNew.dicShown)


def test_a_full_box_takes_nobody() -> None:
    """A team has five places."""
    objEdit = WorldEdit(WORLDS / "small")
    (objFolk,) = objEdit.objNow.dicFolks.values()
    with pytest.raises(SaveError, match="no room"):
        objEdit.apply({"do": "clone", "id": pals(objEdit)[0].strId, "times": 9, "to": objFolk.strTeam})
    assert objEdit.objNow == objEdit.objFirst


def test_a_player_and_the_bags(world: Path) -> None:
    """Some of a player is in the world, some in a file of their own. Both are written."""
    objEdit = WorldEdit(world)
    (objFolk,) = objEdit.objNow.dicFolks.values()
    strBag = objFolk.dicBags["bag"]
    intFirst = min(objEdit.objNow.dicStores[strBag].dicStacks)
    dicSet = {"name": "Maverick", "level": 20, "points": 7, "technology": 50, "ancient": 9, "stats": {"weight": 4}}
    objEdit.apply({"do": "player", "id": objFolk.strId, "set": dicSet})
    objEdit.apply({"do": "item", "in": strBag, "place": 20, "item": "Wood", "count": 500})
    objEdit.apply({"do": "item", "in": strBag, "place": intFirst, "count": 0})
    objSeen = again(objEdit, world)
    dicSeen = objSeen.body(objFolk.strId).dicShown
    assert (dicSeen["name"], dicSeen["level"], dicSeen["points"], dicSeen["stats"]["weight"]) == ("Maverick", 20, 7, 4)
    assert objSeen.objNow.dicFolks[objFolk.strId].dicPoints == {"technology": 50, "ancient": 9}
    dicStacks = objSeen.objNow.dicStores[strBag].dicStacks
    assert (dicStacks[20].strItem, dicStacks[20].intCount) == ("Wood", 500)
    assert intFirst not in dicStacks


def test_an_old_world_takes_no_new_weapons() -> None:
    """Weapons were written differently before 2025. The editor says what to do instead of guessing."""
    objEdit = WorldEdit(WORLDS / "small")
    (objFolk,) = objEdit.objNow.dicFolks.values()
    with pytest.raises(SaveError, match="older Palworld"):
        objEdit.apply({"do": "item", "in": objFolk.dicBags["bag"], "item": "AssaultRifle_Default1"})


def test_a_new_weapon_wears_out_and_is_repaired(tmp_path: Path) -> None:
    """In the newest format, weapons and armor have a condition of their own. New ones are whole."""
    pthWorld = Path(shutil.copytree(WORLDS / "now", tmp_path / "world"))
    objEdit = WorldEdit(pthWorld)
    (objFolk,) = objEdit.objNow.dicFolks.values()
    strBag = objFolk.dicBags["bag"]
    for intPlace, strItem in ((20, "AssaultRifle_Default1"), (21, "ClothArmor")):
        objEdit.apply({"do": "item", "in": strBag, "place": intPlace, "item": strItem, "count": 1})
    objSeen = again(objEdit, pthWorld)
    dicStacks = objSeen.objNow.dicStores[strBag].dicStacks
    assert [dicStacks[intPlace].strItem for intPlace in (20, 21)] == ["AssaultRifle_Default1", "ClothArmor"]
    assert dicStacks[20].strThing != dicStacks[21].strThing
    assert objSeen.written() == open_file(pthWorld / LEVEL).bytData


def test_the_last_change_is_taken_back() -> None:
    """One step after the other, back to the beginning."""
    objEdit = WorldEdit(WORLDS / "small")
    strId = pals(objEdit)[0].strId
    for intLevel in (10, 20):
        objEdit.apply({"do": "pal", "id": strId, "set": {"level": intLevel}})
    objEdit.take_back()
    assert objEdit.objNow.dicBeings[strId].dicShown["level"] == 10
    objEdit.take_back()
    objEdit.take_back()
    assert objEdit.objNow == objEdit.objFirst


def test_changes_are_made_again_on_a_newer_world(world: Path, tmp_path: Path) -> None:
    """The world goes on while somebody edits. What is not possible any more is said, the rest is done."""
    objEdit = WorldEdit(world)
    objFirst, objSecond = pals(objEdit)
    objEdit.apply({"do": "pal", "id": objFirst.strId, "set": {"level": 40}})
    objEdit.apply({"do": "pal", "id": objSecond.strId, "set": {"level": 41}})
    pthNewer = Path(shutil.copytree(world, tmp_path / "newer"))
    objSold = WorldEdit(pthNewer)
    objSold.apply({"do": "remove", "id": objSecond.strId})
    objSold.write(pthNewer)
    objAgain, lstLeft = editing.redo(pthNewer, objEdit.lstChanges)
    assert objAgain.objNow.dicBeings[objFirst.strId].dicShown["level"] == 40
    assert len(lstLeft) == 1
    assert editing.told(1, lstLeft)[1].startswith("1 change not possible any more")


def test_what_cannot_be_in_an_ordinary_game() -> None:
    """The mark says why, and an ordinary Pal has none."""
    dicPal = pals(WorldEdit(WORLDS / "small"))[0].dicShown
    assert not beings.odd(dicPal)
    assert "above" in beings.odd(dicPal | {"level": 99})
    assert "talent" in beings.odd(dicPal | {"talents": {"health": 200}})
    assert "caught" in beings.odd(dicPal | {"kind": "GYM_ElecPanda"})
    assert not beings.odd(dicPal | {"kind": "FromSomeMod", "level": 999})


# The editor of a server


@pytest.fixture
def filled(bench: Bench, tmp_path: Path) -> Bench:
    """A running server with a real world in it."""
    pthWorld = Path(shutil.copytree(WORLDS / "small", tmp_path / "world"))
    bench.up()
    objTask = bench.objEngine.objWorlds.move(sources.from_path(pthWorld), Target(Place.SERVER))
    until(objTask.objFinished.is_set, 60)
    assert not objTask.strProblem
    bench.ready()
    return bench


def test_the_editor_saves_into_the_servers_world(filled: Bench) -> None:
    """The server stops, the world is backed up and changed, and the server comes back."""
    objEngine = filled.objEngine
    objEditing = objEngine.objEditing
    objSession = objEditing.open(objEditing.own_world())
    with pytest.raises(SaveError, match="Nothing was changed"):
        objEditing.save()
    objPal = pals(objSession.objEdit)[0]
    assert [objPlace.strKind for objPlace in objSession.places()] == ["team", "palbox", "base"]
    objSession.change({"do": "pal", "id": objPal.strId, "set": {"level": 44}})
    assert objSession.intChanges == 1
    objTask = objEditing.save()
    until(objTask.objFinished.is_set, 60)
    assert not objTask.strProblem
    assert objEditing.objSession is None
    assert not objSession.pthCopy.exists()
    pthWorld = objEditing.own_world().pthFrom
    assert WorldEdit(pthWorld).objNow.dicBeings[objPal.strId].dicShown["level"] == 44
    assert objEngine.objWorlds.objOutcome.lstText[0] == "1 change saved."
    assert "tools" in {objOne.strReason for objOne in backup.list_backups(objEngine.backup_folder)}
    filled.ready()


# The screen


def test_the_editor_in_the_window(filled: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody opens the tool, changes a Pal and an item, takes one change back, and saves."""
    lstAsked: list[str] = []
    monkeypatch.setattr(Ask, "sure", lambda _wgtOver, strTitle, *_lstRest: lstAsked.append(strTitle) or True)
    objEngine = filled.objEngine
    window.open("worldtools:edit")
    objEditor = window.page.wgtTool
    spin(lambda: objEditor.objSession is not None)
    assert objEditor.wgtPals.isVisible()
    assert objEditor.lblName.text() == "Deathsnacks"
    objPal = pals(objEditor.objSession.objEdit)[0]
    assert objEditor.do({"do": "pal", "id": objPal.strId, "set": {"level": 33}})
    assert not objEditor.do({"do": "pal", "id": objPal.strId, "set": {"level": 999}})
    objEditor.wgtParts.pick(1)
    objEditor._show_part(1)
    (strBag, *_lstRest) = objEditor.wgtItems.dicShelves
    assert objEditor.do({"do": "item", "in": strBag, "place": 20, "item": "Wood", "count": 5})
    assert objEditor.do({"do": "item", "in": strBag, "place": 20, "count": 0})
    objEditor.barMain.btnBack.click()
    assert objEditor.objSession.intChanges == 2
    assert objEditor.barMain.isVisible()
    assert objEngine.objEditing.objSession is objEditor.objSession
    # The page is left and opened again. The changes are still there.
    window.page.btnBack.click()
    window.open("worldtools:edit")
    objEditor = window.page.wgtTool
    assert objEditor.objSession.intChanges == 2
    spin(lambda: window.objLatest.here)
    objEditor.barMain.btnSave.click()
    assert lstAsked == ["1 player is online"]
    spin(lambda: objEditor.objSession is not None and not objEditor.objSession.intChanges, 60)
    assert not objEditor.barMain.isVisible()
    objNow = WorldEdit(objEngine.objEditing.own_world().pthFrom).objNow
    assert objNow.dicBeings[objPal.strId].dicShown["level"] == 33
    assert objNow.dicStores[strBag].dicStacks[20].intCount == 5


def test_every_part_of_the_editor_is_painted(filled: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each part is drawn once, and so is every sheet that opens over it."""
    lstSeen: list[str] = []

    def drawn(wgtSheet: Ask) -> int:
        """Looks at the sheet and closes it."""
        wgtSheet.show()
        lstSeen.append(type(wgtSheet).__name__)
        assert not wgtSheet.grab().isNull()
        wgtSheet.close()
        return 0

    monkeypatch.setattr(Ask, "exec", drawn)
    window.open("worldtools:edit")
    objEditor = window.page.wgtTool
    spin(lambda: objEditor.objSession is not None)
    for objSomebody in list(objEditor._dicPeople.values()):
        objEditor.open_somebody(objSomebody.strId)
        for intPart in range(3):
            objEditor.wgtParts.pick(intPart)
            objEditor._show_part(intPart)
            assert not window.grab().isNull()
    lstPals = pals(objEditor.objSession.objEdit)
    PalSheet(objEditor, lstPals[:1]).ask()
    PalSheet(objEditor, lstPals[:2]).ask()
    PalSheet(objEditor, [Being("", False, newborn("Anubis"))], "Add", blnNew=True).ask()
    Pick(objEditor, "Add a Pal", "Next", pickers.pals(), "Search Pals").ask()
    Pick(objEditor, "Where to?", "Move", pickers.places(objEditor.objSession.places()), "Search").ask()
    Pick(objEditor, "Passive skills", "Add", pickers.passives(set()), "Search").ask()
    Pick(objEditor, "Attacks", "Add", pickers.moves(set()), "Search").ask()
    PickItem(objEditor).ask_item()
    assert lstSeen == ["PalSheet"] * 3 + ["Pick"] * 4 + ["PickItem"]


def test_every_tile_has_its_place(window) -> None:
    """At a width that three tiles filled exactly, Qt put only two in a line, and the last ones were out of sight."""
    wgtTiles = Tiles(ItemPaint, "Bag", say_item)
    wgtTiles.fill([(intPlace, Stack("Wood", 5)) for intPlace in range(7)], lambda tupPlace: tupPlace[0])
    wgtTiles.show()
    for intWidth in range(380, 1200, 7):
        wgtTiles.resize(intWidth, wgtTiles.height())
        QApplication.processEvents()
        recLast = wgtTiles.visualRect(wgtTiles.objModel.index(6))
        assert wgtTiles.rect().contains(recLast), intWidth
    wgtTiles.close()


def test_the_guild_and_the_chests_in_the_window(filled: Bench, window) -> None:
    """A base has its chests and its guild, and a player's page shows the same guild."""
    window.open("worldtools:edit")
    objEditor = window.page.wgtTool
    spin(lambda: objEditor.objSession is not None)
    objBase = next(objOne for objOne in objEditor._dicPeople.values() if objOne.blnBase)
    objPlayer = next(objOne for objOne in objEditor._dicPeople.values() if not objOne.blnBase)
    objEditor.open_somebody(objBase.strId)
    objEditor.wgtParts.pick(1)
    (wgtShelf,) = objEditor.wgtItems.dicShelves.values()
    assert wgtShelf.lblTitle.text() == "Workbench"
    assert objEditor.wgtItems.wgtNone.isHidden()
    objEditor.wgtParts.pick(2)
    assert objEditor.wgtGuild.isVisible()
    assert objEditor.wgtPlayer.isHidden()
    assert objEditor.wgtGuild.cboLeader.currentText() == "Deathsnacks"
    assert objEditor.objSession.intChanges == 0, "filling the fields in is no change"
    objEditor.wgtGuild.numLevel.setValue(12)
    objEditor.wgtGuild.txtName.setText("Night Shift")
    objEditor.wgtGuild.txtName.editingFinished.emit()
    assert objEditor.objSession.intChanges == 2
    objEditor.open_somebody(objPlayer.strId)
    assert objEditor.wgtPlayer.isVisible()
    assert objEditor.wgtGuild.txtName.text() == "Night Shift"
    assert objEditor.wgtGuild.numLevel.value() == 12
    # A base without anything that holds items says so.
    objEditor.objSession.objEdit.lstChests.clear()
    objEditor.open_somebody(objBase.strId)
    objEditor.wgtParts.pick(1)
    assert objEditor.wgtItems.wgtNone.isVisible()
    assert not window.grab().isNull()


def test_pals_go_out_and_in_as_a_file(filled: Bench, window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two Pals are written into a file and brought into the Palbox. They are the same, but new ones."""
    pthFile = tmp_path / "Pals.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_lstRest: (str(pthFile), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_lstRest: (str(pthFile), ""))
    window.open("worldtools:edit")
    objEditor = window.page.wgtTool
    spin(lambda: objEditor.objSession is not None)
    objEdit = objEditor.objSession.objEdit
    lstOld = pals(objEdit)[:2]
    objEditor.do(
        {"do": "pal", "id": lstOld[0].strId, "set": {"level": 40, "name": "Käthe", "passives": ["Legend"], "alpha": True}}
    )
    lstOld = [objEdit.objNow.dicBeings[objPal.strId] for objPal in lstOld]
    monkeypatch.setattr(type(objEditor), "_pals", property(lambda _wgtSelf: lstOld))
    objEditor.keep_pals()
    assert "OwnerPlayerUId" not in pthFile.read_text(encoding="utf-8")
    assert lstOld[0].strPlayer not in pthFile.read_text(encoding="utf-8") or lstOld[0].strPlayer.strip("0") == ""
    setBefore = set(objEdit.objNow.dicBeings)
    strBox = next(objPlace.strId for objPlace in objEditor.objSession.places() if objPlace.strKind == "palbox")
    objEditor.bring_pals(strBox)
    lstNew = [objPal for strId, objPal in objEdit.objNow.dicBeings.items() if strId not in setBefore]
    assert len(lstNew) == 2
    for objOld, objNew in zip(lstOld, lstNew, strict=True):
        for strField in (
            "kind",
            "name",
            "gender",
            "level",
            "stars",
            "talents",
            "passives",
            "moves",
            "trust",
            "alpha",
            "lucky",
        ):
            assert objNew.dicShown[strField] == objOld.dicShown[strField], strField
        assert objNew.strBox == strBox
    # One step back takes both away again.
    objEditor.objSession.take_back()
    assert set(objEdit.objNow.dicBeings) == setBefore
    for strWrong in (
        "",
        "[]",
        '{"pals": []}',
        '{"sort": "Palworld Pals", "version": 1, "pals": [{"kind": "Anubis", "owner": "x"}]}',
    ):
        pthFile.write_text(strWrong, encoding="utf-8")
        intBefore = objEditor.objSession.intChanges
        objEditor.bring_pals(strBox)
        assert objEditor.objSession.intChanges == intBefore


def test_the_breeding_page(filled: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a chosen Pal nothing is claimed. Then the way starts at the Pals of this world, and two parents have a child."""
    window.open("worldtools:breed")
    wgtTool = window.page.wgtTool
    assert wgtTool.wgtParents.isHidden()
    spin(lambda: wgtTool.cboWhose.count() == 2)
    assert wgtTool.owned
    monkeypatch.setattr(Pick, "ask", lambda _wgtSelf: "Anubis")
    wgtTool.btnWanted.click()
    assert wgtTool.btnWanted.text() == "Anubis"
    # This world has a Lamball and a Chikipi, which are not enough for an Anubis.
    assert wgtTool.lblWay.text() == "These Pals do not lead there."
    lstParents = wgtTool.lstParents.objModel.lstShown
    wgtTool.txtFind.setText("paladius")
    assert 0 < len(wgtTool.lstParents.objModel.lstShown) < len(lstParents)
    assert not window.grab().isNull()
    # Those two have a child, and with it a second one.
    wgtTool.show_pal("CuteFox")
    assert wgtTool.txtFind.text() == ""
    assert [objOffer.strName for objOffer in wgtTool.lstWay.objModel.lstShown] == [
        objGame.kind(strKind).strName for strKind in ("Ganesha", "CuteFox")
    ]
    assert wgtTool.lblWay.text() == "2 eggs"
    wgtTool.show_pal("Ganesha")
    assert wgtTool.lstParents.objModel.lstShown[0].strSide == "Both there"
    wgtTool.show_pal(objGame.kind(next(iter(wgtTool.owned))).strId)
    assert wgtTool.lblWay.text() == "That Pal is already there."
    assert wgtTool.lstWay.isHidden()
    wgtTool.wgtParts.pick(1)
    assert wgtTool.wgtTo.isHidden()
    monkeypatch.setattr(Pick, "ask", lambda _wgtSelf: "CatMage")
    wgtTool.btnOne.click()
    monkeypatch.setattr(Pick, "ask", lambda _wgtSelf: "FoxMage")
    wgtTool.btnOther.click()
    lstChildren = wgtTool.lstChild.objModel.lstShown
    assert len(lstChildren) == 2
    assert all(objOffer.strText.startswith("Female: ") for objOffer in lstChildren)
    assert not window.grab().isNull()
