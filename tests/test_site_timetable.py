"""Checks the timetable on the control panel: what it shows, every change, and what it refuses."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, until
from test_site_server import PASSWORD, Browser, Open
from test_timetable import MONDAY, plan
from xkpal.core import account, free, schedule
from xkpal.core.access import Role
from xkpal.core.settings import WEEKDAYS, PlanSettings
from xkpal.core.site.answers import timetable

# What the page sends for a restart on two days.
RESTART: dict[str, Any] = {"do": "restart", "when": "days", "time": "04:30", "days": ["Mon", "Fri"], "warn_minutes": 5}


@pytest.fixture
def table(bench: Bench, tmp_path: Path) -> Open:
    """An open control panel with the timetable turned on."""
    objOpen = Open(bench, tmp_path)
    bench.enable("timetable")
    until(lambda: bench.objEngine.objFeatures.get("timetable"))
    return objOpen


def send(objBrowser: Browser, strWhat: str, **dicMore: Any) -> tuple[int, dict[str, Any]]:
    """One change to the timetable."""
    return objBrowser.ask("POST", f"/api/timetable/{strWhat}", dicMore)


def rows(objBrowser: Browser) -> list[dict[str, Any]]:
    """Every entry as the page gets it."""
    return objBrowser.ask("GET", "/api/timetable")[1]["plans"]


def worker(objOpen: Open, *lstRights: str) -> Browser:
    """Somebody who only has these rights."""
    objOpen.objEngine.settings.objAccess.lstRoles.append(Role("worker", "Worker", ["view", *lstRights]))
    objOpen.host.objPeople.add("The worker", "worker", PASSWORD)
    return objOpen.browser("worker")


def test_an_entry_is_added_changed_turned_off_and_deleted(table: Open) -> None:
    """All four come out in the settings of the app, and the page says when it happens next."""
    objBrowser, lstPlans = table.browser("owner"), table.objEngine.settings.objTimetable
    assert send(objBrowser, "save", plan=RESTART) == (200, {"said": "Saved."})
    (objPlan,) = lstPlans.lstPlans
    assert (objPlan.strDo, objPlan.strTime, objPlan.lstDays, objPlan.intWarnMinutes) == (
        "restart",
        "04:30",
        ["Mon", "Fri"],
        5,
    )
    until(lambda: rows(objBrowser)[0]["next"] > time.time())
    dicRow = rows(objBrowser)[0]
    assert datetime.fromtimestamp(dicRow["next"]).strftime("%H:%M") == "04:30"
    assert (dicRow["title"], dicRow["words"], dicRow["mine"]) == ("Restart", schedule.plan_words(objPlan), True)
    # The same entry with another time. It keeps its place and whether it is on.
    assert send(objBrowser, "turn", id=objPlan.strId, on=False)[0] == 200
    assert send(objBrowser, "save", id=objPlan.strId, plan=RESTART | {"time": "06:00"})[0] == 200
    (objNew,) = lstPlans.lstPlans
    assert (objNew.strId, objNew.strTime, objNew.blnOn) == (objPlan.strId, "06:00", False)
    assert rows(objBrowser)[0]["next"] == 0
    assert send(objBrowser, "remove", id=objPlan.strId)[0] == 200
    assert not lstPlans.lstPlans
    assert send(objBrowser, "remove", id=objPlan.strId) == (400, {"problem": "That entry is not there any more."})


@pytest.mark.parametrize(
    ("dicMore", "strProblem"),
    [
        ({"days": []}, "Choose at least one day."),
        ({"do": "say", "text": " "}, schedule.MISSING["say"]),
        ({"do": "reset"}, schedule.NO_START),
        ({"do": "preset", "text": "Nobody knows it"}, "That preset is not there any more."),
        ({"when": "once", "date": "2020-01-01"}, "That moment is over. Choose a later one."),
        ({"do": "format the disk"}, "Nothing was changed."),
        ({"do": None}, "Nothing was changed."),
    ],
)
def test_what_cannot_be_planned_is_refused(table: Open, dicMore: dict[str, Any], strProblem: str) -> None:
    """The words say what is missing, and nothing is kept."""
    assert send(table.browser("owner"), "save", plan=RESTART | dicMore) == (400, {"problem": strProblem})
    assert not table.objEngine.settings.objTimetable.lstPlans


def test_nonsense_becomes_the_usual_value(table: Open) -> None:
    """Numbers out of range and wrong types never reach the settings."""
    objBrowser = table.browser("owner")
    dicOdd = RESTART | {
        "warn_minutes": 10**9,
        "every_minutes": "soon",
        "id": "mine",
        "on": False,
        "late": "perhaps",
    }
    assert send(objBrowser, "save", plan=dicOdd)[0] == 200
    (objPlan,) = table.objEngine.settings.objTimetable.lstPlans
    assert objPlan.intWarnMinutes == 60 and objPlan.strTime == "04:30" and objPlan.blnOn and objPlan.blnLate is False
    assert objPlan.strId != "mine"
    assert send(objBrowser, "save", plan=RESTART | {"time": "99:99"}) == (400, {"problem": "Choose a time."})
    assert send(objBrowser, "save", plan="all")[0] == 400
    assert send(objBrowser, "save")[0] == 400


def test_nobody_plans_what_they_may_not_do(table: Open) -> None:
    """Each kind takes its own right. A command of somebody else is not shown to who may not type one."""
    objOwner = table.browser("owner")
    assert send(objOwner, "save", plan=RESTART | {"do": "command", "text": "Broadcast the_password_is_7"})[0] == 200
    strId = table.objEngine.settings.objTimetable.lstPlans[0].strId
    objWorker = worker(table, "power")
    dicAll = objWorker.ask("GET", "/api/timetable")[1]
    assert {strKind for strKind, _strTitle in dicAll["kinds"]} == {"restart", "start", "stop"}
    (dicRow,) = dicAll["plans"]
    assert not dicRow["mine"] and "7" not in dicRow["title"] + dicRow["text"]
    for strWhat, dicMore in (("turn", {"on": False}), ("remove", {}), ("save", {"plan": RESTART})):
        assert send(objWorker, strWhat, id=strId, **dicMore) == (400, {"problem": "You do not have permission to do that."})
    assert send(objWorker, "save", plan=RESTART | {"do": "command", "text": "Shutdown 1"})[0] == 400
    assert send(objWorker, "save", plan=RESTART)[0] == 200
    # Without the right to restart there is no page at all.
    objViewer = table.browser("viewer")
    assert objViewer.ask("GET", "/api/timetable")[0] == 403
    assert send(objViewer, "switch", on=False)[0] == 403


def test_a_hidden_page_is_closed_for_the_timetable_too(table: Open) -> None:
    """Who hides the console does not want commands from this website, planned ones included."""
    table.objEngine.settings.objSite.lstHidden = ["console"]
    objBrowser = table.browser("owner")
    assert "command" not in dict(objBrowser.ask("GET", "/api/timetable")[1]["kinds"])
    assert send(objBrowser, "save", plan=RESTART | {"do": "command", "text": "Save"})[0] == 400
    table.objEngine.settings.objSite.lstHidden = ["timetable"]
    assert objBrowser.ask("GET", "/api/timetable")[0] == 403


def test_the_whole_timetable_is_switched(table: Open) -> None:
    """The switch is the one of the app."""
    objBrowser = table.browser("owner")
    assert objBrowser.ask("GET", "/api/timetable")[1]["on"]
    assert send(objBrowser, "switch", on=False)[0] == 200
    until(lambda: not table.objEngine.objFeatures.get("timetable"))
    assert not objBrowser.ask("GET", "/api/timetable")[1]["on"]


def test_the_website_closes_the_page_with_the_part(table: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """A part that is closed on xkillerclan.com has no page here either."""
    objBrowser = table.browser("owner")
    assert "timetable" in objBrowser.ask("GET", "/api/me")[1]["pages"]
    assert free.switch_of("timetable") == "part.timetable"
    assert free.switch_of("players") == "page.players"
    assert free.switch_of("account") == ""
    monkeypatch.setattr(account, "works", lambda _objEngine, strSwitch, *_lstMore: strSwitch != "part.timetable")
    monkeypatch.setattr(
        account, "refusal", lambda _objEngine, strSwitch, *_lstMore: "Off." if strSwitch == "part.timetable" else ""
    )
    assert objBrowser.ask("GET", "/api/timetable")[0] == 403


def test_the_timetable_has_an_end(table: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody can fill the settings with entries."""
    monkeypatch.setattr(timetable, "MOST", 2)
    objBrowser = table.browser("owner")
    assert [send(objBrowser, "save", plan=RESTART)[0] for _intTry in range(3)] == [200, 200, 400]
    assert len(rows(objBrowser)) == 2


