"""The cards of the Players page and the overview of the Protection page."""

from __future__ import annotations

import time

from conftest import spin
from xkpal.core.busyhours import BusyHours, slot
from xkpal.core.parts.playerlog import Visitor
from xkpal.core.watching.areas import AREAS, State


def _area(strTitle: str):
    """One part that can be protected, by its name."""
    return next(objArea for objArea in AREAS if objArea.strTitle == strTitle)


def test_one_part_does_not_bring_the_others_with_it(bench) -> None:
    objEngine = bench.objEngine
    objPlayers = _area("Players")
    assert not objEngine.settings.dicFeatures.get(objPlayers.strFeature)
    objPlayers.turn_on_alone(objEngine)
    lstOn = [objArea.strTitle for objArea in AREAS if objArea.state(objEngine) is State.ON]
    assert "Players" in lstOn
    assert "The world" not in lstOn
    objPlayers.turn_off(objEngine)
    assert objPlayers.state(objEngine) is State.OFF
    assert not objEngine.settings.dicFeatures[objPlayers.strFeature]


def test_a_part_that_stays_keeps_the_watch_on(bench) -> None:
    objEngine = bench.objEngine
    objPlayers, objWorld = _area("Players"), _area("The world")
    objPlayers.turn_on_alone(objEngine)
    objWorld.turn_on_alone(objEngine)
    objPlayers.turn_off(objEngine)
    assert objWorld.state(objEngine) is State.ON


def test_the_ring_counts_what_is_protected(bench, window) -> None:
    from xkpal.ui.shielded import Overview

    lstTold: list[bool] = []
    wgtOverview = Overview(window, lambda: lstTold.append(True))
    wgtOverview.refresh()
    assert wgtOverview.lblState.text().startswith("0 of ")
    wgtOverview.btnAll.click()
    assert lstTold
    assert wgtOverview.lblState.text() == "Everything is protected"
    assert wgtOverview.btnAll.isHidden()
    next(wgtPart for wgtPart in wgtOverview.lstParts if wgtPart.objArea.strTitle == "Players").chkOn.click()
    assert not wgtOverview.btnAll.isHidden()
    assert len(lstTold) == 2


def test_the_chosen_player_of_the_history_is_shown(bench, window) -> None:
    from xkpal.ui.pages.players import Players

    wgtPlayers = Players(window)
    objVisitor = Visitor("steam_7", "Zoe", 1000.0, 2000.0, dblSeconds=7200, intLevel=31, intVisits=4)
    wgtPlayers.tblPast.fill([objVisitor])
    assert wgtPlayers.pnlPast.wgtAll.isHidden()
    wgtPlayers.tblPast.tblView.selectRow(0)
    assert wgtPlayers.pnlPast.lblName.text() == "Zoe"
    assert wgtPlayers.pnlPast.dicFacts["played"].lblWhen.text() == "2 hours"
    assert wgtPlayers.pnlPast.dicFacts["ping"].isHidden()
    wgtPlayers.tblPast.fill([])
    assert wgtPlayers.pnlPast.isHidden()


def test_the_restart_moves_to_the_quiet_hour(bench, window) -> None:
    from xkpal.ui.pages.players import Players

    wgtPlayers = Players(window)
    objHours = BusyHours()
    for intSlot in range(len(objHours.lstSeen)):
        objHours.lstSeen[intSlot] = 3600.0
        objHours.lstPlayed[intSlot] = 0.0 if intSlot % 24 == 5 else 3600.0

    class Log:
        """Stands in for the player history."""

        objHours = None

    objLog = Log()
    wgtPlayers.pnlHabits.refresh(objLog)
    assert wgtPlayers.pnlHabits.isHidden()
    objLog.objHours = objHours
    wgtPlayers.pnlHabits.refresh(objLog)
    assert not wgtPlayers.pnlHabits.btnQuiet.isHidden()
    wgtPlayers.pnlHabits.btnQuiet.click()
    objSettings = bench.objEngine.settings
    assert objSettings.objRestart.lstTimes == ["05:00"]
    assert objSettings.dicFeatures["scheduled_restart"]
    wgtPlayers.pnlHabits.refresh(objLog)
    assert wgtPlayers.pnlHabits.btnQuiet.isHidden()
    assert 0 <= slot(time.time()) < 168


def test_a_narrow_table_leaves_out_its_last_columns(window) -> None:
    from xkpal.ui.widgets import Table

    lstColumns = [
        (strName, lambda _strItem, strName=strName: strName * 3, None) for strName in ("Name", "One", "Two", "Three")
    ]
    tblList = Table(lstColumns, "", strIcon="users")
    tblList.resize(1000, 300)
    tblList.fill(["a", "b"])
    assert not any(tblList.tblView.isColumnHidden(intColumn) for intColumn in range(4))
    tblList.resize(260, 300)
    tblList._make_room()
    assert not tblList.tblView.isColumnHidden(0) and not tblList.tblView.isColumnHidden(1)
    assert tblList.tblView.isColumnHidden(3)
    tblList.resize(1000, 300)
    tblList._make_room()
    assert not tblList.tblView.isColumnHidden(3)


def test_the_history_is_exported(bench, window, tmp_path, monkeypatch) -> None:
    from PySide6.QtWidgets import QFileDialog

    from xkpal.ui.pages.players import Players

    pthTable = tmp_path / "players.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_varAll: (str(pthTable), ""))
    bench.enable("player_log")
    spin(lambda: bench.objEngine.objFeatures.get("player_log") is not None)
    wgtPlayers = Players(window)
    wgtPlayers.wgtTabs.pick(3)
    assert not wgtPlayers.btnSave.isEnabled()
    bench.objEngine.objFeatures.get("player_log").dicVisitors["steam_7"] = Visitor("steam_7", "Zoe", 1000.0, 2000.0)
    wgtPlayers.refresh()
    wgtPlayers.btnSave.click()
    spin(pthTable.exists)
    assert "Zoe,steam_7" in pthTable.read_text("utf-8-sig")
