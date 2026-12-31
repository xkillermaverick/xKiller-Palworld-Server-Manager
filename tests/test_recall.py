"""Checks that one player comes back out of an older copy, and that nobody and nothing else goes back with them.

The world "now" is the world "small" after a newer Palworld has saved it. So the same player is there twice, once in the
old way of writing and once in the new one.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QDialog

from conftest import Bench, spin, until
from test_site_server import PASSWORD, Open
from xkpal.core.access import Role
from xkpal.core.worlds import recall, sources
from xkpal.core.worlds.check import Copy
from xkpal.core.worlds.edit import WorldEdit
from xkpal.core.worlds.people import HOST_ID
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.tools import Target
from xkpal.ui.forms import Choice
from xkpal.ui.widgets import Ask, Switch

WORLDS = Path(__file__).parent / "worlds"
ALL = set(recall.PARTS)


@pytest.fixture
def lost(tmp_path: Path) -> Path:
    """A world whose player lost nearly everything: the level, the only Pal in the team, and what was in the bags."""
    pthWorld = Path(shutil.copytree(WORLDS / "now", tmp_path / "world"))
    objEdit = WorldEdit(pthWorld)
    objFolk = objEdit.objNow.dicFolks[HOST_ID]
    objEdit.apply({"do": "player", "id": HOST_ID, "set": {"level": 1, "technology": 0}})
    objEdit.apply({"do": "remove", "id": objEdit.pals_in(objFolk.strTeam)[0].strId})
    for strBag in ("bag", "weapons"):
        for intPlace in objEdit.objNow.dicStores[objFolk.dicBags[strBag]].dicStacks:
            objEdit.apply({"do": "item", "in": objFolk.dicBags[strBag], "place": intPlace, "count": 0})
    objEdit.write(pthWorld)
    return pthWorld


def pals(objEdit: WorldEdit) -> list[str]:
    """The IDs of all Pals."""
    return [strId for strId, objOne in objEdit.objNow.dicBeings.items() if not objOne.blnPerson]


def bags(objEdit: WorldEdit) -> dict[str, dict[int, tuple[str, int]]]:
    """What is in each bag of the player."""
    objFolk = objEdit.objNow.dicFolks[HOST_ID]
    return {
        strBag: {
            intPlace: (objStack.strItem, objStack.intCount)
            for intPlace, objStack in objEdit.objNow.dicStores[strId].dicStacks.items()
        }
        for strBag, strId in objFolk.dicBags.items()
    }


@pytest.mark.parametrize("strThen", ["now", "small"])
def test_everything_comes_back(lost: Path, strThen: str) -> None:
    """From a copy of the same Palworld, and from one an older Palworld has written."""
    objThen, objEdit = WorldEdit(WORLDS / strThen), WorldEdit(lost)
    assert objEdit.body(HOST_ID).dicShown["level"] == 1 and len(pals(objEdit)) == 1 and not bags(objEdit)["bag"]
    assert objEdit.apply(recall.wanted(objThen, HOST_ID, ALL))["left"] == 0
    objEdit.write(lost)
    objSeen = WorldEdit(lost)
    assert objSeen.body(HOST_ID).dicShown["level"] == objThen.body(HOST_ID).dicShown["level"] > 1
    assert objSeen.objNow.dicFolks[HOST_ID].dicPoints == objThen.objNow.dicFolks[HOST_ID].dicPoints
    assert objSeen.objNow.dicFolks[HOST_ID].lstTechnology == objThen.objNow.dicFolks[HOST_ID].lstTechnology
    assert set(pals(objSeen)) == set(pals(objThen))
    assert bags(objSeen) == bags(objThen)
    for strPal in pals(objSeen):
        objNow, objOld = objSeen.objNow.dicBeings[strPal], objThen.objNow.dicBeings[strPal]
        assert (objNow.strBox, objNow.intPlace, objNow.dicShown) == (objOld.strBox, objOld.intPlace, objOld.dicShown)


def test_only_what_was_asked_for(lost: Path) -> None:
    """Pals alone leave the character and the bags as they are."""
    objThen, objEdit = WorldEdit(WORLDS / "now"), WorldEdit(lost)
    objEdit.apply(recall.wanted(objThen, HOST_ID, {recall.PALS}))
    assert len(pals(objEdit)) == 2 and objEdit.body(HOST_ID).dicShown["level"] == 1 and not bags(objEdit)["bag"]
    objEdit.take_back()
    assert len(pals(objEdit)) == 1
    objEdit.apply(recall.wanted(objThen, HOST_ID, {recall.CHARACTER}))
    assert len(pals(objEdit)) == 1 and objEdit.body(HOST_ID).dicShown["level"] > 1 and not bags(objEdit)["bag"]


def test_nothing_is_there_twice(tmp_path: Path) -> None:
    """A weapon in a chest and a Pal that stands elsewhere now are not lost, so they stay where they are."""
    pthWorld = Path(shutil.copytree(WORLDS / "now", tmp_path / "world"))
    objThen, objEdit = WorldEdit(WORLDS / "now"), WorldEdit(pthWorld)
    objFolk, dicStores = objEdit.objNow.dicFolks[HOST_ID], objEdit.objNow.dicStores
    strWeapons = objFolk.dicBags["weapons"]
    (intPlace, objWeapon), *_lstRest = dicStores[strWeapons].dicStacks.items()
    strChest = next(strId for strId, objOne in dicStores.items() if strId not in objFolk.dicBags.values() and objOne.intSize)
    dicStores[strWeapons] = dicStores[strWeapons].put(intPlace, None)
    dicStores[strChest] = dicStores[strChest].put(0, objWeapon)
    strPal = pals(objEdit)[0]
    objEdit.apply({"do": "pal", "id": strPal, "set": {"level": 30}})
    objEdit.apply(recall.wanted(objThen, HOST_ID, ALL))
    lstAll = [objStack.strThing for objOne in objEdit.objNow.dicStores.values() for objStack in objOne.dicStacks.values()]
    assert lstAll.count(objWeapon.strThing) == 1
    assert objEdit.objNow.dicBeings[strPal].dicShown["level"] == 30
    objEdit.write(pthWorld)


def test_a_full_palbox_and_a_full_bag(lost: Path) -> None:
    """What has no room is counted, and all the rest comes back."""
    objThen, objEdit = WorldEdit(WORLDS / "now"), WorldEdit(lost)
    objFolk, objNow = objEdit.objNow.dicFolks[HOST_ID], objEdit.objNow
    for strBox in (objFolk.strTeam, objFolk.strPalbox):
        objBox = objNow.dicBoxes[strBox]
        objNow.dicBoxes[strBox] = type(objBox)(strBox, len(objBox.dicPlaces), objBox.dicPlaces)
    objBag = objNow.dicStores[objFolk.dicBags["bag"]]
    objNow.dicStores[objBag.strId] = type(objBag)(objBag.strId, 5)
    intMany = len(bags(objThen)["bag"])
    assert intMany > 5
    assert objEdit.apply(recall.wanted(objThen, HOST_ID, ALL))["left"] == 1 + intMany - 5
    assert len(bags(objEdit)["bag"]) == 5


def test_who_is_not_in_the_copy(tmp_path: Path) -> None:
    """Neither a stranger nor a copy that is no world changes anything."""
    objThen = WorldEdit(WORLDS / "now")
    with pytest.raises(SaveError, match="not in that copy"):
        recall.wanted(objThen, "0" * 31 + "9", ALL)
    with pytest.raises(SaveError, match="not in that copy"):
        recall.take_out(Copy(WORLDS / "now", 0, ""), "9.sav", tmp_path)
    with pytest.raises(SaveError, match="cannot be opened"):
        recall.take_out(Copy(tmp_path / "gone.zip", 0, ""), "9.sav", tmp_path)


@pytest.fixture
def filled(bench: Bench) -> Bench:
    """A server that loads a real world, with one backup of it from before the player lost a level and a Pal."""
    objTask = bench.objEngine.objWorlds.move(sources.from_path(WORLDS / "now"), Target(Place.SERVER))
    until(objTask.objFinished.is_set, 60)
    objTask = bench.objEngine.back_up()
    until(objTask.objFinished.is_set, 60)
    objSession = bench.objEngine.objEditing.join()
    strPal = objSession.objEdit.pals_in(objSession.objEdit.objNow.dicFolks[HOST_ID].strTeam)[0].strId
    objSession.change({"do": "player", "id": HOST_ID, "set": {"level": 1}})
    objSession.change({"do": "remove", "id": strPal})
    objTask = bench.objEngine.objEditing.save()
    until(objTask.objFinished.is_set, 60)
    assert not objTask.strProblem
    return bench


def test_a_player_comes_back_in_the_window(filled: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """The button on the player's page: choose a copy, look at the result, save."""
    window.open("worldtools:edit")
    wgtTool = window.page.wgtTool
    spin(lambda: wgtTool.objSession)
    wgtTool.wgtParts.pick(2)
    lstSeen: list[tuple[int, bool]] = []

    def answer(objAsk: Ask) -> int:
        """Turns the items off and goes on. With everything off, nothing can be brought back."""
        lstSwitches = objAsk.findChildren(Switch)
        for chkOne in lstSwitches:
            chkOne.setChecked(False)
        lstSeen.append((objAsk.findChild(Choice).count(), objAsk.btnGo.isEnabled()))
        for chkOne in lstSwitches[:2]:
            chkOne.setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(Ask, "exec", answer)
    objEdit = wgtTool.objSession.objEdit
    assert objEdit.body(HOST_ID).dicShown["level"] == 1
    wgtTool.recall(HOST_ID)
    spin(lambda: wgtTool.objSession.intChanges)
    assert lstSeen[0][0] >= 1 and not lstSeen[0][1]
    assert objEdit.body(HOST_ID).dicShown["level"] > 1 and len(pals(objEdit)) == 2
    wgtTool.save()
    spin(lambda: wgtTool.objSession and not wgtTool.objSession.intChanges)
    pthWorld = filled.objEngine.objEditing.own_world().pthFrom
    assert len(pals(WorldEdit(pthWorld))) == 2


