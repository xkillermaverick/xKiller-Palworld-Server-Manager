"""Reports to the website and carries out the seven things it may ask for."""

from __future__ import annotations

import logging
import platform
import re
import threading
import time
import uuid
from collections import deque
from typing import Any

from .. import ini, remote, vault
from ..engine import PROBLEMS, Busy, Engine, State
from ..events import Kind, Level
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..layout import SYSTEM
from ..remote import Activation, Order, RemoteError
from ..tasks import Task

log = logging.getLogger(__name__)

STATES = {
    State.RUNNING: "up",
    State.STOPPED: "down",
    State.STARTING: "starting",
    State.STOPPING: "stopping",
    State.INSTALLING: "updating",
}
DONE = {
    "start": "Started",
    "stop": "Stopped",
    "restart": "Restarted",
    "save": "Saved",
    "backup": "Backed up",
    "update": "Updated",
    "announce": "Shown to the players",
}
REMEMBERED = 500
_ADDRESS = re.compile(r"\d{1,3}(\.\d{1,3}){3}")
_FOLDER = re.compile(r"[A-Za-z]:[\\/]|\\\\|(^|\s)/\w")


def machine(engine: Engine) -> str:
    """A random name for this computer, made once."""
    options = engine.settings.remote
    if not options.machine:
        options.machine = str(uuid.uuid4())
        engine.store.save()
    return options.machine


def activate(engine: Engine, key: str) -> Activation:
    """Swap a key for a token. Nothing is kept or reported until ``allow`` is called."""
    return remote.activate(key, machine(engine), (platform.node() or f"{SYSTEM} PC")[:60])


def allow(engine: Engine, made: Activation) -> None:
    """The person at this computer said yes."""
    vault.put(machine(engine), made.token)
    # Order numbers belong to one key, so an earlier key's numbers no longer mean anything.
    _memory(engine).unlink(missing_ok=True)
    engine.settings.remote.account = made.account
    engine.settings.remote.ended = ""
    engine.settings.features["remote"] = True
    engine.save_settings()


def refuse(made: Activation) -> None:
    """The person said no, so the key is given back."""
    try:
        remote.leave(made.token)
    except RemoteError:
        log.info("The website could not be told that the key was refused")


def disconnect(engine: Engine) -> bool:
    """Take the key off this computer. False when the website could not be told."""
    token = vault.get(machine(engine))
    forget(engine)
    try:
        if token:
            remote.leave(token)
    except RemoteError as error:
        return error.status == 401
    return True


def forget(engine: Engine) -> None:
    vault.forget(machine(engine))
    engine.settings.remote.account = ""
    engine.settings.features["remote"] = False
    engine.save_settings()


def _memory(engine: Engine):
    return engine.paths.root / "remote-orders.json"


