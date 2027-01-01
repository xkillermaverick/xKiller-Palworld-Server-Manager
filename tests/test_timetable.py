"""The timetable: when something is due, what it does, what it leaves out, and events that end by themselves."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

import pytest

from conftest import Bench, spin, until, words
from xkpal.core import backup, catalog, presets, saves, schedule, settingnames
from xkpal.core.engine import Busy
from xkpal.core.layout import WINDOWS
from xkpal.core.parts.timetable import Timetable
from xkpal.core.process import LaunchError
from xkpal.core.settings import WEEKDAYS, PlanSettings
from xkpal.core.settings.store import SettingsStore
from xkpal.core.steamcmd import SteamError
from xkpal.core.tasks import Task

# A Monday, half past one in the afternoon.
MONDAY = datetime(2026, 12, 28, 13, 30)


def plan(strDo: str = "backup", **dicMore) -> PlanSettings:
    """An entry for every hour, or whatever a test asks for."""
    return PlanSettings(**{"strId": "one", "strDo": strDo, "strWhen": "every", "intEveryMinutes": 60} | dicMore)


def put(bench: Bench, *lstPlans: PlanSettings) -> Timetable:
    """Turns the timetable on with these entries, and hands over the part. The test moves its clock itself."""
    bench.objEngine.settings.objTimetable.lstPlans = list(lstPlans)
    bench.enable("timetable")
    until(lambda: bench.objEngine.objFeatures.get("timetable"))
    objPart = bench.objEngine.objFeatures.get("timetable")
    until(lambda: {objPlan.strId for objPlan in lstPlans} <= objPart.dicMarks.keys())
    return objPart


def due(objPart: Timetable, strId: str = "one", dblAgo: float = 1) -> None:
    """Makes an entry due now, as if the time had come."""
    until(lambda: strId in objPart.dicDue)
    objPart.dicMarks[strId].dblFrom -= objPart.dicDue[strId] - time.time() + dblAgo


def said(bench: Bench) -> str:
    """Everything the stand-in server was told."""
    pthFile = bench.pthRoot / "said.txt"
    return pthFile.read_text() if pthFile.exists() else ""


# When something is due


def test_the_next_time_on_set_days():
    objPlan = plan(strWhen="days", strTime="04:00", lstDays=["Tue", "Fri"])
    assert schedule.next_plan(objPlan, MONDAY.timestamp()) == datetime(2026, 12, 29, 4).timestamp()
    assert schedule.next_plan(objPlan, datetime(2026, 12, 29, 4).timestamp()) == datetime(2027, 1, 1, 4).timestamp()
    objPlan.lstDays = []
    assert schedule.next_plan(objPlan, MONDAY.timestamp()) is None


def test_once_is_over_after_its_moment():
    objPlan = plan(strWhen="once", strDate="2026-12-31", strTime="23:59")
    dblDue = datetime(2026, 12, 31, 23, 59).timestamp()
    assert schedule.next_plan(objPlan, MONDAY.timestamp()) == dblDue
    assert schedule.next_plan(objPlan, dblDue) is None
    objPlan.strDate = "31.12.2026"
    assert schedule.next_plan(objPlan, MONDAY.timestamp()) is None


@pytest.mark.parametrize(
    ("dicTimes", "strWords"),
    [
        ({"intEveryMinutes": 60}, "Every hour"),
        ({"intEveryMinutes": 120}, "Every 2 hours"),
        ({"strWhen": "days", "strTime": "04:00"}, "Every day, 4:00 AM"),
        ({"strWhen": "days", "strTime": "18:30", "lstDays": ["Sun", "Sat"]}, "Sat, Sun, 6:30 PM"),
        ({"strWhen": "days", "lstDays": []}, "Never"),
        ({"strWhen": "once", "strDate": "2026-12-31", "strTime": "23:59"}, "Dec 31, 2026, 11:59 PM"),
    ],
)
def test_the_times_in_words(dicTimes, strWords):
    assert schedule.plan_words(plan(**dicTimes)) == strWords


def test_the_event_log_names_every_entry():
    varOld, varNew = [], [plan("say", strText="Good night"), plan("restart", blnOn=False)]
    assert settingnames.value_of("timetable.plans", varOld) == "Nothing"
    strNew = settingnames.value_of("timetable.plans", varNew)
    assert strNew == "Send a message: Good night, Every hour; Restart, Every hour (off)"


# What it does


def test_a_backup_at_its_time_and_only_once(bench: Bench):
    bench.up()
    objPart = put(bench, plan())
    assert objPart.dicDue["one"] == pytest.approx(time.time() + 3600, abs=30)
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblDone)
    until(lambda: backup.list_backups(bench.objEngine.backup_folder))
    assert objPart.dicMarks["one"].strNote == ""
    dblDone = objPart.dicMarks["one"].dblDone
    time.sleep(1)
    assert objPart.dicMarks["one"].dblDone == dblDone
    assert len(backup.list_backups(bench.objEngine.backup_folder)) == 1
    # It is written down, so a new start of the app knows about it.
    assert Timetable(bench.objEngine).dicMarks["one"].dblDone == dblDone


def test_what_was_missed_is_left_out_or_made_up_for(bench: Bench):
    dtmPast = datetime.now() - timedelta(hours=5)
    dicTimes = {"strWhen": "days", "strTime": f"{dtmPast:%H:%M}", "lstDays": [WEEKDAYS[dtmPast.weekday()]]}
    objPart = put(bench, plan(**dicTimes), plan(**dicTimes, strId="two", blnLate=True))
    for strId in ("one", "two"):
        objPart.dicMarks[strId].dblFrom = time.time() - 86400
    until(lambda: all(objPart.dicMarks[strId].dblDone for strId in ("one", "two")))
    assert objPart.dicMarks["one"].strNote == "The app was closed at that time."
    assert objPart.dicMarks["two"].strNote == ""
    assert "Timetable: Back up was left out" in bench.titles()
    assert all(dblDue > time.time() for dblDue in objPart.dicDue.values())


def test_who_is_playing_decides(bench: Bench):
    bench.up()
    until(lambda: bench.objEngine.objSnapshot.objMetrics and bench.objEngine.objSnapshot.objMetrics.intPlayers)
    objPart = put(bench, plan("save", strWho="empty"), plan("save", strId="two", strWho="wait"))
    due(objPart)
    due(objPart, "two")
    until(lambda: objPart.dicMarks["one"].dblDone)
    assert objPart.dicMarks["one"].strNote == "Somebody was playing."
    time.sleep(1)
    assert not objPart.dicMarks["two"].dblDone
    (bench.pthRoot / "players.json").write_text("[]")
    until(lambda: objPart.dicMarks["two"].dblDone)
    assert objPart.dicMarks["two"].strNote == ""


def test_the_warning_is_over_when_the_time_comes(bench: Bench, monkeypatch: pytest.MonkeyPatch):
    """The players are warned before the time, so the restart itself is on time."""
    bench.up()
    until(lambda: bench.objEngine.objSnapshot.objMetrics and bench.objEngine.objSnapshot.objMetrics.intPlayers)
    lstAsked: list[int] = []
    monkeypatch.setattr(bench.objEngine, "restart_server", lambda intSeconds, strReason="": lstAsked.append(intSeconds))
    objPart = put(bench, plan("restart", intWarnMinutes=10))
    due(objPart, dblAgo=-700)
    time.sleep(1)
    assert not lstAsked
    due(objPart, dblAgo=-590)
    until(lambda: lstAsked)
    assert 580 <= lstAsked[0] <= 590
    # Nobody has to be warned on an empty server, so it waits for the very moment.
    lstAsked.clear()
    (bench.pthRoot / "players.json").write_text("[]")
    until(lambda: not bench.objEngine.objSnapshot.objMetrics.intPlayers)
    due(objPart, dblAgo=-500)
    time.sleep(1)
    assert not lstAsked
    due(objPart)
    until(lambda: lstAsked)
    assert lstAsked == [0]


def test_it_waits_while_something_else_is_being_done(bench: Bench, monkeypatch: pytest.MonkeyPatch):
    lstAsked: list[str] = []

    def back_up(strReason: str) -> None:
        """Is busy the first two times."""
        lstAsked.append(strReason)
        if len(lstAsked) < 3:
            raise Busy("Something else is being done.")

    monkeypatch.setattr(bench.objEngine, "back_up", back_up)
    objPart = put(bench, plan())
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblDone)
    assert lstAsked == ["auto"] * 3
    assert objPart.dicMarks["one"].strNote == ""


def test_nothing_is_told_to_a_server_that_is_off(bench: Bench):
    objPart = put(bench, plan("say", strText="Hello"), plan("start", strId="two"))
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblDone)
    assert objPart.dicMarks["one"].strNote == "The server was off."
    due(objPart, "two")
    bench.ready()
    due(objPart)
    until(lambda: "Hello" in said(bench))


@pytest.mark.parametrize("strNewest", ["100", "101"])
def test_an_update_disturbs_nobody_without_a_newer_version(bench: Bench, monkeypatch: pytest.MonkeyPatch, strNewest):
    objEngine = bench.objEngine
    lstInstalled: list[int] = []
    monkeypatch.setattr(type(objEngine.steamcmd), "latest_build", lambda _objSteam, _objTask: strNewest)
    monkeypatch.setattr(type(objEngine.objLayout), "installed_build", lambda _objLayout: "100")
    monkeypatch.setattr(objEngine, "install_server", lambda intSeconds=0, **_dicMore: lstInstalled.append(intSeconds))
    objPart = put(bench, plan("update"))
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblDone)
    assert objPart.dicMarks["one"].strNote == ""
    assert lstInstalled == ([0] if strNewest == "101" else [])
    objEngine.settings.objServerUpdate.blnStay = True
    objPart.dicMarks["one"].dblDone = 0
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblDone)
    assert objPart.dicMarks["one"].strNote == "The server stays on the version it has."


def test_the_world_starts_over(bench: Bench):
    """A lesson or an event begins with the same world each time, and how the last one ended is kept."""
    objEngine = bench.objEngine
    with pytest.raises(LaunchError, match="starting world"):
        objEngine.start_over()
    bench.up()
    objEngine.stop_server()
    until(lambda: not objEngine.busy)
    pthLevel = saves.list_worlds(objEngine.objLayout)[0].pthFolder / "Level.sav"
    bytStart = pthLevel.read_bytes()
    for _ in range(2):
        backup.create(objEngine.objLayout, objEngine.backup_folder, "auto", Task("Backup"))
    objNew, objOld = backup.list_backups(objEngine.backup_folder)
    for objChosen in (objNew, objOld):
        backup.set_starting_world(objEngine.backup_folder, objChosen)
    # There is one at a time. It is not deleted to make room, and neither is the one before.
    assert sorted(objOne.strReason for objOne in backup.list_backups(objEngine.backup_folder)) == ["manual", "start"]
    assert backup.starting_world(objEngine.backup_folder).dblMadeAt == objOld.dblMadeAt
    pthLevel.write_bytes(bytStart + b"played")
    objPart = put(bench, plan("reset"))
    due(objPart)
    until(lambda: "The world started over" in bench.titles())
    until(lambda: not objEngine.busy)
    assert pthLevel.read_bytes() == bytStart
    assert objPart.dicMarks["one"].strNote == ""
    assert "restore" in {objOne.strReason for objOne in backup.list_backups(objEngine.backup_folder)}


# Events


def _changed(bench: Bench, dicBefore: dict[str, str]) -> set[str]:
    """Which world settings mean something else now."""
    dicNow = bench.objEngine.objWorld.raw()
    return {
        strKey
        for strKey, strValue in dicBefore.items()
        if not catalog.same(catalog.BY_KEY[strKey], dicNow[strKey], strValue)
    }


def test_an_event_ends_by_itself_and_keeps_what_the_user_changed(bench: Bench):
    objPreset = presets.BUILT_IN[1]
    dicBefore = bench.objEngine.objWorld.raw()
    objPart = put(bench, plan("preset", strText=objPreset.strName, intHours=2, intEveryMinutes=600))
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblUntil)
    setBorrowed = _changed(bench, dicBefore)
    assert setBorrowed
    assert setBorrowed <= set(objPreset.dicValues)
    until(lambda: "over" in [tupNext[1] for tupNext in bench.objEngine.objSnapshot.tupPlans])
    assert ("over", f"{objPreset.strName} ends") in [tupNext[1:] for tupNext in bench.objEngine.objSnapshot.tupPlans]
    # The user changes one of them during the event. That one stays.
    strMine = sorted(strKey for strKey in setBorrowed if catalog.BY_KEY[strKey].enmType is catalog.Type.RATE)[0]
    bench.objEngine.change_world_settings({strMine: "1.234000"})
    objPart.dicMarks["one"].dblUntil = time.time() - 1
    until(lambda: any(strOne.startswith("World settings are back") for strOne in bench.titles()))
    assert _changed(bench, dicBefore) == {strMine}
    assert not (bench.objEngine.objPaths.pthRoot / "borrowed.json").exists()


@pytest.mark.parametrize("blnDeleted", [True, False])
def test_an_event_ends_when_it_is_deleted_or_the_timetable_is_off(bench: Bench, blnDeleted):
    dicBefore = bench.objEngine.objWorld.raw()
    objPart = put(bench, plan("preset", strText=presets.BUILT_IN[1].strName, intHours=2, intEveryMinutes=600))
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblUntil)
    if blnDeleted:
        bench.objEngine.settings.objTimetable.lstPlans.clear()
    else:
        bench.objEngine.settings.dicFeatures["timetable"] = False
    bench.objEngine.save_settings()
    until(lambda: not _changed(bench, dicBefore))


def test_two_borrowed_sets_come_off_in_any_order(bench: Bench):
    objLayers, objWorld = bench.objEngine.objLayers, bench.objEngine.objWorld
    strBefore = objWorld.raw()["ExpRate"]
    objLayers.put("theme", "Day", {"ExpRate": "2.000000", "PalCaptureRate": "3.000000"})
    objLayers.put("plan.a", "Event", {"ExpRate": "5.000000"})
    assert float(objWorld.raw()["ExpRate"]) == 5
    objLayers.take("theme")
    assert float(objWorld.raw()["ExpRate"]) == 5
    assert float(objWorld.raw()["PalCaptureRate"]) == 1
    objLayers.take("plan.a")
    assert float(objWorld.raw()["ExpRate"]) == float(strBefore)


def test_a_theme_day_of_an_older_version_is_taken_over(bench: Bench):
    from xkpal.core.layers import THEME, Layers

    objEngine = bench.objEngine
    objEngine.change_world_settings({"ExpRate": "2.000000"})
    pthOld = objEngine.objPaths.pthRoot / "theme-day.json"
    pthOld.write_text(json.dumps({"theme": "Relaxed", "before": {"ExpRate": "1.000000"}}))
    objLayers = Layers(objEngine)
    assert objLayers.name(THEME) == "Relaxed"
    assert not pthOld.exists()
    objLayers.take(THEME)
    assert float(objEngine.objWorld.raw()["ExpRate"]) == 1


def test_a_deleted_preset_is_said_out_loud(bench: Bench):
    objPart = put(bench, plan("preset", strText="Gone"))
    due(objPart)
    until(lambda: objPart.dicMarks["one"].dblDone)
    assert objPart.dicMarks["one"].strNote == "There is no preset called Gone."


# The settings, the page and the dialog


def test_entries_are_kept_and_nonsense_is_put_right(bench: Bench):
    objEngine = bench.objEngine
    objEngine.settings.objTimetable.lstPlans = [plan("say", strText="Hello"), plan("restart", strId="two")]
    objEngine.save_settings()
    pthFile = objEngine.objPaths.settings
    assert SettingsStore(pthFile).objValue.objTimetable.lstPlans == objEngine.settings.objTimetable.lstPlans
    dicAll = json.loads(pthFile.read_text())
    dicAll["timetable"]["plans"][0] |= {"do": "explode", "every_minutes": 0}
    pthFile.write_text(json.dumps(dicAll))
    objRead = SettingsStore(pthFile).objValue.objTimetable.lstPlans[0]
    assert (objRead.strDo, objRead.intEveryMinutes) == (PlanSettings().strDo, 5)


def test_the_page_adds_changes_and_deletes(window, bench: Bench, answers):
    from PySide6.QtWidgets import QPushButton

    from xkpal.ui.timetable import Entries

    bench.enable("timetable")
    window.open("automation")
    spin(lambda: window.findChildren(Entries))
    wgtEntries = window.findChildren(Entries)[0]
    assert "Nothing is planned yet." in words(wgtEntries)
    lstPlans = bench.objEngine.settings.objTimetable.lstPlans

    def add(frmAsk) -> bool:
        """Forgets the message first, then writes one."""
        frmAsk.objDraft.strDo, frmAsk.objDraft.strWhen = "say", "days"
        frmAsk._show()
        frmAsk.accept()
        assert "Write the message first." in words(frmAsk)
        frmAsk.txtWords.setText("Good night")
        frmAsk.objDraft.lstDays = []
        frmAsk.accept()
        assert "Choose at least one day." in words(frmAsk)
        frmAsk.objDraft.lstDays = ["Mon"]
        frmAsk.accept()
        return bool(frmAsk.result())

    answers.append(add)
    wgtEntries.btnAdd.click()
    assert [(objPlan.strDo, objPlan.strText, objPlan.lstDays) for objPlan in lstPlans] == [("say", "Good night", ["Mon"])]
    spin(lambda: "Send a message: Good night" in words(wgtEntries))
    spin(lambda: (wgtEntries.refresh(), "Next: " in words(wgtEntries))[1])

    def edit(strAnswer: str):
        """Opens the entry and leaves with this button."""

        def go(frmAsk) -> bool:
            """Presses it."""
            next(btnOne for btnOne in frmAsk.findChildren(QPushButton) if btnOne.text() == strAnswer).click()
            return bool(frmAsk.result())

        answers.append(go)
        next(btnOne for btnOne in wgtEntries.findChildren(QPushButton) if btnOne.text() == "Edit").click()

    edit("Cancel")
    assert len(lstPlans) == 1
    edit("Delete")
    assert not lstPlans
    spin(lambda: "Nothing is planned yet." in words(wgtEntries))
    # The rest of the app goes on without the entry. The engine looks at the timetable all the time.
    until(lambda: bench.objEngine.objSnapshot.tupPlans == ())


def test_the_dialog_changes_nothing_until_it_is_accepted(window):
    from xkpal.ui.timetable import PlanDialog

    objPlan = plan("restart", strWhen="once", strDate="2020-01-01")
    frmAsk = PlanDialog(window, objPlan, blnNew=False)
    frmAsk.objDraft.lstDays.clear()
    frmAsk.accept()
    assert "That moment is over. Choose a later one." in words(frmAsk)
    assert not frmAsk.result()
    assert objPlan.lstDays == list(WEEKDAYS)


@pytest.mark.parametrize("blnSteam", [True, False])
def test_a_check_before_the_start_never_stops_the_start(bench: Bench, monkeypatch: pytest.MonkeyPatch, blnSteam):
    objEngine, lstBuilds = bench.objEngine, ["100"]

    def newest(_objSteam, _objTask) -> str:
        """The newest version, unless Steam is away."""
        if not blnSteam:
            raise SteamError("Steam did not answer.")
        return "101"

    monkeypatch.setattr(type(objEngine.steamcmd), "latest_build", newest)
    monkeypatch.setattr(type(objEngine.objLayout), "installed_build", lambda _objLayout: lstBuilds[-1])
    monkeypatch.setattr(objEngine.objProcess, "install", lambda *_varAll, **_dicMore: lstBuilds.append("101"))
    objEngine.settings.objServerUpdate.blnAtStart = True
    objEngine.settings.objServerUpdate.blnTryFirst = False
    bench.enable("server_updates")
    bench.up()
    assert lstBuilds == (["100", "101"] if blnSteam else ["100"])
    assert ("Server updated" if blnSteam else "The server starts without its update") in bench.titles()


# A program of the user


@pytest.mark.skipif(WINDOWS, reason="the stand-in is a shell script")
def test_a_program_of_the_user_runs_in_its_own_folder(bench: Bench):
    """Also while the server is off. One that fails says so, and the same one never runs twice at once."""
    pthFile = bench.pthRoot / "my  scripts (1)" / "night.sh"
    pthFile.parent.mkdir()
    pthFile.write_text("pwd > here.txt\nsleep 0.5\necho no room\nexit 3\n")
    objPlan = plan("program", strText=str(pthFile))
    schedule.tidy(objPlan)
    assert objPlan.strText == str(pthFile) and schedule.title_of(objPlan) == "Run a program: night.sh"
    objPart = put(bench, objPlan)
    due(objPart)
    until(lambda: (pthFile.parent / "here.txt").exists())
    assert objPart._do(objPlan, 0, time.time()) == "The last one is still running."
    until(lambda: not objPart._setBusy)
    assert (pthFile.parent / "here.txt").read_text().strip() == str(pthFile.parent)
    until(
        lambda: any(
            "night.sh ended with code 3" in objOne.strTitle and objOne.strDetail == "no room" for objOne in bench.lstEvents
        )
    )
    pthFile.unlink()
    due(objPart)
    until(lambda: any(objOne.strDetail == "That file is not there any more." for objOne in bench.lstEvents))
    assert schedule.problem_in(plan("program"), time.time()) == "Choose a program first."