def test_a_player_comes_back_from_the_panel(filled: Bench, tmp_path: Path) -> None:
    """The same from a browser. A change with bytes of somebody's own making is refused."""
    objBrowser = Open(filled, tmp_path).browser("owner")
    lstCopies = objBrowser.ask("GET", f"/api/worldtools/copies?id={HOST_ID}")[1]
    dicAsked: dict[str, Any] = {"id": HOST_ID, "copy": lstCopies[-1]["id"], "parts": ["character", "pals"]}
    for dicWrong in ({"parts": []}, {"parts": ["world"]}, {"parts": "pals"}, {"copy": "../x.zip"}, {"id": "9"}):
        assert objBrowser.ask("POST", "/api/worldtools/recall", dicAsked | dicWrong)[0] == 400
    dicRaw = {"do": "recall", "id": HOST_ID, "body": "AAAA", "file": "AAAA"}
    assert objBrowser.ask("POST", "/api/worldtools/change", {"changes": [dicRaw]})[0] == 400
    intStatus, dicSaid = objBrowser.ask("POST", "/api/worldtools/recall", dicAsked)
    assert intStatus == 200 and dicSaid["changes"] == 1
    dicWho = objBrowser.ask("GET", f"/api/worldtools/somebody?id={HOST_ID}")[1]
    assert dicWho["player"]["level"] > 1 and dicWho["places"][0]["list"]


