"""The timetable for servers of other games: what is done at its time, who is warned, and who may plan it."""

from __future__ import annotations

import time
from pathlib import Path

from conftest import Bench, until
from test_games_server import _run, _wait, games, mine  # noqa: F401 - the fixtures are used by their names
from test_site_timetable import rows, send, table, worker  # noqa: F401
from test_timetable import due, plan, put
from xkpal.core import schedule
from xkpal.core.games.server import OFF
from xkpal.core.settings import GameServerSettings


def _log(objServer) -> str:
    """Everything the stand-in wrote."""
    return objServer.objRunner.pthLog.read_text("utf-8")


def test_a_message_at_its_time(bench: Bench, mine) -> None:  # noqa: F811
    """It reaches the players of that server, and not those of Palworld."""
    objPart = put(bench, plan("say", strText="Event tonight", strServer=mine.objOwn.strId))
    _run(mine)
    due(objPart)
    assert _wait(mine, lambda: "[Server] Event tonight" in _log(mine))
    assert schedule.title_for(bench.objEngine.settings, objPart._plans()[0]) == "My world: Send a message: Event tonight"


def test_a_server_that_is_off_hears_nothing(bench: Bench, mine) -> None:  # noqa: F811
    """The entry says so, and it starts nothing."""
    objPart = put(bench, plan("restart", strServer=mine.objOwn.strId))
    due(objPart)
    until(lambda: objPart.dicMarks["one"].strNote == "The server was off.")
    assert mine.strState == OFF


def test_players_hear_of_a_restart_before(bench: Bench, mine) -> None:  # noqa: F811
    """Ten minutes before, again at five and at one, and then it restarts."""
    objPart = put(bench, plan("restart", strServer=mine.objOwn.strId, intWarnMinutes=10))
    _run(mine)
    mine.objRunner.press("join Olive")
    assert _wait(mine, lambda: mine.players == 1)
    dblFirst = mine._dblStarted
    until(lambda: "one" in objPart.dicDue)
    # Due in ten minutes from now.
    objPart.dicMarks["one"].dblFrom -= objPart.dicDue["one"] - time.time() - 599
    assert _wait(mine, lambda: "[Server] Restart in 10 minutes." in _log(mine))
    dblAt = mine._tupClosing[0]
    mine.tick(dblAt - 299)
    mine.tick(dblAt - 59)
    assert _wait(mine, lambda: "[Server] Restart in 1 minute." in _log(mine))
    assert "[Server] Restart in 5 minutes." in _log(mine)
    mine.tick(dblAt + 1)
    assert _wait(mine, lambda: mine._dblStarted > dblFirst and mine.objTask is None)
    assert mine._tupClosing is None


def test_it_is_stopped_at_its_time(bench: Bench, mine) -> None:  # noqa: F811
    """And stays off."""
    objPart = put(bench, plan("stop", strServer=mine.objOwn.strId))
    _run(mine)
    due(objPart)
    assert _wait(mine, lambda: mine.strState == OFF and mine.objTask is None)
    assert not mine.objOwn.blnOn


def test_entries_go_with_their_server(bench: Bench, games, mine) -> None:  # noqa: F811
    """Nobody has to tidy up after one that was taken off the list."""
    put(bench, plan("start", strServer=mine.objOwn.strId), plan("backup", strId="two"))
    games.remove(mine, blnFiles=False)
    assert [objPlan.strId for objPlan in bench.objEngine.settings.objTimetable.lstPlans] == ["two"]


def test_the_dialog_offers_what_the_server_can_do(window, tmp_path: Path) -> None:
    """Palworld has seasons, other games have not. What was chosen stays where it can."""
    from xkpal.ui.timetable import PlanDialog

    window.objEngine.settings.objGames.lstServers = [GameServerSettings("abc", "minecraft-java", "My world")]
    frmAsk = PlanDialog(window, plan("season"), blnNew=True)
    frmAsk.objDraft.strServer = "abc"
    frmAsk._kinds()
    lstKinds = [frmAsk.cboDo.itemData(intAt) for intAt in range(frmAsk.cboDo.count())]
    assert lstKinds == list(schedule.GAME_TITLES)
    assert frmAsk.objDraft.strDo == "restart"
    frmAsk.objDraft.strServer = ""
    frmAsk._kinds()
    assert frmAsk.objDraft.strDo == "restart" and frmAsk.cboDo.count() == len(schedule.TITLES)


def test_who_may_plan_it_on_the_control_panel(table) -> None:  # noqa: F811
    """It takes the right for other games. A server or a kind that is not there is refused."""
    table.objEngine.settings.objGames.lstServers = [GameServerSettings("abc", "minecraft-java", "My world")]
    dicPlan = {"server": "abc", "do": "restart", "when": "days", "time": "04:30", "days": ["Mon"]}
    objOwner = table.browser("owner")
    assert send(objOwner, "save", plan=dicPlan)[0] == 200
    (dicRow,) = rows(objOwner)
    assert (dicRow["title"], dicRow["mine"]) == ("My world: Restart", True)
    assert objOwner.ask("GET", "/api/timetable")[1]["games"] == [["abc", "My world"]]
    assert send(objOwner, "save", plan=dicPlan | {"server": "other"})[0] == 400
    assert send(objOwner, "save", plan=dicPlan | {"do": "season"}) == (400, {"problem": "Choose what to do."})
    objWorker = worker(table, "power")
    assert objWorker.ask("GET", "/api/timetable")[1]["games"] == []
    assert not rows(objWorker)[0]["mine"]
    assert send(objWorker, "save", plan=dicPlan)[0] == 400
