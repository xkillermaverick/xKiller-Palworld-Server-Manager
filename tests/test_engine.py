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
from xkpal.core.rcon import RconError
from xkpal.core.rest import Player
from xkpal.core.settings import WEEKDAYS, SettingsStore

SAVED = "0123456789ABCDEF0123456789ABCDEF"


def said(bench: Bench) -> str:
    file = bench.root / "said.txt"
    return file.read_text() if file.exists() else ""


def idle(bench: Bench, task) -> None:
    assert task.finished.wait(60)
    assert not task.problem


def test_whole_day(bench: Bench) -> None:
    engine = bench.engine
    bench.enable("player_log", "messages", "crash_restart", "guests", "save_watch", "memory_guard")
    engine.settings.guests.allowed = {"steam_1": "Maverick"}
    bench.up()
    until(lambda: engine.snapshot.players)
    assert engine.snapshot.players[0].name == "Maverick"

    # A change while running waits for the restart instead of being lost.
    assert engine.change_world_settings({"ServerName": '"xKiller"'}) is False
    assert engine.world.waiting == {"ServerName": '"xKiller"'}
    idle(bench, engine.back_up())
    idle(bench, engine.restart_server(3, reason="Testing"))
    bench.ready()
    assert engine.snapshot.info.name == "xKiller"
    assert not engine.world.waiting
    assert "Server restarting in 3 seconds" in said(bench)

    (made,) = backup.list_backups(engine.backup_folder)
    idle(bench, engine.restore(made))
    bench.ready()

    os.kill(engine.process.find().pid, signal.SIGKILL)
    until(lambda: not engine.snapshot.running)
    until(lambda: engine.snapshot.running, 40)
    bench.ready()

    idle(bench, engine.stop_server())
    until(lambda: engine.snapshot.state == "stopped")
    engine.close()
    time.sleep(0.3)
    assert [thread.name for thread in threading.enumerate() if thread.name in ("engine", "remote", "commands")] == []


def test_frozen_server_is_restarted(bench: Bench) -> None:
    bench.enable("crash_restart")
    bench.engine.settings.crash.frozen_minutes = 1
    bench.up()
    until(lambda: getattr(bench.engine.features.get("crash_restart"), "_answered", None))
    runtime = bench.engine.features.get("crash_restart")
    pid = bench.engine.process.find().pid
    bench.engine._poll = 0.2
    (bench.root / "frozen").touch()
    until(lambda: bench.engine.snapshot.link == "waiting", 40)
    runtime._answered -= 61
    until(lambda: "Server stopped answering" in bench.titles(), 30)
    (bench.root / "frozen").unlink()
    until(lambda: (found := bench.engine.process.find()) and found.pid != pid, 90)
    bench.ready()


def test_typed_commands(bench: Bench) -> None:
    engine = bench.engine
    with pytest.raises(RconError, match="Turn it on"):
        engine.run_command("Info")
    assert engine.change_world_settings({"RCONEnabled": "True", "RCONPort": str(free_port())})
    bench.up()
    until(lambda: _answers(engine))
    assert engine.run_command("Broadcast  hello") == "Did Broadcast hello"
    assert "rcon Broadcast hello" in said(bench)


def _answers(engine) -> bool:
    try:
        return bool(engine.run_command("Info"))
    except RconError:
        return False


def test_timed_ban_ends_by_itself(bench: Bench) -> None:
    bench.up()
    bench.engine.ban_id("steam_9", "Griefing", hours=2)
    assert "ban steam_9" in said(bench)
    assert "steam_9" in SettingsStore(bench.engine.paths.settings).value.timed_bans
    bench.engine.settings.timed_bans["steam_9"] = time.time() - 1
    until(lambda: "unban steam_9" in said(bench))
    assert not bench.engine.settings.timed_bans
    bench.engine.ban(Player("A", "steam_8", "", "", "", 0, 0, 0, 0, 0))
    assert "steam_8" not in bench.engine.settings.timed_bans


def test_theme_day_and_back(bench: Bench) -> None:
    engine = bench.engine
    from xkpal.core import presets

    preset = presets.BUILT_IN[1]
    before = engine.world.raw()
    engine.settings.themes = {WEEKDAYS[datetime.now().weekday()]: preset.name}
    bench.enable("theme_days")
    until(lambda: any(title.startswith("Theme day: ") for title in bench.titles()))
    changed = {key for key, value in engine.world.raw().items() if before.get(key) != value}
    assert changed
    assert changed <= set(preset.values)
    engine.settings.features["theme_days"] = False
    engine.save_settings()
    until(lambda: "Theme day over" in bench.titles())
    from xkpal.core import catalog

    after = engine.world.raw()
    assert all(catalog.same(catalog.BY_KEY[key], after[key], before[key]) for key in changed)


def test_adding_a_world(bench: Bench, tmp_path: Path) -> None:
    bench.up()
    idle(bench, bench.engine.stop_server())
    source = tmp_path / "Coop"
    (source / "Players").mkdir(parents=True)
    (source / "backup").mkdir()
    (source / "Level.sav").write_bytes(b"PlM1" + b"w" * 100)
    (source / "WorldOption.sav").write_bytes(b"PlM1options")
    idle(bench, bench.engine.import_world(source))
    layout = bench.engine.layout
    active = saves.active_world(layout)
    assert active != SAVED
    world = layout.worlds / active
    assert (world / "Level.sav").read_bytes() == (source / "Level.sav").read_bytes()
    assert not (world / "backup").exists()
    assert (layout.worlds / SAVED / "Level.sav").exists()
    assert backup.list_backups(bench.engine.backup_folder)[0].reason == "import"
    idle(bench, bench.engine.set_options_aside(world))
    assert (world / "WorldOption.sav.aside").is_file()
    assert (source / "WorldOption.sav").is_file()


