"""Takes a real Palworld server through a whole day: install, start, save, back up, restart and stop."""

import sys
import time
from pathlib import Path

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
    engine.stop_server()
    until("the server to close", lambda: not engine.busy and engine.snapshot.state is State.STOPPED, 5)
    print("Everything worked.")
finally:
    found = engine.process.find() if engine.process else None
    if found:
        found.kill()
    engine.close()
