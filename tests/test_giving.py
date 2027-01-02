"""Giving players items, Pals, experience and points, through PalDefender."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, spin, until
from test_site_server import Open
from xkpal.core import actions, giving, guard
from xkpal.core.access import Person
from xkpal.core.giving import Gift
from xkpal.core.rcon import RconError
from xkpal.core.worlds.game import objGame
from xkpal.ui import giving as window_giving

ANA = {"name": "Ana", "userId": "steam_1", "level": 5, "ping": 20.0, "building_count": 1, "playerId": "1", "ip": "1.1.1.1"}
BOB = ANA | {"name": "Bob", "userId": "steam_2"}


class Line:
    """PalDefender's line, which writes down what it was told."""

    def __init__(self) -> None:
        """Nothing was said yet, and nobody is refused."""
        self.lstSaid: list[tuple[str, str, Any]] = []
        self.strFull = self.strNoRoom = ""

    def give_items(self, strUserId: str, dicItems: dict[str, int]) -> None:
        """Gives items, unless the bag is full."""
        if strUserId == self.strFull:
            raise guard.GuardError("PalDefender refused that (400). The bag is full.")
        self.lstSaid.append(("items", strUserId, dicItems))

    def give_pals(self, strUserId: str, lstPals: list[tuple[str, int]]) -> None:
        """Gives Pals, unless there is no room for them."""
        if strUserId == self.strNoRoom:
            raise guard.GuardError("No room.")
        self.lstSaid.append(("pals", strUserId, lstPals))

    def give_progress(self, strUserId: str, dicAmounts: dict[str, int]) -> None:
        """Gives experience and points."""
        self.lstSaid.append(("progress", strUserId, dicAmounts))