class Remote(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.connected = False
        self.problem = ""
        self._halt = threading.Event()
        self._soon = threading.Event()
        self._thread: threading.Thread | None = None
        self._waiting: deque[Order] = deque()
        self._current: tuple[Order, Task] | None = None
        saved = read_json(_memory(engine))
        # Results by order number, kept so an order that arrives twice is done once.
        self._results: dict[str, dict[str, Any]] = saved if isinstance(saved, dict) else {}
        self._unsent: list[int] = [int(number) for number, item in self._results.items() if not item.get("sent")]

    def start(self) -> None:
        if not self.engine.settings.remote.account or not vault.get(machine(self.engine)):
            self.problem = "Enter a product key to connect."
            return
        self._thread = threading.Thread(target=self._run, name="remote", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._halt.set()
        self._soon.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)

    # Talking

    def _run(self) -> None:
        wait = 20.0
        while not self._halt.is_set():
            try:
                pause = self._report()
                self.connected, self.problem, wait = True, "", 20.0
            except RemoteError as error:
                self.connected, self.problem = False, str(error)
                if self._halt.is_set():
                    return
                if error.status == 401:
                    self._removed()
                    return
                pause, wait = wait, min(300.0, wait * 2)
            except Exception:
                log.exception("Remote control failed once and will continue")
                pause = 60.0
            self._pause(pause)

    def _pause(self, seconds: float) -> None:
        """Wait for the next report, doing the orders meanwhile. A finished order ends the wait."""
        until = time.monotonic() + seconds
        while not self._halt.is_set() and (left := until - time.monotonic()) > 0:
            before = len(self._unsent)
            self._work()
            if len(self._unsent) > before and self.connected and not self._waiting and self._current is None:
                return
            busy = self._current is not None or self._waiting
            self._soon.wait(min(left, 0.5) if busy else left)
            self._soon.clear()

    def _removed(self) -> None:
        self.problem = "The key was removed on the website, so remote control was turned off."
        self.engine.settings.remote.ended = self.problem
        forget(self.engine)
        self.engine.announce_event(Kind.NOTE, "Remote control ended", self.problem, Level.WARNING)

    def _report(self) -> float:
        sending = list(self._unsent)
        done = [
            {"id": number, "ok": bool(self._results[str(number)]["ok"]), "text": str(self._results[str(number)]["text"])}
            for number in sending
        ]
        every, orders = remote.report(vault.get(machine(self.engine)), self.servers(), done)
        self._unsent = [number for number in self._unsent if number not in sending]
        for number in sending:
            self._results[str(number)]["sent"] = True
        known = {order.id for order in self._waiting} | ({self._current[0].id} if self._current else set())
        for order in orders:
            if str(order.id) in self._results:
                if order.id not in sending and order.id not in self._unsent:
                    self._unsent.append(order.id)
            elif order.id not in known:
                self._waiting.append(order)
                known.add(order.id)
        if sending:
            self._keep()
        return every

    def servers(self) -> list[dict[str, Any]]:
        """Everything that is ever told about this server."""
        engine, now = self.engine, self.engine.snapshot
        if engine.layout is None or now.state is State.NO_SERVER:
            return []
        name = now.info.name if now.info else ""
        if not name and engine.world:
            name = ini.unquote(engine.world.raw().get("ServerName", ""))
        return [
            {
                "id": self.server_id,
                "name": name[:100] or "Palworld server",
                "state": STATES.get(now.state, "down"),
                "players": now.metrics.players if now.metrics else 0,
                "players_max": now.metrics.max_players if now.metrics else 0,
                "build": engine.layout.installed_build(),
            }
        ]

    @property
    def server_id(self) -> str:
        return self.engine.paths.profile or "main"

    # Doing

    def _work(self) -> None:
        if self._current is not None:
            order, task = self._current
            if not task.finished.is_set():
                return
            self._current = None
            self._finish(order, not task.problem, task.problem or DONE[order.do])
        if not self._waiting:
            return
        if self.engine.busy:
            return
        order = self._waiting.popleft()
        # Written down first, so closing the app part-way cannot make it happen twice.
        self._results[str(order.id)] = {"ok": False, "text": "The app was closed before this finished."}
        self._keep()
        log.info("The website asked for %r on %r", order.do, order.server)
        try:
            task = self._do(order)
        except (Busy, RemoteError, *PROBLEMS) as error:
            self._finish(order, False, str(error))
            return
        if task is None:
            self._finish(order, True, DONE[order.do])
        else:
            self._current = (order, task)

    def _do(self, order: Order) -> Task | None:
        engine = self.engine
        if order.do not in DONE:
            raise RemoteError("This app does not do that.")
        if order.server != self.server_id:
            raise RemoteError("There is no server with that name here.")
        online = engine.snapshot.metrics.players if engine.snapshot.metrics else 0
        warn = engine.settings.remote.warn_minutes * 60 if online else 0
        running = engine.snapshot.running
        match order.do:
            case "announce":
                message = " ".join(order.text.split())[:200]
                if not message:
                    raise RemoteError("There was no text to show.")
                engine.say(message)
            case "save":
                engine.save_world()
            case "backup":
                return engine.back_up()
            case "start":
                return None if running else engine.start_server()
            case "stop":
                return engine.stop_server(warn, reason="Asked for on the website") if running else None
            case "restart":
                reason = "Asked for on the website"
                return engine.restart_server(warn, reason=reason) if running else engine.start_server()
            case "update":
                return engine.install_server(seconds=warn)
        return None

    def _finish(self, order: Order, ok: bool, message: str) -> None:
        if ok:
            self.engine.announce_event(Kind.NOTE, f"Website: {message.lower()}")
        self._results[str(order.id)] = {"ok": ok, "text": self.clean(message)}
        self._unsent.append(order.id)
        while len(self._results) > REMEMBERED:
            oldest = next(iter(self._results))
            if int(oldest) in self._unsent:
                break
            self._results.pop(oldest)
        self._keep()

    def _keep(self) -> None:
        write_json(_memory(self.engine), self._results)

    def clean(self, message: str) -> str:
        """Never let a folder, a network address or the admin password leave this computer."""
        password = self.engine.world.connection().password if self.engine.world else ""
        if _ADDRESS.search(message) or _FOLDER.search(message) or (password and password in message):
            return "It did not work. The app on the server PC shows why."
        return message[:200]


def create(engine: Engine) -> Remote:
    return Remote(engine)
