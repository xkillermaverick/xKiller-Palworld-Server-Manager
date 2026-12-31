"""Runs the engine against the stand-in server."""

from __future__ import annotations

import os
import signal
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from conftest import Bench, free_port, until
from xkpal.core import backup, ini, saves
from xkpal.core.layout import SERVER_APP
from xkpal.core.rcon import RconError
from xkpal.core.rest import Player
from xkpal.core.settings import WEEKDAYS, SettingsStore

SAVED = "0123456789ABCDEF0123456789ABCDEF"


def said(bench: Bench) -> str:
    """Everything the server was told to do."""
    pthFile = bench.pthRoot / "said.txt"
    return pthFile.read_text() if pthFile.exists() else ""


def idle(bench: Bench, objTask) -> None:
    """Waits until a task is done and checks that it went well."""
    assert objTask.objFinished.wait(60)
    assert not objTask.strProblem


def test_whole_day(bench: Bench) -> None:
    objEngine = bench.objEngine
    bench.enable("player_log", "messages", "crash_restart", "guests", "save_watch", "memory_guard")
    objEngine.settings.objGuests.dicAllowed = {"steam_1": "Maverick"}
    bench.up()
    until(lambda: objEngine.objSnapshot.tupPlayers)
    assert objEngine.objSnapshot.tupPlayers[0].strName == "Maverick"

    # A change while running waits for the restart instead of being lost.
    assert objEngine.change_world_settings({"ServerName": '"xKiller"'}) is False
    assert objEngine.objWorld.dicWaiting == {"ServerName": '"xKiller"'}
    idle(bench, objEngine.back_up())
    idle(bench, objEngine.restart_server(3, strReason="Testing"))
    bench.ready()
    assert objEngine.objSnapshot.objInfo.strName == "xKiller"
    assert not objEngine.objWorld.dicWaiting
    assert "Server restarting in 3 seconds" in said(bench)

    (objMade,) = backup.list_backups(objEngine.backup_folder)
    idle(bench, objEngine.restore(objMade))
    bench.ready()

    os.kill(objEngine.objProcess.find().pid, signal.SIGKILL)
    until(lambda: not objEngine.objSnapshot.running)
    until(lambda: objEngine.objSnapshot.running, 40)
    bench.ready()

    idle(bench, objEngine.stop_server())
    until(lambda: objEngine.objSnapshot.enmState == "stopped")
    objEngine.close()
    time.sleep(0.3)
    assert [
        thrWorker.name for thrWorker in threading.enumerate() if thrWorker.name in ("engine", "remote", "commands")
    ] == []


def test_frozen_server_is_restarted(bench: Bench) -> None:
    bench.enable("crash_restart")
    bench.objEngine.settings.objCrash.intFrozenMinutes = 1
    bench.up()
    until(lambda: getattr(bench.objEngine.objFeatures.get("crash_restart"), "_dblAnswered", None))
    objRuntime = bench.objEngine.objFeatures.get("crash_restart")
    intPid = bench.objEngine.objProcess.find().pid
    bench.objEngine._dblPoll = 0.2
    (bench.pthRoot / "frozen").touch()
    until(lambda: bench.objEngine.objSnapshot.enmLink == "waiting", 40)
    objRuntime._dblAnswered -= 61
    until(lambda: "Server stopped answering" in bench.titles(), 30)
    (bench.pthRoot / "frozen").unlink()
    until(lambda: (prcFound := bench.objEngine.objProcess.find()) and prcFound.pid != intPid, 90)
    bench.ready()


def test_typed_commands(bench: Bench) -> None:
    objEngine = bench.objEngine
    with pytest.raises(RconError, match="Turn it on"):
        objEngine.run_command("Info")
    assert objEngine.change_world_settings({"RCONEnabled": "True", "RCONPort": str(free_port())})
    bench.up()
    until(lambda: _answers(objEngine))
    assert objEngine.run_command("Broadcast  hello") == "Did Broadcast hello"
    assert "rcon Broadcast hello" in said(bench)


def _answers(objEngine) -> bool:
    """Says if the server takes commands yet."""
    try:
        return bool(objEngine.run_command("Info"))
    except RconError:
        return False


def test_timed_ban_ends_by_itself(bench: Bench) -> None:
    bench.up()
    bench.objEngine.ban_id("steam_9", "Griefing", dblHours=2)
    assert "ban steam_9" in said(bench)
    assert "steam_9" in SettingsStore(bench.objEngine.objPaths.settings).objValue.dicTimedBans
    bench.objEngine.settings.dicTimedBans["steam_9"] = time.time() - 1
    until(lambda: "unban steam_9" in said(bench))
    until(lambda: not bench.objEngine.settings.dicTimedBans)
    bench.objEngine.ban(Player("A", "steam_8", "", "", "", 0, 0, 0, 0, 0))
    assert "steam_8" not in bench.objEngine.settings.dicTimedBans