def test_the_coming_week() -> None:
    """Seven days from now on. What is over today is left out, and so is what comes again and again."""
    lstPlans = [
        plan(strId="daily", strWhen="days", strTime="04:00", lstDays=list(WEEKDAYS)),
        plan(strId="evening", strWhen="days", strTime="20:00", lstDays=["Mon"]),
        plan(strId="hourly"),
        plan(strId="party", strWhen="once", strDate=(MONDAY + timedelta(days=5)).date().isoformat(), strTime="03:00"),
        plan(strId="later", strWhen="once", strDate=(MONDAY + timedelta(days=7)).date().isoformat(), strTime="03:00"),
    ]
    lstWeek = schedule.coming_week(lstPlans, MONDAY)
    assert lstWeek[0] == [("20:00", "evening")]
    assert lstWeek[1:5] == [[("04:00", "daily")]] * 4
    assert lstWeek[5] == [("03:00", "party"), ("04:00", "daily")]
    assert len(lstWeek) == 7 and schedule.coming_week([], MONDAY) == [[]] * 7


def test_a_program_is_only_chosen_in_the_window(table: Open) -> None:
    """Not even the owner plans one from afar, because then a stolen password would run anything on this computer."""
    objBrowser = table.browser("owner")
    assert "program" not in dict(objBrowser.ask("GET", "/api/timetable")[1]["kinds"])
    assert send(objBrowser, "save", plan=RESTART | {"do": "program", "text": "/bin/sh"})[0] == 400
    assert not table.objEngine.settings.objTimetable.lstPlans
    table.objEngine.settings.objTimetable.lstPlans.append(
        PlanSettings(strId="p", strDo="program", strText="/home/mia/night.sh")
    )
    (dicRow,) = objBrowser.ask("GET", "/api/timetable")[1]["plans"]
    assert not dicRow["mine"] and "mia" not in str(dicRow)
    assert send(objBrowser, "save", id="p", plan=RESTART)[0] == 400
