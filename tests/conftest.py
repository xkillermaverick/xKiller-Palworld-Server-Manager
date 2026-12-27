from __future__ import annotations

import json
import socket
import sys
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from xkpal import services
from xkpal.core import remote, vault
from xkpal.core.engine import Engine
from xkpal.core.events import Event
from xkpal.core.paths import AppPaths

MAVERICK = {"name": "Maverick", "userId": "steam_1", "level": 22, "ping": 31.0, "ip": "203.0.113.9"} | {
    "location_x": -300000.0,
    "location_y": 200000.0,
}


def until(check: Callable[[], object], seconds: float = 25) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "This took too long"
        time.sleep(0.05)


def free_port() -> int:
    with socket.socket() as opened:
        opened.bind(("127.0.0.1", 0))
        return opened.getsockname()[1]


class MemoryStore:
    """Stands in for the system's password store."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.values.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.values[service, name] = value

    def delete_password(self, service: str, name: str) -> None:
        del self.values[service, name]


class Bench:
    """An engine with the stand-in server and helpers for tests."""

    def __init__(self, folder: Path) -> None:
        import standin

        self.root = standin.build(folder / "server")
        (self.root / "players.json").write_text(json.dumps([MAVERICK]))
        self.engine = Engine(AppPaths(folder / "data"), poll=0.2)
        self.engine.settings.features = dict.fromkeys(self.engine.settings.features, False)
        self.events: list[Event] = []
        self.engine.bus.subscribe(lambda message: self.events.append(message) if isinstance(message, Event) else None)
        self.engine.start()
        self.engine.use_server(self.root)
        assert self.engine.world
        changes = self.engine.world.connection_changes() | {"RESTAPIPort": str(free_port())}
        assert self.engine.change_world_settings(changes)

    def enable(self, *names: str) -> None:
        self.engine.settings.features.update(dict.fromkeys(names, True))
        self.engine.save_settings()

    def up(self) -> None:
        self.engine.start_server()
        self.ready()

    def ready(self) -> None:
        until(lambda: self.engine.snapshot.link == "ready" and not self.engine.busy)

    def titles(self) -> list[str]:
        return [event.title for event in self.events]

    def close(self) -> None:
        if self.engine.process and (found := self.engine.process.find()):
            found.kill()
        self.engine.close()


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    if not sys.platform.startswith("linux"):
        pytest.skip("The stand-in server needs Linux")
    made = Bench(tmp_path)
    yield made
    made.close()


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator:
    from site_standin import Site

    made = Site(tmp_path)
    for name in ("activate", "report", "leave"):
        monkeypatch.setattr(services, name.upper(), f"{made.base}/{name}")
    monkeypatch.setattr(remote, "_opener", urllib.request.build_opener(remote._NoRedirects, made.trust))
    monkeypatch.setattr(vault, "_store", MemoryStore())
    yield made
    made.close()