def test_theme_day_and_back(bench: Bench) -> None:
    objEngine = bench.objEngine
    from xkpal.core import presets

    objPreset = presets.BUILT_IN[1]
    dicBefore = objEngine.objWorld.raw()
    objEngine.settings.dicThemes = {WEEKDAYS[datetime.now().weekday()]: objPreset.strName}
    bench.enable("theme_days")
    until(lambda: any(strTitle.startswith("Theme day: ") for strTitle in bench.titles()))
    setChanged = {strKey for strKey, strValue in objEngine.objWorld.raw().items() if dicBefore.get(strKey) != strValue}
    assert setChanged
    assert setChanged <= set(objPreset.dicValues)
    objEngine.settings.dicFeatures["theme_days"] = False
    objEngine.save_settings()
    until(lambda: "Theme day over" in bench.titles())
    from xkpal.core import catalog

    dicAfter = objEngine.objWorld.raw()
    assert all(catalog.same(catalog.BY_KEY[strKey], dicAfter[strKey], dicBefore[strKey]) for strKey in setChanged)


def test_adding_a_world(bench: Bench, tmp_path: Path) -> None:
    bench.up()
    idle(bench, bench.objEngine.stop_server())
    pthSource = tmp_path / "Coop"
    (pthSource / "Players").mkdir(parents=True)
    (pthSource / "backup").mkdir()
    (pthSource / "Level.sav").write_bytes(b"PlM1" + b"w" * 100)
    (pthSource / "WorldOption.sav").write_bytes(b"PlM1options")
    idle(bench, bench.objEngine.import_world(pthSource))
    objLayout = bench.objEngine.objLayout
    strActive = saves.active_world(objLayout)
    assert strActive != SAVED
    pthWorld = objLayout.worlds / strActive
    assert (pthWorld / "Level.sav").read_bytes() == (pthSource / "Level.sav").read_bytes()
    assert not (pthWorld / "backup").exists()
    assert (objLayout.worlds / SAVED / "Level.sav").exists()
    assert backup.list_backups(bench.objEngine.backup_folder)[0].strReason == "import"
    idle(bench, bench.objEngine.set_options_aside(pthWorld))
    assert (pthWorld / "WorldOption.sav.aside").is_file()
    assert (pthSource / "WorldOption.sav").is_file()


def test_editing_a_world_keeps_the_server_off(bench: Bench) -> None:
    from xkpal.core.addons import SAVE_TOOLS
    from xkpal.core.engine import Busy

    bench.up()
    objEngine = bench.objEngine
    pthProgram = objEngine.objAddons.target(SAVE_TOOLS, None) / "PalworldSaveTools.exe"
    pthProgram.parent.mkdir(parents=True)
    pthLevel = objEngine.objLayout.worlds / SAVED / "Level.sav"
    pthProgram.write_text(f"#!/bin/sh\nsleep 1\nprintf changed >> '{pthLevel}'\n")
    pthProgram.chmod(0o755)
    objTask = objEngine.edit_world()
    until(lambda: "PalworldSaveTools is open" in objTask.strDetail)
    with pytest.raises(Busy):
        objEngine.start_server()
    idle(bench, objTask)
    assert objEngine.objProcess.find() is None
    (objMade,) = backup.list_backups(objEngine.backup_folder)
    assert objMade.strReason == "edit"
    assert pthLevel.read_bytes().endswith(b"changed")
    idle(bench, objEngine.restore(objMade))
    assert not pthLevel.read_bytes().endswith(b"changed")


def test_second_backup_copy(bench: Bench, tmp_path: Path) -> None:
    bench.up()
    bench.objEngine.settings.objBackup.strCopyTo = str(tmp_path / "second")
    idle(bench, bench.objEngine.back_up())
    (objFirst,), (objSecond,) = backup.list_backups(bench.objEngine.backup_folder), backup.list_backups(tmp_path / "second")
    assert objFirst.pthLocation.read_bytes() == objSecond.pthLocation.read_bytes()


def test_problem_report_hides_private_things(bench: Bench, tmp_path: Path) -> None:
    import zipfile

    from xkpal.core import report

    bench.up()
    objEngine = bench.objEngine
    strPassword = objEngine.objWorld.connection().strPassword
    (objEngine.objPaths.logs / "app.log").write_text(
        f"203.0.113.9 joined steam_76561190000000001 {strPassword} C:\\Users\\Someone\\x"
    )
    with zipfile.ZipFile(report.save(objEngine, tmp_path / "report.zip")) as filMade:
        strText = "\n".join(filMade.read(strName).decode() for strName in filMade.namelist())
    for strSecret in (strPassword, "203.0.113.9", "76561190000000001", "Someone"):
        assert strSecret not in strText


