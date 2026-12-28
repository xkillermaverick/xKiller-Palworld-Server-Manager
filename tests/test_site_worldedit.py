"""Checks the save editor on the control panel: what it shows, every change, saving, and what it refuses."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, until
from test_edit import WORLDS
from test_site_server import PASSWORD, Browser, Open
from xkpal.core.access import Role
from xkpal.core.worlds import sources
from xkpal.core.worlds.edit import WorldEdit
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.tools import Target


@pytest.fixture
def editor(bench: Bench, tmp_path: Path) -> Browser:
    """The owner's browser, on a server that loads a real world."""
    objTask = bench.objEngine.objWorlds.move(sources.from_path(WORLDS / "small"), Target(Place.SERVER))
    until(objTask.objFinished.is_set, 60)
    assert not objTask.strProblem
    return Open(bench, tmp_path).browser("owner")


def change(objBrowser: Browser, *lstChanges: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Sends changes that belong together."""
    return objBrowser.ask("POST", "/api/worldtools/change", {"changes": list(lstChanges)})


def player(objBrowser: Browser) -> dict[str, Any]:
    """Everything about the first player of the world."""
    strId = objBrowser.ask("GET", "/api/worldtools")[1]["people"][0]["id"]
    return objBrowser.ask("GET", f"/api/worldtools/somebody?id={strId}")[1]


def pals(dicWho: dict[str, Any]) -> list[dict[str, Any]]:
    """All Pals of somebody."""
    return [dicPal for dicPlace in dicWho["places"] for dicPal in dicPlace["list"]]


def test_the_page_shows_the_world(editor: Browser) -> None:
    """Players and bases, their Pals and bags, and every list to choose from."""
    dicWorld = editor.ask("GET", "/api/worldtools")[1]
    dicFirst = dicWorld["people"][0]
    assert (dicFirst["kind"], dicFirst["name"], dicWorld["changes"]) == ("player", "Deathsnacks", 0)
    assert dicWorld["people"][-1]["kind"] == "base"
    dicWho = player(editor)
    assert [dicPlace["kind"] for dicPlace in dicWho["places"]] == ["team", "palbox"]
    assert {dicBag["name"] for dicBag in dicWho["bags"]} == {"bag", "weapons", "armor", "food", "key items"}
    assert dicWho["player"]["level"] == dicFirst["level"]
    dicLists = editor.ask("GET", "/api/worldtools/lists")[1]
    assert {len(dicLists[strName]) > 100 for strName in ("pals", "passives", "moves", "items")} == {True}
    # Every Pal somebody has is in the list, so the sheet can say what it can do.
    assert {dicPal["kind"] for dicPal in pals(dicWho)} <= {dicOne["id"] for dicOne in dicLists["pals"]}
    assert {strOne for dicOne in dicLists["pals"] for strOne in dicOne["elements"]} <= set(dicLists["marks"]["elements"])


def test_every_change_of_the_page(editor: Browser) -> None:
    """Pals, items and the player are changed, and all of it can be taken back again."""
    dicBefore = player(editor)
    strPal, strWho = pals(dicBefore)[0]["id"], dicBefore["id"]
    strTeam, strBox = (dicPlace["id"] for dicPlace in dicBefore["places"])
    strBag = dicBefore["bags"][0]["id"]
    lstWanted = [
        {"do": "pal", "ids": [strPal], "set": {"level": 80, "name": "Größe", "lucky": True, "alpha": True}},
        {"do": "clone", "id": strPal, "times": 2, "to": strBox},
        {"do": "add", "to": strBox, "set": {"kind": "Anubis", "level": 12, "gender": "Male"}},
        {"do": "item", "in": strBag, "place": 20, "item": "Wood", "count": 50},
        {"do": "player", "id": strWho, "set": {"level": 50, "points": 3, "stats": {"attack": 9}, "heal": True}},
    ]
    for intDone, dicOne in enumerate(lstWanted, 1):
        intStatus, dicSaid = change(editor, dicOne)
        assert (intStatus, dicSaid.get("changes")) == (200, intDone), dicSaid
    dicNow = player(editor)
    dicPal = next(dicOne for dicOne in pals(dicNow) if dicOne["id"] == strPal)
    assert (dicPal["level"], dicPal["name"], dicPal["lucky"]) == (80, "Größe", True)
    assert len(pals(dicNow)) == len(pals(dicBefore)) + 3
    assert any((dicOne["species"], dicOne["level"]) == ("Anubis", 12) for dicOne in pals(dicNow))
    assert next(dicOne for dicOne in dicNow["bags"][0]["stacks"] if dicOne["place"] == 20)["count"] == 50
    assert (dicNow["player"]["level"], dicNow["player"]["stats"]["attack"]) == (50, 9)
    assert change(editor, {"do": "move", "ids": [strPal], "to": strBox})[0] == 200
    assert change(editor, {"do": "remove", "ids": [strPal]})[0] == 200
    assert strPal not in {dicOne["id"] for dicOne in pals(player(editor))}
    for _intStep in range(len(lstWanted) + 2):
        assert editor.ask("POST", "/api/worldtools/back", {})[0] == 200
    dicEnd = player(editor)
    assert dicEnd["changes"] == 0
    assert {strName: dicEnd[strName] for strName in ("places", "bags", "player")} == {
        strName: dicBefore[strName] for strName in ("places", "bags", "player")
    }
    assert strTeam


@pytest.mark.parametrize(
    "dicWrong",
    [
        {"do": "pal", "ids": ["nobody"], "set": {"level": 3}},
        {"do": "pal", "ids": "all", "set": {}},
        {"do": "player", "id": "nobody", "set": {"level": 3}},
        {"do": "item", "in": "nowhere", "place": 1, "count": 1},
        {"do": "format"},
        {"do": ["pal"]},
        {},
        "pal",
        None,
        7,
    ],
)
def test_a_change_that_cannot_be_made_changes_nothing(editor: Browser, dicWrong: Any) -> None:
    """The good change before the wrong one is taken back as well."""
    dicBefore = player(editor)
    dicGood = {"do": "pal", "ids": [pals(dicBefore)[0]["id"]], "set": {"level": 50}}
    intStatus, dicSaid = change(editor, dicGood, dicWrong)
    assert intStatus == 400, dicSaid
    assert dicSaid["problem"]
    dicNow = player(editor)
    assert dicNow["changes"] == 0
    assert dicNow["places"] == dicBefore["places"]


@pytest.mark.parametrize(
    "dicSet",
    [
        *({"level": varOne} for varOne in (0, 999, -1, "9", None, [], 1.5, True)),
        *({"talents": varOne} for varOne in ({"health": 101}, {"luck": 3}, [1], None)),
        *({"passives": varOne} for varOne in (["no such skill"], "Legend", [3])),
        *({"moves": varOne} for varOne in (["no such attack"], 4)),
        *({"name": varOne} for varOne in ("x" * 500, 5, ["a"])),
        *({"work": varOne} for varOne in ({"Handcraft": 99}, {"Sleeping": 1})),
        *({"kind": varOne} for varOne in ("NoSuchPal", None)),
        *({"gender": "Other"}, {"alpha": "yes"}, {"trust": "much"}, {"owner": "me"}, {"stars": 9}),
    ],
)
def test_no_value_the_game_does_not_know(editor: Browser, dicSet: dict[str, Any]) -> None:
    """Whatever a browser sends, a save only gets what the game itself could have written."""
    dicBefore = player(editor)
    intStatus, dicSaid = change(editor, {"do": "pal", "ids": [pals(dicBefore)[0]["id"]], "set": dicSet})
    assert intStatus == 400, (dicSet, dicSaid)
    assert player(editor)["places"] == dicBefore["places"]


def test_saving_from_the_page(editor: Browser) -> None:
    """The change reaches the world of the server, and the page starts again with what is in it."""
    objEngine = editor.objServer.objHost.objEngine
    assert editor.ask("POST", "/api/worldtools/save", {})[0] == 400
    strPal = pals(player(editor))[0]["id"]
    assert change(editor, {"do": "pal", "ids": [strPal], "set": {"level": 44}})[0] == 200
    assert editor.ask("GET", "/api/state")[1]["edit"] == player(editor)["mark"]
    assert editor.ask("POST", "/api/worldtools/save", {})[0] == 200
    until(lambda: not objEngine.busy, 60)
    dicWorld = editor.ask("GET", "/api/worldtools")[1]
    assert (dicWorld["changes"], dicWorld["told"].startswith("1 change saved.")) == (0, True)
    assert pals(player(editor))[0]["level"] == 44
    pthWorld = objEngine.objEditing.own_world().pthFrom
    assert WorldEdit(pthWorld).objNow.dicBeings[strPal].dicShown["level"] == 44


def test_only_who_may_change_the_world(bench: Bench, tmp_path: Path) -> None:
    """Whoever may restore backups may not change what is in them. Without a world the owner reads why there is nothing."""
    objOpen = Open(bench, tmp_path)
    bench.objEngine.settings.objAccess.lstRoles.append(Role("keeper", "Keeper", ["view", "save", "world"]))
    objOpen.host.objPeople.add("The keeper", "keeper", PASSWORD)
    for strRole in ("moderator", "viewer", "keeper"):
        objBrowser = objOpen.browser(strRole)
        assert "worldtools" not in objBrowser.ask("GET", "/api/me")[1]["pages"]
        for strWay, strPath in (("GET", ""), ("GET", "/somebody?id=1"), ("GET", "/lists"), ("POST", "/change")):
            assert objBrowser.ask(strWay, f"/api/worldtools{strPath}", {} if strWay == "POST" else None)[0] == 403
    intStatus, dicSaid = objOpen.browser("owner").ask("GET", "/api/worldtools")
    assert intStatus == 400
    assert dicSaid["problem"] == "There is no world yet. Start the server once first."