def test_editing_a_world_keeps_the_server_off(bench: Bench) -> None:
    from xkpal.core.addons import SAVE_TOOLS
    from xkpal.core.engine import Busy

    bench.up()
    engine = bench.engine
    program = engine.addons.target(SAVE_TOOLS, None) / "PalworldSaveTools.exe"
    program.parent.mkdir(parents=True)
    level = engine.layout.worlds / SAVED / "Level.sav"
    program.write_text(f"#!/bin/sh\nsleep 1\nprintf changed >> '{level}'\n")
    program.chmod(0o755)
    task = engine.edit_world()
    until(lambda: "PalworldSaveTools is open" in task.detail)
    with pytest.raises(Busy):
        engine.start_server()
    idle(bench, task)
    assert engine.process.find() is None
    (made,) = backup.list_backups(engine.backup_folder)
    assert made.reason == "edit"
    assert level.read_bytes().endswith(b"changed")
    idle(bench, engine.restore(made))
    assert not level.read_bytes().endswith(b"changed")


def test_second_backup_copy(bench: Bench, tmp_path: Path) -> None:
    bench.up()
    bench.engine.settings.backup.copy_to = str(tmp_path / "second")
    idle(bench, bench.engine.back_up())
    (first,), (second,) = backup.list_backups(bench.engine.backup_folder), backup.list_backups(tmp_path / "second")
    assert first.path.read_bytes() == second.path.read_bytes()


def test_problem_report_hides_private_things(bench: Bench, tmp_path: Path) -> None:
    import zipfile

    from xkpal.core import report

    bench.up()
    engine = bench.engine
    password = engine.world.connection().password
    (engine.paths.logs / "app.log").write_text(
        f"203.0.113.9 joined steam_76561190000000001 {password} C:\\Users\\Someone\\x"
    )
    with zipfile.ZipFile(report.save(engine, tmp_path / "report.zip")) as made:
        text = "\n".join(made.read(name).decode() for name in made.namelist())
    for secret in (password, "203.0.113.9", "76561190000000001", "Someone"):
        assert secret not in text


def test_limits_are_reapplied(bench: Bench) -> None:
    import psutil

    if (psutil.cpu_count() or 1) < 2:
        pytest.skip("Needs two cores")
    bench.up()
    bench.engine.settings.server.launch.cores = 1
    process = bench.engine.process.find()
    until(lambda: len(process.cpu_affinity()) == 1, 40)
    bench.engine.settings.server.launch.cores = 0
    bench.engine._limits_at = 0
    until(lambda: len(process.cpu_affinity()) == psutil.cpu_count(), 40)


def test_a_damaged_file_is_repaired_before_the_server_reads_it(bench: Bench) -> None:
    engine = bench.engine
    engine.change_world_settings({"ServerName": '"Still here"'})
    file = engine.layout.world_settings
    broken = file.read_text(encoding="utf-8").replace(",ServerName", ",\nServerName").rstrip().rstrip(")")
    file.write_text(broken, encoding="utf-8")
    assert "damage" in [item.id for item in engine.check_settings()]
    bench.up()
    assert engine.snapshot.info.name == "Still here"
    assert "The world settings file was repaired" in bench.titles()
    assert file.with_name(file.name + ".before-repair").read_text(encoding="utf-8") == broken
    assert "damage" not in [item.id for item in engine.check_settings()]


def test_speed_waits_for_the_restart(bench: Bench) -> None:
    engine = bench.engine
    bench.up()
    assert engine.change_tuning({"tick_rate": 120}) is False
    assert engine.tuning.now().tick_rate == 0
    until(lambda: engine.snapshot.settings_waiting == 1)
    idle(bench, engine.restart_server(0))
    bench.ready()
    assert engine.tuning.now().tick_rate == 120
    until(lambda: engine.snapshot.settings_waiting == 0)

    # Readings count towards the speed the server started with, not one that was chosen since.
    engine.speeds.SETTLE, engine.speeds.STEP = 0.0, 0.0
    engine.change_tuning({"tick_rate": 30})
    until(engine.speeds.rows)
    assert [row.tick_rate for row in engine.speeds.rows()] == [120]
    idle(bench, engine.stop_server())
    assert engine.tuning.now().tick_rate == 30


def test_fixes_wait_while_the_server_runs(bench: Bench) -> None:
    engine = bench.engine
    engine.change_world_settings({"BaseCampWorkerMaxNum": "80"})
    bench.up()
    wrong = [item for item in engine.check_settings() if not item.advice]
    assert wrong
    assert engine.fix_settings(wrong) is False
    assert not [item for item in engine.check_settings() if not item.advice]
    assert ini.load(engine.layout.world_settings)["BaseCampWorkerMaxNum"] == "80"
    idle(bench, engine.stop_server())
    assert ini.load(engine.layout.world_settings)["BaseCampWorkerMaxNum"] == "50"