def test_a_customer_brings_a_player_back(filled: Bench, tmp_path: Path) -> None:
    """Whoever may restore backups does it in one step, as often as the owner allows, and nobody's open changes are lost."""
    objEngine = filled.objEngine
    objEngine.settings.objAccess.lstRoles.append(Role("renter", "Member", ["view", "save", "world"]))
    objEngine.settings.objSite.intRecalls = 1
    objOpen = Open(filled, tmp_path)
    objOpen.host.objPeople.add("The renter", "renter", PASSWORD)
    objBrowser, objSession = objOpen.browser("renter"), objEngine.objEditing.join()
    objSession.change({"do": "player", "id": HOST_ID, "set": {"name": "Not saved yet"}})
    assert objBrowser.ask("GET", "/api/recall")[1] == {"most": 1, "left": 1}
    (dicWho,) = objBrowser.ask("GET", "/api/recall/people")[1]
    assert (dicWho["id"], dicWho["level"]) == (HOST_ID, 1)
    lstCopies = objBrowser.ask("GET", f"/api/recall/copies?id={HOST_ID}")[1]
    dicAsked: dict[str, Any] = {"id": HOST_ID, "copy": lstCopies[-1]["id"], "parts": ["character", "pals"]}
    for dicWrong in ({"parts": []}, {"parts": ["world"]}, {"copy": "../x.zip"}, {"id": "9"}):
        assert objBrowser.ask("POST", "/api/recall", dicAsked | dicWrong)[0] == 400
    assert objBrowser.ask("POST", "/api/recall", dicAsked)[0] == 200
    until(lambda: not objEngine.busy, 60)
    objNow = WorldEdit(objEngine.objEditing.own_world().pthFrom)
    assert objNow.body(HOST_ID).dicShown["level"] > 1 and len(pals(objNow)) == 2
    assert objEngine.objEditing.objSession is objSession and objSession.intChanges == 1
    assert objBrowser.ask("GET", "/api/recall")[1] == {"most": 1, "left": 0}
    assert objBrowser.ask("POST", "/api/recall", dicAsked)[0] == 400
    # The limit is for a week, and whoever has the save editor has none.
    objEngine.settings.objSite.lstRecalled = [time.time() - 8 * 86400]
    assert objBrowser.ask("GET", "/api/recall")[1]["left"] == 1
    assert objOpen.browser("owner").ask("GET", "/api/recall")[1] == {"most": None, "left": None}
    assert objOpen.browser("moderator").ask("GET", "/api/recall")[0] == 403
