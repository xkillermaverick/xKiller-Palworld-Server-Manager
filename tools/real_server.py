"""Takes a real Palworld server through a whole day: install, start, save, back up, restart and stop.

It also breaks the settings file to see it repaired, and measures the server at three speeds.
"""

import sys
import time
from pathlib import Path

from xkpal.core import ini
from xkpal.core.engine import Engine, Link, State
from xkpal.core.events import Event, Level
from xkpal.core.paths import AppPaths

folder = Path(sys.argv[1]).resolve()
engine = Engine(AppPaths(folder / "data"), poll=1)
problems: list[str] = []


def hear(message: object) -> None:
    if isinstance(message, Event):
        print(f"  {message.level}: {message.title}. {message.detail}", flush=True)
        if message.level is Level.ERROR:
            problems.append(message.title)


def until(what: str, check, minutes: float) -> None:
    print(f"Waiting for: {what}", flush=True)
    end = time.monotonic() + minutes * 60
    shown = ""
    while not check():
        task = engine.snapshot.task
        words = f"{task.name}: {task.detail}" if task else ""
        if words != shown:
            print(f"  {words}", flush=True)
            shown = words
        if time.monotonic() > end or problems:
            show_log()
            sys.exit(f"Failed while waiting for: {what}. {problems}")
        time.sleep(0.5)


def show_log() -> None:
    for file in (folder / "data").rglob("*.log"):
        print(f"--- {file}")
        print(file.read_text(encoding="utf-8", errors="replace")[-6000:], flush=True)


def stop() -> None:
    engine.stop_server()
    until("the server to close", lambda: not engine.busy and engine.snapshot.state is State.STOPPED, 5)


def ready() -> bool:
    return engine.snapshot.link is Link.READY and not engine.busy


engine.bus.subscribe(hear)
engine.settings.features = dict.fromkeys(engine.settings.features, False)
engine.start()
try:
    engine.install_server(folder / "server")
    until("the download from Steam", lambda: engine.layout and engine.layout.installed and not engine.busy, 40)
    print("Build", engine.layout.installed_build())
    engine.start_server()
    until("the server to answer", ready, 10)
    now = engine.snapshot
    print("Answering:", now.info, now.metrics, f"{now.memory / 1024**2:.0f} MB")
    client = engine.client()
    client.announce("Testing")
    client.save()
    print("Players:", client.players())
    engine.back_up()
    until("the backup", lambda: not engine.busy, 5)
    first = engine.process.find().pid
    engine.restart_server()
    until("the restart", lambda: ready() and engine.process.find().pid != first, 10)
    stop()

    # A line split in two and a wrong name are what people run into most. The server must end up using the values.
    values = engine.world.raw() | {"ServerName": '"Repaired by the app"', "ServerPlayerMaxNum": "7"}
    broken = ini.render(values).replace(",ServerPlayerMaxNum", ",\nServerPlayerMaxNum")
    engine.layout.world_settings.write_text(broken, encoding="utf-8")
    print("Findings:", [item.id for item in engine.check_settings()])
    speeds = {}
    for rate in (0, 30, 120):
        engine.change_tuning({"tick_rate": rate})
        engine.start_server()
        until(f"the server at {rate or 60} ticks", ready, 10)
        assert engine.snapshot.info.name == "Repaired by the app", engine.snapshot.info
        assert engine.snapshot.metrics.max_players == 7, engine.snapshot.metrics
        time.sleep(90)
        readings = []
        for _ in range(30):
            time.sleep(2)
            readings.append((engine.snapshot.metrics.fps, engine.snapshot.cpu))
        speeds[rate or 60] = [round(sum(column) / len(readings), 1) for column in zip(*readings, strict=True)]
        print(f"MEASURED {rate or 60} ticks: server FPS {speeds[rate or 60][0]}, processor {speeds[rate or 60][1]}%")
        stop()
        assert engine.tuning.now().tick_rate == rate, "The server changed Engine.ini as it closed"
    print("Engine.ini afterwards:", engine.tuning.text()[-400:])
    left = [item.id for item in engine.check_settings()]
    print("Findings afterwards:", left)
    assert not any(not item.advice for item in engine.check_settings())
    assert speeds[30][0] < 35 < 50 < speeds[60][0], speeds
    print("Everything worked.")
finally:
    found = engine.process.find() if engine.process else None
    if found:
        found.kill()
    engine.close()
