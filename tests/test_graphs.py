"""The graphs: what is remembered for how long, pauses that stay pauses, and the large view."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from conftest import Bench, spin
from test_site_server import Open, opened
from xkpal.core.metrics import BREAK, SLOT, STEP, WEEK, MetricHistory, Sample, pieces, stretches
from xkpal.ui import graphs, homecards

__all__ = ["opened"]


def test_five_minutes_become_one_reading(tmp_path: Path) -> None:
    """The most players and memory count, the rest is the average, and a server that starts has no speed yet."""
    objHistory = MetricHistory(tmp_path / "graph.json")
    dblStart = (time.time() - 3600) // SLOT * SLOT
    for intIndex, (intPlayers, intFps) in enumerate(((1, 0), (7, 60), (2, 50))):
        objHistory.add(10.0 * intIndex, 100 * intPlayers, intPlayers, intFps, dblStart + intIndex * STEP)
    objHistory.add(50.0, 5, 0, 40, dblStart + SLOT)
    objFirst, objSecond = objHistory.week()
    assert (objFirst.dblCpu, objFirst.intMemory, objFirst.intPlayers, objFirst.intFps) == (10.0, 700, 7, 55)
    assert objSecond.intPlayers == 0
    assert len(objHistory.samples()) == 4


def test_the_week_survives_a_restart_of_the_app(tmp_path: Path) -> None:
    """The file brings back seven days, and the newest six hours of it stand in for the readings that are gone."""
    dblNow, objHistory = time.time(), MetricHistory(tmp_path / "graph.json")
    for intHour in range(24):
        objHistory.add(1.0, 2, 3, 4, dblNow - 3600 * (24 - intHour))
    objHistory.keep()
    objLater = MetricHistory(tmp_path / "graph.json")
    assert len(objLater.week()) == 24
    assert 5 <= len(objLater.samples()) <= 6
    assert objLater.week()[-1].intPlayers == 3


@pytest.mark.parametrize("strFile", ["", "{", "{}", "[1, 2]", '[["a", 1, 1, 1, 1], [1, 2, 3], null]'])
def test_a_broken_file_only_costs_the_graph(tmp_path: Path, strFile: str) -> None:
    """The app starts with an empty graph, and the next reading is kept again."""
    (tmp_path / "graph.json").write_text(strFile, encoding="utf-8")
    objHistory = MetricHistory(tmp_path / "graph.json")
    assert objHistory.week() == []
    objHistory.add(1.0, 2, 3, 4)
    assert len(json.loads((tmp_path / "graph.json").read_text(encoding="utf-8"))) == 1


def test_only_what_can_be_true_is_read(tmp_path: Path) -> None:
    """Readings from the future, from long ago, out of order or below zero are left out."""
    dblNow = time.time()
    lstRows = [[dblNow - WEEK - 60, 1, 1, 1, 1], [dblNow - 900, 1, 1, 1, 1], [dblNow - 1200, 1, 1, 1, 1]]
    lstRows += [[dblNow - 600, -5, 1, 1, 1], [dblNow - 300, 1, 1, 1e300, 1], [dblNow + 900, 1, 1, 1, 1]]
    (tmp_path / "graph.json").write_text(json.dumps(lstRows), encoding="utf-8")
    assert [round(dblNow - objOne.dblAt) for objOne in MetricHistory(tmp_path / "graph.json").week()] == [900]


def test_a_folder_that_cannot_be_written(tmp_path: Path) -> None:
    """A full or locked disk must not stop the app from watching the server."""
    (tmp_path / "graph.json").mkdir()
    objHistory = MetricHistory(tmp_path / "graph.json")
    objHistory.add(1.0, 2, 3, 4)
    assert len(objHistory.samples()) == 1


def test_a_clock_that_was_set_back(tmp_path: Path) -> None:
    """The curve never runs backwards."""
    dblNow, objHistory = time.time(), MetricHistory(tmp_path / "graph.json")
    for dblAt in (dblNow - 3000, dblNow - 2000, dblNow - 1000, dblNow - 2500):
        objHistory.add(1.0, 2, 3, 4, dblAt)
    for lstReadings in (objHistory.samples(), objHistory.week()):
        lstTimes = [objOne.dblAt for objOne in lstReadings]
        assert lstTimes == sorted(lstTimes)


def test_pauses_stay_pauses() -> None:
    """A list is cut where nothing was read for a while, also when several readings become one."""
    assert stretches([], []) == []
    assert stretches("abcd", [0, 10, 10 + BREAK + 1, 20 + BREAK]) == [["a", "b"], ["c", "d"]]
    lstTimes = [*range(0, 3000, 300), *range(9000, 12000, 300)]
    lstPieces = pieces([Sample(dblAt, 1.0, 1, dblAt // 300, 60) for dblAt in lstTimes], 5)
    assert [len(lstPiece) for lstPiece in lstPieces] == [3, 3]
    assert lstPieces[0][0].intPlayers == 3


def _week(bench: Bench) -> None:
    """Gives the server a week with one pause."""
    dblNow = time.time()
    bench.objEngine.objMetrics._lstSamples.clear()
    for intIndex in range(7 * 24 * 12):
        if not 500 < intIndex < 700:
            bench.objEngine.objMetrics.add(20.0, 1024**3, intIndex % 9, 60, dblNow - WEEK + (intIndex + 1) * SLOT)


def test_the_control_panel_gets_a_week(opened: Open, bench: Bench) -> None:
    """Few enough rows for a screen, and one of them says that there was a pause before it."""
    _week(bench)
    objBrowser = opened.browser("owner")
    intStatus, lstRows = objBrowser.ask("GET", "/api/graph?days=7")
    assert intStatus == 200 and 300 < len(lstRows) < 420
    assert [lstRow[5] for lstRow in lstRows].count(1) == 1
    assert max(lstRow[3] for lstRow in lstRows) == 8
    assert lstRows[-1][0] - lstRows[0][0] > WEEK * 0.98
    lstHours = objBrowser.ask("GET", "/api/graph")[1]
    assert lstHours[-1][0] - lstHours[0][0] < 6.1 * 3600


def test_the_large_view(window: Any) -> None:
    """It opens with the number that was clicked, shows both lengths, and says the highest and the usual value."""
    objEngine, dblNow = window.objEngine, time.time()
    for intIndex in range(400):
        objEngine.objMetrics.add(20.0, 1024**3, 8 if intIndex == 5 else 2, 60, dblNow - (400 - intIndex) * SLOT)
    wgtNumbers = window.page.findChild(homecards.Numbers)
    objLarge = graphs.Graphs(window, wgtNumbers.tupReadings, 0)
    objLarge.show()
    spin(lambda: objLarge.wgtChart.isVisible())
    assert "2 players" in objLarge.lblFacts.text() and "8 players" not in objLarge.lblFacts.text()
    objLarge.wgtLong.pick(1)
    objLarge.wgtLong.sigChosen.emit(1)
    assert "8 players" in objLarge.lblFacts.text()
    objLarge.wgtWhat.pick(3)
    objLarge.wgtWhat.sigChosen.emit(3)
    assert "20%" in objLarge.lblFacts.text()
    assert not objLarge.grab().isNull()
    objLarge.close()
    QApplication.processEvents()
