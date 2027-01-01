"""Time online: what counts as there, planned, broken and not known, and what a promise costs."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog

from conftest import Bench, spin, until
from test_site_server import Open
from xkpal.core import online, schedule
from xkpal.core.access import Role
from xkpal.core.events import Event, Kind
from xkpal.core.online import BROKEN, BUSY, DOWN, OFF, PLANNED, UNKNOWN, UP, OnlineLog
from xkpal.ui.forms import Choice

NOON = datetime(2026, 11, 10, 12).timestamp()


@pytest.fixture
def log(tmp_path: Path) -> OnlineLog:
    """An empty log."""
    return OnlineLog(tmp_path / "online.json")


def walk(objLog: OnlineLog, dblAt: float, *tupSeen: tuple[str, int]) -> float:
    """Looks at the server every minute, and sees each thing for so many minutes."""
    for strSeen, intMinutes in tupSeen:
        for _intMinute in range(intMinutes):
            objLog.note(dblAt, strSeen, strWhy="It closed")
            dblAt += 60
    return dblAt


def minutes(objLog: OnlineLog, strDay: str = "2026-11-10") -> tuple[float, ...]:
    """The times of a day: there, planned, broken and not known."""
    dicDay = next(dicOne for dicOne in objLog.month(strDay[:7])["days"] if dicOne["day"] == strDay)
    return tuple(dicDay[strName] / 60 for strName in online.TIMES)


def test_a_restart_is_planned_and_a_crash_is_not(log: OnlineLog) -> None:
    """Both close the server. The first start of all counts for nothing, as nobody could play before."""
    walk(log, NOON, (BUSY, 5), (UP, 60), (BUSY, 3), (UP, 30), (BROKEN, 1), (DOWN, 4), (BUSY, 2), (UP, 10), (DOWN, 50))
    assert minutes(log) == (100, 3, 7, 0)
    dicMonth = log.month("2026-11")
    assert [(dicOne["to"] - dicOne["from"], dicOne["why"]) for dicOne in dicMonth["breaks"]] == [(420, "It closed")]
    assert dicMonth["share"] == 93.45
    assert log.strNow == OFF


def test_a_night_is_cut_at_midnight(log: OnlineLog) -> None:
    """Every day gets its own part."""
    walk(log, datetime(2026, 11, 10, 23, 50).timestamp(), (UP, 31))
    assert (minutes(log), minutes(log, "2026-11-11")) == ((10, 0, 0, 0), (20, 0, 0, 0))


def test_what_nobody_saw_is_not_guessed(log: OnlineLog, tmp_path: Path) -> None:
    """After the app was closed: a server that ran on was there, one that began later leaves a gap."""
    dblAt = walk(log, NOON, (UP, 11)) - 60
    log.keep()
    objRan, objAnew = OnlineLog(tmp_path / "online.json"), OnlineLog(tmp_path / "online.json")
    objRan.note(dblAt + 3600, UP, dblStarted=NOON - 50)
    assert minutes(objRan) == (70, 0, 0, 0)
    objAnew.note(dblAt + 3600, UP, dblStarted=dblAt + 3000)
    assert minutes(objAnew) == (20, 0, 0, 50)
    # A computer that slept while the app was open saw nothing either.
    objAnew.note(dblAt + 7200, UP, dblStarted=dblAt + 3000)
    assert minutes(objAnew) == (20, 0, 0, 110)


def test_it_stays_broken_over_a_restart_of_the_app(log: OnlineLog, tmp_path: Path) -> None:
    """Nobody brought the server back, so the same break goes on."""
    dblAt = walk(log, NOON, (UP, 5), (BROKEN, 1), (DOWN, 2))
    objAgain = OnlineLog(tmp_path / "online.json")
    walk(objAgain, dblAt, (DOWN, 3), (UP, 1))
    assert minutes(objAgain) == (5, 0, 6, 0)
    assert [dicOne["to"] - dicOne["from"] for dicOne in objAgain.month("2026-11")["breaks"]] == [360]


def test_a_promise(log: OnlineLog) -> None:
    """99 percent of 1000 minutes allow 10 of them. It was 30, so 20 are owed."""
    walk(log, NOON, (UP, 485), (BROKEN, 30), (UP, 486))
    dicMonth = log.month("2026-11", 99)
    assert (dicMonth["share"], round(dicMonth["owed"] / 60)) == (97.0, 20)
    assert log.month("2026-11", 90)["owed"] == 0
    # Never rounded up to a promise that was not kept.
    assert online.share({UP: 99999.0, BROKEN: 1.0}) == 99.99
    assert online.share({UP: 0.0, BROKEN: 0.0}) is None


def test_what_happened_is_counted(log: OnlineLog) -> None:
    """Restarts, crashes and backups as numbers, updates in words, and the reason from the crash detective."""
    walk(log, NOON, (UP, 1), (BROKEN, 1))
    for strKind, strTitle in (
        (Kind.BACKUP_DONE, "Backup made"),
        (Kind.BACKUP_DONE, "Backup made"),
        (Kind.RESTARTING, "Restart in progress"),
        (Kind.UPDATED, "Server updated"),
        (Kind.CRASH_REASON, "A mod broke it"),
        (Kind.CHAT, "Somebody said something"),
    ):
        log.hear(Event(strKind, strTitle, dblAt=NOON + 120))
    dicMonth = log.month("2026-11")
    assert (dicMonth["backups"], dicMonth["restarts"], dicMonth["crashes"]) == (2, 1, 0)
    assert [dicOne["title"] for dicOne in dicMonth["done"]] == ["Server updated"]
    assert dicMonth["breaks"][0]["why"] == "A mod broke it"


@pytest.mark.parametrize("strBad", ["", "[]", '{"days": {"x": 1, "2026-11-10": 3}, "breaks": [3], "now": 4}', '{"days": 5}'])
def test_a_damaged_file_begins_anew(tmp_path: Path, strBad: str) -> None:
    """Nothing in it can stop the app."""
    (tmp_path / "online.json").write_text(strBad)
    assert OnlineLog(tmp_path / "online.json").month("2026-11")["share"] is None


def test_old_days_go(log: OnlineLog) -> None:
    """The file never grows without end."""
    dtmDay = date.today() - timedelta(days=500)
    for intDay in range(500):
        dblAt = datetime.combine(dtmDay + timedelta(days=intDay), datetime.min.time()).timestamp() + 3600
        log._add(UP, dblAt, dblAt + 60)
    log.keep()
    assert len(log._dicDays) == online.DAYS_KEPT
    assert len(log.lately(90)) == 90 and log.lately(90)[-1]["day"] == date.today().isoformat()
    assert len(log.months()) >= 13


def test_the_engine_tells_it(bench: Bench) -> None:
    """A real start, a restart, a crash and a stop."""
    objLog = bench.objEngine.objOnline
    assert objLog.strNow == OFF
    bench.up()
    until(lambda: objLog.strNow == UP)
    bench.objEngine.restart_server()
    until(lambda: objLog.strNow == PLANNED)
    bench.ready()
    until(lambda: objLog.strNow == UP)
    bench.objEngine.objProcess.find().kill()
    until(lambda: objLog.strNow == BROKEN)
    bench.objEngine.start_server()
    until(lambda: objLog.strNow == UP)
    bench.objEngine.stop_server()
    until(lambda: objLog.strNow == OFF)
    dicMonth = objLog.month(date.today().isoformat()[:7])
    assert len(dicMonth["breaks"]) == 1 and dicMonth["breaks"][0]["to"]
    assert dicMonth["breaks"][0]["why"].startswith("It closed without being asked to.")
    assert dicMonth["restarts"] == 1 and dicMonth["crashes"] == 1
    assert dicMonth[UNKNOWN] == 0


def test_the_control_panel_gives_the_report(bench: Bench, tmp_path: Path) -> None:
    """Whoever may not read the events sees that it broke, but not why."""
    objOpened = Open(bench, tmp_path)
    objEngine = bench.objEngine
    dblNow = datetime.now().timestamp()
    objEngine.objOnline._add(UP, dblNow - 99, dblNow)
    objEngine.objOnline._add(BROKEN, dblNow - 1, dblNow)
    objEngine.objOnline._lstBreaks.append(online.Break(dblNow - 9, dblNow - 8, "A mod broke it"))
    objEngine.objOnline.hear(Event(Kind.UPDATED, "Server updated"))
    objEngine.settings.objServer.strPromise = "99.9"
    objOwner, objViewer = objOpened.browser("owner"), objOpened.browser("viewer")
    intStatus, dicAll = objOwner.ask("GET", "/api/report?month=2001-77")
    assert intStatus == 200 and dicAll["month"] == date.today().isoformat()[:7] == dicAll["months"][0]
    assert dicAll["share"] == 99.0 and dicAll["promise"] == 99.9 and dicAll["owed"] > 0
    assert dicAll["breaks"][0]["why"] == "A mod broke it" and dicAll["done"][0]["title"] == "Server updated"
    objEngine.settings.objAccess.lstRoles = [Role("viewer", "Viewer", ["view"])]
    dicLess = objViewer.ask("GET", "/api/report")[1]
    assert dicLess["breaks"][0]["why"] == "" and dicLess["done"] == []
    assert objOpened.browser().ask("GET", "/api/report")[0] == 401
    objEngine.settings.objSite.lstHidden = ["report"]
    assert objOwner.ask("GET", "/api/report")[0] in (403, 404)


def test_visitors_see_the_days_and_the_plans_but_not_why(bench: Bench, tmp_path: Path) -> None:
    """The element of the website."""
    objOpened = Open(bench, tmp_path)
    objEngine, objValues = bench.objEngine, objOpened.host.objValues
    dblNow = datetime.now().timestamp()
    objEngine.objOnline._add(UP, dblNow - 99, dblNow)
    objEngine.objOnline._lstBreaks.append(online.Break(dblNow - 9, dblNow - 8, "A mod broke it"))
    objNow = replace(
        objEngine.objSnapshot,
        tupPlans=((dblNow + 50, "say", "Hello"), (dblNow + 60, "update", "Update")),
        dblRestartAt=dblNow + 30,
    )
    objEngine.objSnapshot = objNow
    dicAll = objValues._uptime({"most": 7})
    assert [dicOne["what"] for dicOne in dicAll["plans"]] == [schedule.TITLES["restart"], schedule.TITLES["update"]]
    assert len(dicAll["days"]) == 7 and dicAll["share"] == 100 and "mod" not in str(dicAll)
    assert objValues._uptime({"most": 7, "plans": False})["plans"] == []


def test_the_window_shows_a_month(bench: Bench, window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The tab, the promise, and the table for a spreadsheet."""
    objLog = bench.objEngine.objOnline
    dblNow = datetime.now().timestamp()
    objLog._add(UP, dblNow - 50, dblNow)
    objLog._add(BROKEN, dblNow - 50, dblNow)
    objLog._lstBreaks.append(online.Break(dblNow - 50, 0.0, "A mod broke it"))
    window.open("console")
    window.page.show_detail("Report")
    window.page.refresh()
    pnlReport = window.page.pnlReport
    assert pnlReport.dicFacts["share"].lblWhen.text() == "50%"
    assert pnlReport.dicFacts["owed"].isHidden()
    cboPromise = next(cboOne for cboOne in pnlReport.findChildren(Choice) if cboOne.findData("99.9") > 0)
    cboPromise.setCurrentIndex(cboPromise.findData("99.9"))
    assert bench.objEngine.settings.objServer.strPromise == "99.9" and not pnlReport.dicFacts["owed"].isHidden()
    assert pnlReport.tblBreaks.objModel.lstItems[0]["why"] == "A mod broke it"
    pthTable = tmp_path / "month.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_varAll: (str(pthTable), "")))
    pnlReport._save()
    spin(pthTable.is_file)
    strTable = pthTable.read_text("utf-8-sig")
    assert date.today().isoformat() in strTable and "A mod broke it" in strTable
    pnlReport.wgtBars.grab()
