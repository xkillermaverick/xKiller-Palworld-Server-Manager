"""Points for time online, and the shop where players spend them."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import Bench, until
from test_giving import Line
from test_site_server import Open
from xkpal.core import actions, guard
from xkpal.core.access import Person
from xkpal.core.chat import Said
from xkpal.core.engine import Link
from xkpal.core.parts import rewards
from xkpal.core.parts.rewards import Rewards
from xkpal.core.rest import Player
from xkpal.core.settings import Pack
from xkpal.ui.rewards import PackForm

ANA = Player("Ana", "steam_1", intLevel=5)


class Still:
    """The engine with one player who stays, because the real one looks at the server again and again."""

    def __init__(self, objEngine: Any) -> None:
        """Starts with Ana in the game."""
        self._objEngine = objEngine
        self.objSnapshot = SimpleNamespace(enmLink=Link.READY, tupPlayers=(ANA,))

    def __getattr__(self, strName: str) -> Any:
        """Everything else is the real one."""
        return getattr(self._objEngine, strName)


@pytest.fixture
def line(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Line:
    """An open line to PalDefender."""
    objLine = Line()
    monkeypatch.setattr(bench.objEngine, "private_line", lambda: objLine)
    return objLine


@pytest.fixture
def shop(bench: Bench, line: Line) -> Rewards:
    """The part itself, with one player here, and two packs."""
    objEngine = bench.objEngine
    rewards.put(objEngine, Pack(strName="Starter kit", dicItems={"Wood": 50}, dicPals={"Anubis": 3}, blnOnce=True))
    rewards.put(objEngine, Pack(strName="Spheres", intPrice=20, dicItems={"PalSphere_Mega": 5}, intWait=2))
    return Rewards(Still(objEngine))  # type: ignore[arg-type]


def test_points_come_with_the_time(bench: Bench, shop: Rewards) -> None:
    """So many for an hour, and some for the first visit of each day. A gap counts as one minute at most."""
    objOptions = bench.objEngine.settings.objRewards
    objOptions.intHour, objOptions.intDay = 60, 5
    dblStart = 1_800_000_000.0
    for intSecond in range(0, 601, 30):
        shop.tick(dblStart + intSecond)
    assert shop.purse("steam_1").dblPoints == pytest.approx(15)
    shop.tick(dblStart + 3 * 86400)
    assert shop.purse("steam_1").dblPoints == pytest.approx(21)
    # They are still there after the app was closed.
    shop.stop()
    objAgain = Rewards(bench.objEngine)
    objAgain.start()
    assert objAgain.dicPurses["steam_1"].dblPoints == pytest.approx(21)
    shop.objEngine.objSnapshot.tupPlayers = None  # type: ignore[misc]
    shop.tick(dblStart + 3 * 86400 + 30)
    assert shop.purse("steam_1").dblPoints == pytest.approx(21)


def test_things_cost_points_and_come_back_when_refused(bench: Bench, shop: Rewards, line: Line) -> None:
    """Once, again after a while, too poor, a full bag, and half of it."""
    assert "Starter kit" in shop.buy(ANA, "start")
    assert [tupOne[0] for tupOne in line.lstSaid] == ["items", "pals"]
    with pytest.raises(ValueError, match="already"):
        shop.buy(ANA, "STARTER KIT")
    with pytest.raises(ValueError, match="costs 20 points"):
        shop.buy(ANA, "Spheres")
    shop.set_points("steam_1", 50)
    line.strFull = "steam_1"
    with pytest.raises(guard.GuardError, match="full"):
        shop.buy(ANA, "Spheres")
    assert shop.purse("steam_1").dblPoints == 50
    line.strFull = ""
    assert "30 points" in shop.buy(ANA, "Spheres")
    with pytest.raises(ValueError, match="again in"):
        shop.buy(ANA, "Spheres")
    with pytest.raises(ValueError, match="nothing with that name"):
        shop.buy(ANA, "")
    # Who got a part of it does not get the points back, or the items would be free.
    shop.new_world()
    line.strNoRoom = "steam_1"
    bench.objEngine.settings.objRewards.lstPacks[0].intPrice = 10
    with pytest.raises(rewards.giving.Partly, match="Already given"):
        shop.buy(ANA, "Starter kit")
    assert shop.purse("steam_1").dblPoints == 20


def test_the_shop_is_closed_without_paldefender(bench: Bench, shop: Rewards, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody pays for nothing."""
    monkeypatch.setattr(bench.objEngine, "private_line", lambda: None)
    shop.set_points("steam_1", 50)
    with pytest.raises(ValueError, match="closed"):
        shop.buy(ANA, "Spheres")
    assert shop.purse("steam_1").dblPoints == 50


def test_players_type_it_in_the_chat(bench: Bench, shop: Rewards, line: Line, monkeypatch: pytest.MonkeyPatch) -> None:
    """Three words with the mark. Everything else is left to others, and nobody can flood it."""
    lstTold: list[str] = []
    lstSaid: list[Said] = []
    monkeypatch.setattr(shop.objEngine, "tell", lambda _objPlayer, strText: lstTold.append(strText))
    monkeypatch.setattr(shop._objEar, "heard", lambda: [lstSaid.pop(0)] if lstSaid else [])
    dblNow = 1_800_000_000.0
    for intTurn, (strTyped, strAnswer) in enumerate(
        (
            ("!points", "You have 0 points."),
            ("!shop", "Starter kit (0), Spheres (20)"),
            ("!buy starter kit", "Here you are: Starter kit."),
            ("!buy spheres", "That costs 20 points."),
        )
    ):
        lstSaid.append(Said(ANA, strTyped))
        shop.tick(dblNow + intTurn * 10)
        until(lambda intTurn=intTurn: len(lstTold) == intTurn + 1)
        assert strAnswer in lstTold[-1]
    for strTyped in ("points", "!stop", "! buy"):
        lstSaid.append(Said(ANA, strTyped))
        shop.tick(dblNow + 40.5)
    until(lambda: len(lstTold) == 5)
    lstSaid.append(Said(ANA, "!points"))
    shop.tick(dblNow + 41)
    assert len(lstTold) == 5


