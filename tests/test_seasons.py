"""Seasons: the table of the best, the new world, and the old one that stays."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton

from conftest import Bench, spin, until
from xkpal.core import backup, saves, schedule, seasons
from xkpal.core.seasons import SeasonLog
from xkpal.core.settings import PlanSettings
from xkpal.ui.widgets import Ask

WORLD = Path(__file__).parent / "worlds" / "now"


def test_what_comes_next() -> None:
    """A number goes up by one, and a name without one gets one."""
    assert [seasons.following(strName) for strName in ("Season 1", "Winter 2026", "S9", "Ice age")] == [
        "Season 2",
        "Winter 2027",
        "S10",
        "Ice age 2",
    ]


def test_the_table_of_a_real_world() -> None:
    """The best player comes first."""
    lstPlayers, lstGuilds = seasons.table(WORLD)
    assert lstPlayers and lstPlayers[0]["level"] == max(dicOne["level"] for dicOne in lstPlayers)
    assert all(dicOne["people"] > 0 for dicOne in lstGuilds)


def test_the_log_survives(tmp_path: Path) -> None:
    """What was written is read again, and a file that broke counts as empty."""
    objLog = SeasonLog(tmp_path / "seasons.json")
    objLog.turn("A" * 32, [{"name": "Mia", "level": 50, "pals": 9}], [], "The ice age")
    objAgain = SeasonLog(tmp_path / "seasons.json")
    assert objAgain.objNow.strName == "The ice age" and objAgain.lstPast == objLog.lstPast
    assert (objAgain.name_of("a" * 32), objAgain.name_of("B" * 32)) == ("Season 1", "")
    (tmp_path / "seasons.json").write_text('{"past": [3], "now": 7}')
    assert SeasonLog(tmp_path / "seasons.json").objNow.strName == "Season 1"


def begin(bench: Bench) -> str:
    """Gives the server a real world, and its ID."""
    objEngine = bench.objEngine
    objEngine.import_world(WORLD)
    until(lambda: not objEngine.busy)
    return saves.active_world(objEngine.objLayout)


def test_a_season_ends(bench: Bench) -> None:
    """The server goes on in a new world. The old one, its table and a backup stay."""
    objEngine, strOld = bench.objEngine, begin(bench)
    bench.enable("player_log")
    bench.up()
    until(lambda: objEngine.objFeatures.get("player_log").dicVisitors)
    objEngine.next_season()
    bench.ready()
    objLog = objEngine.objSeasons
    assert [objOne.strName for objOne in objLog.lstPast] == ["Season 1"] and objLog.objNow.strName == "Season 2"
    assert objLog.lstPast[0].strWorldId == strOld and objLog.lstPast[0].lstPlayers == seasons.table(WORLD)[0]
    assert saves.active_world(objEngine.objLayout) != strOld
    assert (objEngine.objLayout.worlds / strOld / "Level.sav").is_file()
    assert "season" in {objOne.strReason for objOne in backup.list_backups(objEngine.backup_folder)}
    assert "Season 1 is over, Season 2 begins" in bench.titles()
    # Back to the old world, which is how somebody visits it.
    objEngine.switch_world(strOld)
    bench.ready()
    assert saves.active_world(objEngine.objLayout) == strOld


def test_a_world_that_cannot_be_read_ends_too(bench: Bench) -> None:
    """A newer Palworld can write in a way nobody knows yet. The season ends without a table, and that is said."""
    objEngine, strOld = bench.objEngine, begin(bench)
    (objEngine.objLayout.worlds / strOld / "Level.sav").write_bytes(b"not a world at all")
    objTask = objEngine.next_season("Spring")
    assert objTask.objFinished.wait(60) and not objTask.strProblem
    assert objEngine.objSeasons.lstPast[0].lstPlayers == [] and objEngine.objSeasons.objNow.strName == "Spring"
    assert "could not be read" in next(
        objOne.strDetail for objOne in objEngine.objHistory.recent() if "is over" in objOne.strTitle
    )


def test_without_a_world_there_is_nothing_to_end(bench: Bench) -> None:
    """A server that never ran keeps its first season."""
    objEngine = bench.objEngine
    for objWorld in saves.list_worlds(objEngine.objLayout):
        (objWorld.pthFolder / "Level.sav").unlink()
    objTask = objEngine.next_season()
    assert objTask.objFinished.wait(60) and "no season to end" in objTask.strProblem
    assert not objEngine.objSeasons.lstPast


@pytest.mark.parametrize(
    ("strWhen", "intEvery", "blnFine"),
    [("once", 360, True), ("days", 360, False), ("every", 360, False), ("every", 43200, True)],
)
def test_nobody_plans_a_season_for_every_night(strWhen: str, intEvery: int, blnFine: bool) -> None:
    """The usual choice of the timetable is every day, which would leave a world behind each night."""
    strDay = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400 * 3))
    objPlan = PlanSettings("a", strDo="season", strWhen=strWhen, strDate=strDay, intEveryMinutes=intEvery)
    assert (schedule.problem_in(objPlan, time.time()) == "") == blnFine


def test_the_page_ends_it_and_shows_the_table(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """The button asks for the next name, and the list shows who came first."""
    strOld = begin(bench)
    window.open("backups")
    wgtSeasons = window.page.wgtSeasons
    monkeypatch.setattr(Ask, "words", staticmethod(lambda *_varWhat, **_varMore: "Winter"))
    wgtSeasons.btnEnd.click()
    spin(lambda: wgtSeasons.tblPast.objModel.lstItems)
    assert bench.objEngine.objSeasons.objNow.strName == "Winter"
    spin(lambda: wgtSeasons.wgtNow.lblName.text() == "Winter")
    spin(lambda: "Season 1" in [window.page._called(objOne) for objOne in window.page.tblWorlds.objModel.lstItems])
    assert bench.objEngine.objSeasons.name_of(strOld) == "Season 1"
    lstSeen = []
    monkeypatch.setattr(Ask, "exec", lambda objDialog: lstSeen.append(objDialog.tblPlayers.objModel.lstItems))
    wgtSeasons.tblPast.tblView.selectRow(0)
    next(btnOne for btnOne in wgtSeasons.findChildren(QPushButton) if btnOne.text() == "Show table").click()
    assert lstSeen and lstSeen[0] == seasons.table(WORLD)[0]