@pytest.fixture
def line(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Line:
    """An open line, and two players online."""
    objLine = Line()
    monkeypatch.setattr(bench.objEngine, "private_line", lambda: objLine)
    return objLine


@pytest.mark.parametrize(
    ("objGift", "strWhy"),
    [
        (Gift(), "Choose something"),
        (Gift({"Wood": 0}), "from 1 to"),
        (Gift({"Wood": 10_000}), "from 1 to"),
        (Gift({"NoSuchThing": 1}), "nothing called"),
        (Gift(lstPals=[("NoSuchPal", 1)]), "nothing called"),
        (Gift(lstPals=[("Anubis", 81)]), "The level"),
        (Gift(intPoints=-1, intExp=5), "too large"),
        (Gift(dict.fromkeys(list(objGame.dicAll["items"])[:31], 1)), "At most"),
    ],
)
def test_what_the_game_would_not_understand_is_refused(objGift: Gift, strWhy: str) -> None:
    """Before PalDefender hears of it."""
    with pytest.raises(ValueError, match=strWhy):
        objGift.check()


def test_things_are_found_by_name_and_never_guessed() -> None:
    """The ID, the whole name, and then a part of it when only one has it."""
    dicItems, dicPals = objGame.dicAll["items"], objGame.dicAll["pals"]
    assert giving.find(dicItems, "wood") == "Wood"
    assert giving.find(dicItems, "PalSphere_Mega") == "PalSphere_Mega"
    assert giving.find(dicPals, "ANUBIS") == "Anubis"
    with pytest.raises(ValueError, match="Several fit"):
        giving.find(dicItems, "sphere")
    with pytest.raises(ValueError, match="nothing called"):
        giving.find(dicPals, "qqq")


def test_everybody_gets_it_and_a_full_bag_is_told(bench: Bench, line: Line) -> None:
    """One who is refused does not stop the others, and gets nothing of it."""
    line.strFull = "steam_2"
    objGift = Gift({"Wood": 10}, [("Anubis", 5)], 1000, 0, 2)
    with pytest.raises(guard.GuardError, match=r"Bob: .*The bag is full"):
        giving.give(bench.objEngine, [("steam_1", "Ana"), ("steam_2", "Bob")], objGift)
    assert line.lstSaid == [
        ("items", "steam_1", {"Wood": 10}),
        ("pals", "steam_1", [("Anubis", 5)]),
        ("progress", "steam_1", {"EXP": 1000, "AncientTechnologyPoints": 2}),
    ]
    assert "Ana got something" in bench.titles()
    line.strNoRoom = "steam_2"
    line.strFull = ""
    with pytest.raises(guard.GuardError, match=r"Bob: No room\. Already given: 10 Wood"):
        giving.give(bench.objEngine, [("steam_2", "Bob")], objGift)


def test_bots_and_the_chat_can_do_it(bench: Bench, line: Line, monkeypatch: pytest.MonkeyPatch) -> None:
    """Typed the short way, by whoever has the right."""
    (bench.pthRoot / "players.json").write_text(json.dumps([ANA, BOB]))
    bench.up()
    until(lambda: len(bench.objEngine.client().players()) == 2)
    objBoss, objGuest = Person("Boss", frozenset({"give"})), Person("Guest", frozenset({"view"}))
    for strLine, tupSaid in (
        ("give Ana 20 wood", ("items", "steam_1", {"Wood": 20})),
        ("give Bob Wood", ("items", "steam_2", {"Wood": 1})),
        ("give_pal Ana 7 anubis", ("pals", "steam_1", [("Anubis", 7)])),
        ("give_xp Bob 500", ("progress", "steam_2", {"EXP": 500})),
    ):
        actions.perform(bench.objEngine, objBoss, *actions.split(strLine))
        assert line.lstSaid[-1] == tupSaid
    intBefore = len(line.lstSaid)
    actions.perform(bench.objEngine, objBoss, *actions.split("give all 3 Stone"))
    assert len(line.lstSaid) == intBefore + 2
    with pytest.raises(Exception, match="permission"):
        actions.perform(bench.objEngine, objGuest, *actions.split("give Ana Wood"))
    monkeypatch.setattr(bench.objEngine, "private_line", lambda: None)
    with pytest.raises(guard.GuardError, match="needs PalDefender"):
        actions.perform(bench.objEngine, objBoss, *actions.split("give Ana Wood"))


def test_the_page_of_a_player(bench: Bench, tmp_path: Path, line: Line) -> None:
    """Only who may, only to somebody online, and only what there is."""
    objOpen = Open(bench, tmp_path)
    (bench.pthRoot / "players.json").write_text(json.dumps([ANA, BOB]))
    bench.up()
    until(lambda: len(bench.objEngine.client().players()) == 2)
    objBrowser = objOpen.browser("owner")
    assert objBrowser.ask("GET", "/api/give")[1]["ready"] is True
    assert any(dicOne["id"] == "Wood" for dicOne in objBrowser.ask("GET", "/api/give/lists")[1]["items"])
    dicWish = {"who": "steam_1", "items": {"Wood": 5}, "pals": [{"id": "Anubis", "level": 3}], "points": 4}
    assert "Ana" in objBrowser.ask("POST", "/api/give", dicWish)[1]["said"]
    assert [tupOne[0] for tupOne in line.lstSaid] == ["items", "pals", "progress"]
    for dicMore in ({"who": "steam_9"}, {"items": {"Nothing": 1}}, {"pals": "x"}, {"items": [1]}):
        assert objBrowser.ask("POST", "/api/give", dicWish | dicMore)[0] == 400
    assert objOpen.browser("moderator").ask("POST", "/api/give", dicWish)[0] == 403


def test_the_window_gives_it(window: Any, line: Line, monkeypatch: pytest.MonkeyPatch) -> None:
    """What was chosen stays when it is refused."""
    objAsk = window_giving.Give(window, [("steam_1", "Ana")])
    objAsk.accept()
    assert "Choose something" in objAsk.lblProblem.text()
    objAsk.add_item("Wood", 12)
    objAsk.add_pal("Anubis", 4)
    objAsk.numExp.setValue(50)
    line.strFull = "steam_1"
    objAsk.accept()
    spin(objAsk.isEnabled)
    assert line.lstSaid == [] and objAsk.gift == Gift({"Wood": 12}, [("Anubis", 4)], 50)
    line.strFull = ""
    objAsk.accept()
    spin(lambda: objAsk.result() == objAsk.DialogCode.Accepted)
    assert [tupOne[0] for tupOne in line.lstSaid] == ["items", "pals", "progress"]


def test_what_a_player_built_goes(
    bench: Bench, tmp_path: Path, window: Any, answers: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also of somebody who left. Never without a backup, and only for who may edit the world."""
    objEngine, objBoss = bench.objEngine, Person("Boss", frozenset({"edit"}))
    with pytest.raises(RconError, match="has to run"):
        actions.perform(objEngine, objBoss, "clear_buildings", {"id": "steam_1"})
    bench.enable("player_log")
    (bench.pthRoot / "players.json").write_text(json.dumps([ANA]))
    bench.up()
    monkeypatch.setattr(type(objEngine), "can_clear", property(lambda _objEngine: True))
    lstDone: list[str] = []
    monkeypatch.setattr(objEngine, "_backup", lambda _objTask, strReason: lstDone.append(strReason))
    monkeypatch.setattr(objEngine, "run_command", lambda strLine: lstDone.append(strLine) or "Done")
    for strBad in ("steam_1 x", "", 'a"b'):
        with pytest.raises((RconError, actions.ActionError)):
            actions.perform(objEngine, objBoss, "clear_buildings", {"id": strBad})
    dicWish = {"action": "clear_buildings", "with": {"id": "steam_1", "name": "Ana"}}
    objOpen = Open(bench, tmp_path)
    assert objOpen.browser("moderator").ask("POST", "/api/act", dicWish)[0] == 403
    assert objOpen.browser("owner").ask("POST", "/api/act", dicWish)[1]["said"] == "A backup is made first."
    until(lambda: any(objEvent.strTitle == "The buildings of Ana were removed" for objEvent in bench.lstEvents))
    assert lstDone == ["before", "DestroyPlayerBuilding steam_1"]
    until(lambda: not objEngine.busy)
    monkeypatch.setattr(objEngine, "run_command", lambda _strLine: "Unknown command")
    objTask = objEngine.clear_buildings("steam_1")
    until(objTask.objFinished.is_set)
    assert "version 1.1" in objTask.strProblem
    until(lambda: not objEngine.busy)
    window.open("players")
    wgtPage = window.page
    wgtPage.wgtTabs.pick(3)
    spin(lambda: wgtPage.tblPast.objModel.lstItems)
    wgtPage.tblPast.tblView.selectRow(0)
    assert not wgtPage.btnClear.isHidden()
    answers.append(lambda frmAsk: "Ana" in frmAsk.windowTitle())
    lstDone.clear()
    monkeypatch.setattr(objEngine, "run_command", lambda strLine: lstDone.append(strLine) or "")
    wgtPage.btnClear.click()
    spin(lambda: lstDone == ["before", "DestroyPlayerBuilding steam_1"])


def test_a_player_is_sent_to_another_one(bench: Bench, tmp_path: Path, window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only with PalDefender and RCON, and only between two who are online."""
    objEngine, objBoss = bench.objEngine, Person("Boss", frozenset({"kick"}))
    (bench.pthRoot / "players.json").write_text(json.dumps([ANA, BOB]))
    bench.up()
    until(lambda: len(objEngine.client().players()) == 2)
    objBrowser = Open(bench, tmp_path).browser("moderator")
    assert objBrowser.ask("GET", "/api/players")[1]["bring"] is False
    with pytest.raises(guard.GuardError, match="needs PalDefender"):
        actions.perform(objEngine, objBoss, *actions.split("teleport Ana Bob"))
    lstSaid: list[str] = []
    monkeypatch.setattr(type(objEngine), "can_bring", property(lambda _objEngine: True))
    monkeypatch.setattr(objEngine, "run_command", lstSaid.append)
    assert "Ana was sent to Bob" in actions.perform(objEngine, objBoss, *actions.split("teleport Ana Bob"))
    dicWish = {"action": "teleport", "with": {"player": "steam_2", "to": "steam_1"}}
    assert objBrowser.ask("GET", "/api/players")[1]["bring"] is True
    assert objBrowser.ask("POST", "/api/act", dicWish)[0] == 200
    assert lstSaid == ["tp steam_1 steam_2", "tp steam_2 steam_1"]
    with pytest.raises(actions.ActionError, match="two different"):
        actions.perform(objEngine, objBoss, *actions.split("teleport Ana Ana"))
    window.open("players")
    wgtPage = window.page
    spin(lambda: len(wgtPage.tblOnline.objModel.lstItems) == 2)
    assert not wgtPage.btnTeleport.isHidden() and not wgtPage.btnGiveAll.isHidden()