@pytest.mark.parametrize(
    ("objPack", "strWhy"),
    [
        (Pack(strName="  ", dicItems={"Wood": 1}), "needs a name"),
        (Pack(strName="spheres", dicItems={"Wood": 1}), "this name already"),
        (Pack(strName="Free air"), "Choose something"),
        (Pack(strName="Dear", intPrice=10**9, dicItems={"Wood": 1}), "too large"),
        (Pack(strName="Odd", dicItems={"Nothing": 1}), "nothing called"),
    ],
)
def test_what_cannot_be_sold_is_refused(bench: Bench, shop: Rewards, objPack: Pack, strWhy: str) -> None:
    """Before it is in the shop."""
    with pytest.raises(ValueError, match=strWhy):
        rewards.put(bench.objEngine, objPack)
    assert len(bench.objEngine.settings.objRewards.lstPacks) == 2


def test_the_control_panel_keeps_the_shop(bench: Bench, tmp_path: Path, line: Line) -> None:
    """Turned on, filled, changed and emptied in the browser, and only by who may."""
    objOpen = Open(bench, tmp_path)
    objBrowser = objOpen.browser("owner")
    assert objBrowser.ask("GET", "/api/rewards")[1]["on"] is False
    assert objBrowser.ask("POST", "/api/rewards", {"on": True, "hour": 999999, "day": 7})[0] == 200
    until(lambda: bench.objEngine.objFeatures.get("rewards"))
    dicPack = {"name": "Kit", "price": 5, "items": {"Wood": 3}, "pals": [{"id": "Anubis", "level": 2}], "once": True}
    strId = objBrowser.ask("POST", "/api/rewards/pack", dicPack)[1]["id"]
    assert objBrowser.ask("POST", "/api/rewards/pack", dicPack | {"id": strId, "price": 6})[0] == 200
    assert objBrowser.ask("POST", "/api/rewards/pack", dicPack | {"id": "other"})[0] == 400
    assert objBrowser.ask("POST", "/api/rewards/pack", dicPack | {"name": "x", "items": "y"})[0] == 400
    bench.objEngine.objFeatures.get("rewards").purse("steam_1", "Ana")
    assert objBrowser.ask("POST", "/api/rewards/points", {"id": "steam_1", "points": 12})[0] == 200
    assert objBrowser.ask("POST", "/api/rewards/points", {"id": "steam_9", "points": 12})[0] == 400
    dicAll = objBrowser.ask("GET", "/api/rewards")[1]
    assert (dicAll["hour"], dicAll["day"]) == (10_000, 7)
    assert [(dicOne["name"], dicOne["price"], dicOne["once"]) for dicOne in dicAll["packs"]] == [("Kit", 6, True)]
    assert dicAll["players"] == [{"id": "steam_1", "name": "Ana", "points": 12}]
    assert objBrowser.ask("POST", "/api/rewards/remove", {"id": strId})[0] == 200
    assert objBrowser.ask("GET", "/api/rewards")[1]["packs"] == []
    assert objOpen.browser("moderator").ask("GET", "/api/rewards")[0] == 403


def test_the_app_shows_the_shop(bench: Bench, window: Any, line: Line) -> None:
    """The tab fills itself, and a pack can be opened, changed and given points for."""
    objEngine = window.objEngine
    bench.enable("rewards")
    rewards.put(objEngine, Pack(strName="Kit", dicItems={"Wood": 3}, dicPals={"Anubis": 2}, intExp=5))
    window.open("players")
    wgtPage = window.page
    wgtPage.wgtTabs.pick(4)
    wgtPage.refresh()
    assert [objPack.strName for objPack in wgtPage.objRewards.tblPacks.objModel.lstItems] == ["Kit"]
    objForm = PackForm(window, objEngine.settings.objRewards.lstPacks[0])
    assert objForm.pack == objEngine.settings.objRewards.lstPacks[0]
    objForm.txtName.setText("")
    objForm.accept()
    assert "needs a name" in objForm.lblProblem.text()
    objForm.txtName.setText("Bigger kit")
    objForm.accept()
    assert objForm.result() == objForm.DialogCode.Accepted
    assert objEngine.settings.objRewards.lstPacks[0].strName == "Bigger kit"


def test_points_from_a_bot(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever may give can add points too."""
    objBoss = Person("Boss", frozenset({"give"}))
    monkeypatch.setattr(actions, "find_player", lambda _objEngine, _strWho: ANA)
    with pytest.raises(actions.ActionError, match="Points and shop"):
        actions.perform(bench.objEngine, objBoss, *actions.split("reward Ana 50"))
    bench.enable("rewards")
    until(lambda: bench.objEngine.objFeatures.get("rewards"))
    actions.perform(bench.objEngine, objBoss, *actions.split("reward Ana 50"))
    assert "Ana has 75 points" in str(actions.perform(bench.objEngine, objBoss, *actions.split("reward Ana 25")))