def test_limits_are_reapplied(bench: Bench) -> None:
    import psutil

    if (psutil.cpu_count() or 1) < 2:
        pytest.skip("Needs two cores")
    bench.up()
    bench.objEngine.settings.objServer.objLaunch.intCores = 1
    prcServer = bench.objEngine.objProcess.find()
    until(lambda: len(prcServer.cpu_affinity()) == 1, 40)
    bench.objEngine.settings.objServer.objLaunch.intCores = 0
    bench.objEngine._dblLimitsAt = 0
    until(lambda: len(prcServer.cpu_affinity()) == psutil.cpu_count(), 40)


def test_a_damaged_file_is_repaired_before_the_server_reads_it(bench: Bench) -> None:
    objEngine = bench.objEngine
    objEngine.change_world_settings({"ServerName": '"Still here"'})
    pthFile = objEngine.objLayout.world_settings
    strBroken = pthFile.read_text(encoding="utf-8").replace(",ServerName", ",\nServerName").rstrip().rstrip(")")
    pthFile.write_text(strBroken, encoding="utf-8")
    assert "damage" in [objItem.strId for objItem in objEngine.check_settings()]
    bench.up()
    assert objEngine.objSnapshot.objInfo.strName == "Still here"
    assert "The world settings file was repaired" in bench.titles()
    assert pthFile.with_name(pthFile.name + ".before-repair").read_text(encoding="utf-8") == strBroken
    assert "damage" not in [objItem.strId for objItem in objEngine.check_settings()]


def test_speed_waits_for_the_restart(bench: Bench) -> None:
    objEngine = bench.objEngine
    bench.up()
    assert objEngine.change_tuning({"intTickRate": 120}) is False
    assert objEngine.objTuning.now().intTickRate == 0
    until(lambda: objEngine.objSnapshot.intSettingsWaiting == 1)
    idle(bench, objEngine.restart_server(0))
    bench.ready()
    assert objEngine.objTuning.now().intTickRate == 120
    until(lambda: objEngine.objSnapshot.intSettingsWaiting == 0)

    # Readings count towards the speed the server started with, not one that was chosen since.
    objEngine.objSpeeds.SETTLE, objEngine.objSpeeds.STEP = 0.0, 0.0
    objEngine.change_tuning({"intTickRate": 30})
    until(objEngine.objSpeeds.rows)
    assert [objRow.intTickRate for objRow in objEngine.objSpeeds.rows()] == [120]
    idle(bench, objEngine.stop_server())
    assert objEngine.objTuning.now().intTickRate == 30


def test_fixes_wait_while_the_server_runs(bench: Bench) -> None:
    objEngine = bench.objEngine
    objEngine.change_world_settings({"BaseCampWorkerMaxNum": "80"})
    bench.up()
    lstWrong = [objItem for objItem in objEngine.check_settings() if not objItem.blnAdvice]
    assert lstWrong
    assert objEngine.fix_settings(lstWrong) is False
    assert not [objItem for objItem in objEngine.check_settings() if not objItem.blnAdvice]
    assert ini.load(objEngine.objLayout.world_settings)["BaseCampWorkerMaxNum"] == "80"
    idle(bench, objEngine.stop_server())
    assert ini.load(objEngine.objLayout.world_settings)["BaseCampWorkerMaxNum"] == "50"


def test_the_news_of_an_update_ends_with_the_update(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """A newer version is only named while it is not installed yet, whoever installs it."""
    objEngine = bench.objEngine
    pthRecord = objEngine.objLayout.pthRoot / "steamapps" / f"appmanifest_{SERVER_APP}.acf"
    pthRecord.parent.mkdir(exist_ok=True)
    pthRecord.write_text('"buildid" "100"', encoding="utf-8")
    monkeypatch.setattr(type(objEngine.steamcmd), "latest_build", lambda _objSteam, _objTask: "101")
    objEngine.settings.objServerUpdate.blnInstall = False
    bench.enable("server_updates")
    until(lambda: objEngine.objFeatures.get("server_updates"))
    objNews = objEngine.objFeatures.get("server_updates")
    objNews.check_now()
    until(lambda: objNews.available == "101")
    assert "Palworld update available" in bench.titles()
    pthRecord.write_text('"buildid" "101"', encoding="utf-8")
    assert not objNews.available


def test_two_look_for_the_server_at_once(bench: Bench) -> None:
    """One part of the app finds out that the server has ended while another one asks if it runs."""
    bench.up()
    objProcess = bench.objEngine.objProcess
    prcReal = objProcess.find()

    class Ending:
        """A server that somebody else takes off the list right now."""

        def is_running(self) -> bool:
            """Says yes, but the other part was faster."""
            objProcess._prcServer = None
            return True

        def status(self) -> str:
            """It still runs."""
            return "running"

    objProcess._prcServer = Ending()
    assert objProcess.running()
    assert objProcess.find() == prcReal
