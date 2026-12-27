"""Runs the server and everything around it. Knows nothing about the window."""

from __future__ import annotations

import contextlib
import logging
import re
import socket
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from . import backup, doctor, rcon, saves, text
from .addons import SAVE_TOOLS, Addon, Addons
from .backup import Backup, BackupError
from .download import DownloadError
from .events import Event, EventBus, History, Kind, Level
from .features import FeatureHost
from .ini import IniError
from .layout import CAN_HOST, WINDOWS, ServerLayout
from .metrics import MetricHistory
from .paths import AppPaths
from .process import LaunchError, ServerProcess
from .rcon import RconError
from .rest import Metrics, Player, RestClient, RestError, ServerInfo, WrongPassword
from .schedule import warning_marks
from .secrets import SecretStore
from .settings import SettingsStore
from .signals import ask_to_close
from .steamcmd import SteamCmd, SteamError
from .tasks import Cancelled, Task
from .tuning import NORMAL, EngineConfig, SpeedLog
from .worldconfig import WorldConfig

log = logging.getLogger(__name__)

PROBLEMS = (LaunchError, RestError, RconError, SteamError, BackupError, DownloadError, IniError, OSError, ValueError)


class State(StrEnum):
    NO_SERVER = "no_server"
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    INSTALLING = "installing"
    AWAY = "away"


class Link(StrEnum):
    OFF = "off"
    WAITING = "waiting"
    READY = "ready"
    REFUSED = "refused"


class Busy(RuntimeError):
    """Another job is still running."""


@dataclass(frozen=True, slots=True)
class TaskView:
    name: str
    detail: str
    percent: float | None
    can_cancel: bool


@dataclass(frozen=True, slots=True)
class Snapshot:
    state: State = State.NO_SERVER
    link: Link = Link.OFF
    started_at: float | None = None
    cpu: float = 0.0
    memory: int = 0
    info: ServerInfo | None = None
    metrics: Metrics | None = None
    players: tuple[Player, ...] | None = None
    task: TaskView | None = None
    restart_at: float | None = None
    backup_at: float | None = None
    settings_waiting: int = 0
    asleep: bool = False

    @property
    def running(self) -> bool:
        return self.started_at is not None


@dataclass(frozen=True, slots=True)
class SettingsChanged:
    """Sent after any choice in the app is saved."""


@dataclass(frozen=True, slots=True)
class LogLine:
    text: str


class Engine:
    def __init__(self, paths: AppPaths, *, poll: float = 3.0) -> None:
        self.paths = paths.ensure()
        self.store = SettingsStore(paths.settings)
        self.secrets = SecretStore(paths.secrets)
        self.bus = EventBus()
        self.history = History(paths.history)
        self.metrics = MetricHistory()
        self.features = FeatureHost(self)
        self.snapshot = Snapshot()
        self.steam_lock = threading.Lock()
        self.addons = Addons(paths.root / "addons.json", paths.tools)
        self._limits_at = 0.0
        self._limited = False
        self._poll = poll
        self._wake = threading.Event()
        self._closing = threading.Event()
        self._lock = threading.RLock()
        self._task: Task | None = None
        self._task_state: State | None = None
        self._expect_exit = False
        self._ready_reported = False
        self._was_running = False
        self._player_watchers: set[str] = set()
        self._thread: threading.Thread | None = None
        self._features_dirty = True
        self._start_requested = False
        self._misses = 0
        self.speeds = SpeedLog(paths.root / "speeds.json")
        self._speed_since: tuple[float, int] = (0.0, NORMAL)
        self._bind_server()

    # Setup

    @property
    def settings(self):
        return self.store.value

    def _bind_server(self) -> None:
        folder = self.settings.server.folder.strip()
        if folder and not self.distant:
            self.layout: ServerLayout | None = ServerLayout(Path(folder))
            self.process: ServerProcess | None = ServerProcess(self.layout, self.paths.logs)
            self.world: WorldConfig | None = WorldConfig(self.layout, self.paths.root / "waiting-settings.json")
            self.tuning: EngineConfig | None = EngineConfig(self.layout, self.paths.root / "waiting-engine.json")
        else:
            self.layout = self.process = self.world = self.tuning = None

    @property
    def distant(self) -> bool:
        """The server runs on another computer, so only its control connection can be used."""
        return bool(self.settings.server.address.strip())

    @property
    def steamcmd(self) -> SteamCmd:
        folder = self.settings.server.steamcmd_folder.strip()
        return SteamCmd(Path(folder) if folder else self.paths.default_steamcmd)

    @property
    def backup_folder(self) -> Path:
        folder = self.settings.backup.folder.strip()
        return Path(folder) if folder else self.paths.default_backups

    def use_server(self, folder: Path) -> None:
        with self._lock:
            if self._task is not None:
                raise Busy(f"Wait for this to finish first: {self._task.name}.")
            self.settings.server.folder = str(folder)
            self.settings.server.address = ""
            self._bind_server()
            self._was_running = False
        self.save_settings()

    def use_distant(self, address: str, port: int, password: str) -> ServerInfo:
        """Look after a server on another computer. Nothing is kept unless it answers."""
        address = address.strip()
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,253}", address):
            raise ValueError("Type only the other computer's address, for example 192.168.1.20.")
        info = RestClient(port, password, host=address).info()
        with self._lock:
            if self._task is not None:
                raise Busy(f"Wait for this to finish first: {self._task.name}.")
            self.secrets.set("server_password", password)
            self.settings.server.address = address
            self.settings.server.control_port = port
            self._bind_server()
            self._was_running = False
        self.save_settings()
        return info

    def leave_distant(self) -> None:
        with self._lock:
            if self._task is not None:
                raise Busy(f"Wait for this to finish first: {self._task.name}.")
            self.settings.server.address = ""
            self._bind_server()
            self._was_running = False
        self.secrets.set("server_password", "")
        self.save_settings()

    def save_settings(self) -> None:
        self.store.save()
        self._features_dirty = True
        self._wake.set()
        self.bus.publish(SettingsChanged())

    def client(self, timeout: float = 5.0) -> RestClient:
        if self.distant:
            server = self.settings.server
            return RestClient(
                server.control_port, self.secrets.get("server_password"), host=server.address.strip(), timeout=timeout
            )
        connection = self.world.connection() if self.world else None
        if connection is None or not connection.usable:
            raise RestError("The connection to the server is turned off.")
        return RestClient(connection.port, connection.password, timeout=timeout)

    # Lifetime

    def start(self) -> None:
        if self._thread is None:
            self._start_requested = self.settings.server.start_with_app
            self._thread = threading.Thread(target=self._loop, name="engine", daemon=True)
            self._thread.start()

    def close(self) -> None:
        """Stop this app's own work. The Palworld server keeps running."""
        self._closing.set()
        self._wake.set()
        task = self._task
        if task is not None:
            task.cancel()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self.features.stop_all()

    def wake(self) -> None:
        self._wake.set()

    def watch_players(self, name: str, wanted: bool) -> None:
        """The player list is only requested while something is using it."""
        if wanted:
            self._player_watchers.add(name)
            self._wake.set()
        else:
            self._player_watchers.discard(name)

    # The loop

    def _loop(self) -> None:
        while not self._closing.is_set():
            began = time.monotonic()
            try:
                if self._features_dirty:
                    self._features_dirty = False
                    self.features.sync()
                self._observe()
                if self._start_requested:
                    self._start_requested = False
                    self._start_with_app()
                self.features.tick(time.time())
            except Exception:
                log.exception("The engine loop failed once and will continue")
            pause = self._poll if self.snapshot.running or self._task else max(self._poll, 5.0)
            self._wake.wait(max(0.2, pause - (time.monotonic() - began)))
            self._wake.clear()

    def _start_with_app(self) -> None:
        if self.snapshot.state is State.STOPPED:
            with contextlib.suppress(Busy):
                self.start_server()

    def _observe_distant(self) -> None:
        before = self.snapshot
        try:
            client = self.client()
            metrics = client.metrics()
            info = before.info or client.info()
            players = tuple(client.players()) if self._player_watchers else None
        except RestError as error:
            self._misses += 1
            if self._was_running and (self._misses >= 3 or self._expect_exit):
                self._was_running = False
                if not self._expect_exit:
                    self.announce_event(Kind.STOPPED, "The server stopped answering", str(error), Level.WARNING)
            if self._was_running:
                self._publish(replace(before, link=Link.WAITING, task=self._task_view()))
                return
            link = Link.REFUSED if isinstance(error, WrongPassword) else Link.WAITING
            self._publish(Snapshot(state=self._task_state or State.AWAY, link=link, task=self._task_view()))
            return
        self._misses = 0
        self._was_running = True
        if self.settings.timed_bans:
            self._lift_bans()
        started = time.time() - metrics.uptime
        if before.started_at is not None and abs(before.started_at - started) < 10:
            started = before.started_at
        self.metrics.add(0, 0, metrics.players, metrics.fps)
        self._publish(
            Snapshot(
                state=self._task_state or State.RUNNING,
                link=Link.READY,
                started_at=started,
                info=info,
                metrics=metrics,
                players=players,
                task=self._task_view(),
            )
        )

    def _observe(self) -> None:
        if self.distant:
            self._observe_distant()
            return
        process, layout = self.process, self.layout
        if process is None or layout is None or not layout.installed:
            self._was_running = False
            state = self._task_state or State.NO_SERVER
            self._publish(Snapshot(state=state, task=self._task_view()))
            return
        usage = process.usage()
        if usage is None:
            if self._was_running and not self._expect_exit:
                self._was_running = False
                self._server_vanished(process.exit_code())
            self._was_running = False
            self._ready_reported = False
            self._publish(
                Snapshot(
                    state=self._task_state or State.STOPPED,
                    task=self._task_view(),
                    settings_waiting=self._count_waiting(),
                    asleep=bool(getattr(self.features.get("sleep"), "asleep", False)),
                )
            )
            return
        self._was_running = True
        started = process.started_at() or time.time()
        self._apply_limits()
        link, info, metrics, players = self._ask_server(started)
        if link is Link.READY and self.settings.timed_bans:
            self._lift_bans()
        ready = link is not Link.WAITING or time.time() - started > 240
        state = self._task_state or (State.RUNNING if ready else State.STARTING)
        self.metrics.add(usage.cpu_percent, usage.memory, metrics.players if metrics else 0, metrics.fps if metrics else 0)
        if metrics is not None and self.tuning is not None:
            if self._speed_since[0] != started:
                self._speed_since = (started, self.tuning.now().tick_rate or NORMAL)
            if metrics.players:
                self.speeds.note(started, self._speed_since[1], metrics.fps, usage.cpu_percent, metrics.players)
        self._publish(
            Snapshot(
                state=state,
                link=link,
                started_at=started,
                cpu=usage.cpu_percent,
                memory=usage.memory,
                info=info,
                metrics=metrics,
                players=players,
                task=self._task_view(),
                restart_at=self._due("scheduled_restart"),
                backup_at=self._due("backups"),
                settings_waiting=self._count_waiting(),
            )
        )

    def _count_waiting(self) -> int:
        if self.world is None or self.tuning is None:
            return 0
        return len(self.world.pending()) + len(self.tuning.waiting)

    def _apply_limits(self) -> None:
        launch, now = self.settings.server.launch, time.monotonic()
        wanted = bool(launch.cores) or launch.priority != "normal"
        if self.process is not None and now >= self._limits_at and (wanted or self._limited):
            self._limits_at = now + 30
            self._limited = wanted
            self.process.apply_limits(launch)

    def _lift_bans(self) -> None:
        bans, now = self.settings.timed_bans, time.time()
        for user_id in [user_id for user_id, until in bans.items() if until <= now]:
            try:
                self.unban(user_id)
            except RestError:
                return

    def _due(self, feature_id: str) -> float | None:
        runtime = self.features.get(feature_id)
        return runtime.due_at if runtime is not None else None

    def _ask_server(self, started: float) -> tuple[Link, ServerInfo | None, Metrics | None, tuple[Player, ...] | None]:
        connection = self.world.connection() if self.world else None
        if connection is None or not connection.usable:
            return Link.OFF, None, None, None
        previous = self.snapshot
        known = previous.info if previous.started_at == started else None
        try:
            client = self.client()
            metrics = client.metrics()
            info = known or client.info()
            players = tuple(client.players()) if self._player_watchers else None
        except WrongPassword:
            return Link.REFUSED, known, None, None
        except RestError:
            return Link.WAITING, known, None, None
        return Link.READY, info, metrics, players

    def _publish(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.bus.publish(snapshot)

    def _task_view(self) -> TaskView | None:
        task = self._task
        return TaskView(task.name, task.detail, task.percent, task.can_cancel) if task else None

    def _task_changed(self, _task: Task) -> None:
        current = self.snapshot
        view = self._task_view()
        if view != current.task:
            self._publish(replace(current, task=view, state=self._task_state or current.state))

    def _server_vanished(self, code: int | None) -> None:
        runtime = self.features.get("crash_restart")
        if code == 0 and not self.settings.crash.restart_after_clean_exit:
            self.announce_event(Kind.STOPPED, "Server stopped", "It was closed from inside the game or its own window.")
            return
        detail = "It closed without being asked to."
        if code is not None and code < 0 and not WINDOWS:
            detail += f" Signal {-code}."
        elif code is not None:
            detail += f" Exit code {code & 0xFFFFFFFF:#x}." if code < 0 or code > 255 else f" Exit code {code}."
        self.announce_event(Kind.CRASHED, "Server crashed", detail, Level.ERROR)
        if runtime is not None:
            runtime.server_crashed()

    # Events

    def announce_event(self, kind: str, title: str, detail: str = "", level: str = Level.INFO) -> None:
        event = Event(kind, title, detail, level)
        self.history.add(event)
        log.info("%s: %s %s", kind, title, detail)
        self.bus.publish(event)

    def report_problem(self, title: str, detail: str = "") -> None:
        self.announce_event(Kind.TASK_FAILED, title, detail, Level.ERROR)

    def background(self, work: Callable[[], None], name: str) -> threading.Thread:
        def run() -> None:
            try:
                work()
            except Exception:
                log.exception("Background work failed: %s", name)

        thread = threading.Thread(target=run, name=name, daemon=True)
        thread.start()
        return thread

    # Jobs. Only one can change the server at a time.

    @property
    def busy(self) -> bool:
        return self._task is not None

    def _begin(self, name: str, state: State | None, work: Callable[[Task], None], *, can_cancel: bool = True) -> Task:
        with self._lock:
            if self._closing.is_set():
                raise Busy("The app is closing.")
            if self._task is not None:
                raise Busy(f"Wait for this to finish first: {self._task.name}.")
            task = Task(name, self._task_changed, can_cancel=can_cancel)
            self._task = task
            self._task_state = state

        def run() -> None:
            try:
                work(task)
            except Cancelled:
                task.problem = "It was cancelled."
                self.announce_event(Kind.NOTE, f"{name} was cancelled")
            except PROBLEMS as error:
                log.warning("%s failed", name, exc_info=True)
                task.problem = str(error) or "It did not finish."
                self._job_failed(name, str(error))
            except Exception as error:
                log.exception("%s failed unexpectedly", name)
                task.problem = "Something unexpected went wrong."
                self._job_failed(name, f"Unexpected problem: {error}")
            finally:
                with self._lock:
                    self._task = None
                    self._task_state = None
                    self._expect_exit = False
                task.finished.set()
                self._wake.set()

        threading.Thread(target=run, name="job", daemon=True).start()
        self._wake.set()
        return task

    def _job_failed(self, name: str, detail: str) -> None:
        kind = Kind.BACKUP_FAILED if name.startswith("Backing up") else Kind.TASK_FAILED
        self.announce_event(kind, f"{name} did not finish", detail, Level.ERROR)

    def cancel(self) -> None:
        task = self._task
        if task is not None:
            task.cancel()

    def _need(self) -> tuple[ServerLayout, ServerProcess, WorldConfig]:
        if self.distant:
            raise LaunchError("This server runs on another computer, so that has to be done there.")
        if self.layout is None or self.process is None or self.world is None:
            raise LaunchError("Choose or install a server first.")
        return self.layout, self.process, self.world

    def start_server(self) -> Task:
        return self._begin("Starting the server", State.STARTING, lambda task: self._bring_up(task, "Server started"))

    def stop_server(self, seconds: int = 0, *, reason: str = "") -> Task:
        self._forget_plans()

        def work(task: Task) -> None:
            if self.distant:
                self._bring_down_distant(task, seconds, reason or "Server closing")
            else:
                self._bring_down(task, seconds, reason or "Server closing")
            self.announce_event(Kind.STOPPED, "Server stopped", reason)

        return self._begin("Stopping the server", State.STOPPING, work)

    def stop_without_saving(self) -> Task:
        """Ends the server at once. Anything since the last save is lost."""
        self._forget_plans()

        def work(task: Task) -> None:
            self._expect_exit = True
            task.update("Ending the server")
            if self.distant:
                self.client(timeout=10).stop()
                self.announce_event(Kind.STOPPED, "Server stopped without saving", "", Level.WARNING)
                return
            _, process, world = self._need()
            with contextlib.suppress(RestError):
                self.client(timeout=3).stop()
            if not process.wait_gone(5):
                process.kill()
            self._after_down(world)
            self.announce_event(Kind.STOPPED, "Server stopped without saving", "", Level.WARNING)

        return self._begin("Ending the server", State.STOPPING, work, can_cancel=False)

    def _forget_plans(self) -> None:
        """A deliberate stop also calls off any planned crash restart."""
        if (crash := self.features.get("crash_restart")) is not None:
            crash.cancel()

    def restart_server(self, seconds: int = 0, *, reason: str = "", back_up: bool | None = None) -> Task:
        if back_up is None:
            back_up = bool(self.settings.features.get("backups")) and self.settings.backup.before_restart

        def work(task: Task) -> None:
            self.announce_event(Kind.RESTARTING, "Restart in progress", reason)
            self._bring_down(task, seconds, "Server restarting")
            if back_up:
                self._backup_or_warn(task, "restart")
            self._bring_up(task, "Server restarted")

        return self._begin("Restarting the server", State.STOPPING, work)

    def install_server(self, folder: Path | None = None, *, seconds: int = 0) -> Task:
        """Install, update or repair. A running server is stopped first and started again after."""
        if not CAN_HOST:
            raise LaunchError("Palworld's server does not run on a Mac.")
        target = folder or (self.layout.root if self.layout else None)
        if target is None:
            raise LaunchError("Choose a folder for the server first.")
        fresh = not ServerLayout(target).installed

        def work(task: Task) -> None:
            was_running = self.process is not None and self.process.find() is not None
            before = self.layout.installed_build() if self.layout else ""
            if was_running:
                self._bring_down(task, seconds, "Server updating")
            self._task_state = State.INSTALLING
            if not fresh and self.layout is not None and saves.list_worlds(self.layout):
                self._backup_or_warn(task, "update")
            try:
                with self.steam_lock:
                    self.steamcmd.install(target, task, lambda line: self.bus.publish(LogLine(line)))
            finally:
                if was_running and not self._closing.is_set() and ServerLayout(target).installed:
                    self._task_state = State.STARTING
                    self._bring_up(task, "Server started")
            if fresh:
                self.settings.server.folder = str(target)
                self.settings.server.address = ""
                self._bind_server()
                assert self.world is not None
                self.world.write(self.world.connection_changes())
                self.store.save()
                self.bus.publish(SettingsChanged())
                self.announce_event(Kind.UPDATED, "Server installed", f"In {target}", Level.GOOD)
                return
            after = self.layout.installed_build() if self.layout else ""
            changed = bool(after) and before != after
            detail = f"Build {after}" if changed else "It already had the newest version. Its files were checked."
            self.announce_event(Kind.UPDATED, "Server updated" if changed else "Server is up to date", detail, Level.GOOD)

        name = "Installing the server" if fresh else "Updating the server"
        return self._begin(name, State.INSTALLING, work)

    def back_up(self, reason: str = "manual") -> Task:
        return self._begin("Backing up the world", None, lambda task: self._backup(task, reason))

    def restore(self, item: Backup) -> Task:
        def work(task: Task) -> None:
            layout, process, _ = self._need()
            was_running = process.find() is not None
            if was_running:
                self._bring_down(task, 0, "Restoring a backup")
            if saves.list_worlds(layout):
                backup.create(layout, self.backup_folder, "restore", task)
            backup.restore(layout, item.path, task)
            when = text.when(item.made_at)
            self.announce_event(Kind.RESTORED, "World restored", f"From the backup made {when}", Level.GOOD)
            if was_running:
                self._bring_up(task, "Server started")

        return self._begin("Restoring the world", State.STOPPING, work)

    def switch_world(self, world_id: str) -> Task:
        def work(task: Task) -> None:
            layout, process, _ = self._need()
            was_running = process.find() is not None
            if was_running:
                self._bring_down(task, 0, "Switching worlds")
            saves.set_active_world(layout, world_id)
            self.announce_event(Kind.NOTE, "World switched", f"The server now loads {world_id}")
            if was_running:
                self._bring_up(task, "Server started")

        return self._begin("Switching worlds", State.STOPPING, work)

    def import_world(self, source: Path) -> Task:
        """Copy a world in and load it. The one in use now is backed up first."""

        def work(task: Task) -> None:
            layout, process, _ = self._need()
            was_running = process.find() is not None
            if was_running:
                self._bring_down(task, 0, "Switching worlds")
            if saves.list_worlds(layout):
                backup.create(layout, self.backup_folder, "import", task)
            world_id = saves.import_world(layout, source, task)
            saves.set_active_world(layout, world_id)
            self.announce_event(Kind.NOTE, "World added", "The server now loads it.", Level.GOOD)
            if was_running:
                self._bring_up(task, "Server started")

        return self._begin("Adding a world", State.STOPPING, work)

    def set_options_aside(self, world: Path) -> Task:
        def work(task: Task) -> None:
            _, process, _ = self._need()
            was_running = process.find() is not None
            if was_running:
                self._bring_down(task, 0, "Changing settings")
            saves.set_options_aside(world)
            self.announce_event(Kind.NOTE, "The world's own settings were set aside", "World settings apply to it again.")
            if was_running:
                self._bring_up(task, "Server started")

        return self._begin("Setting the world's own settings aside", State.STOPPING, work)

    # Community tools

    def install_addon(self, addon: Addon) -> Task:
        def work(task: Task) -> None:
            if addon is not SAVE_TOOLS and self.process is not None and self.process.find() is not None:
                raise LaunchError(f"Stop the server before installing {addon.name}.")
            version = self.addons.install(addon, self.layout, task)
            detail = "" if addon is SAVE_TOOLS else "It loads the next time the server starts."
            self.announce_event(Kind.UPDATED, f"{addon.name} {version} installed", detail, Level.GOOD)
            self.bus.publish(SettingsChanged())

        return self._begin(f"Installing {addon.name}", None, work)

    def remove_addon(self, addon: Addon) -> None:
        if self.busy:
            raise Busy("Wait for the current job to finish first.")
        if addon is not SAVE_TOOLS and self.process is not None and self.process.find() is not None:
            raise LaunchError(f"Stop the server before removing {addon.name}.")
        self.addons.remove(addon, self.layout)
        self.announce_event(Kind.NOTE, f"{addon.name} removed", "Its settings and logs were left in place.")

    def edit_world(self, seconds: int = 0) -> Task:
        """Open the save editor on a stopped, backed-up world. The server stays off until the editor closes."""
        program = self.addons.target(SAVE_TOOLS, None) / "PalworldSaveTools.exe"
        if not program.is_file():
            raise LaunchError("Install PalworldSaveTools first.")

        def work(task: Task) -> None:
            layout, _, _ = self._need()
            self._bring_down(task, seconds, "Server closing for changes to the world")
            level = layout.worlds / saves.active_world(layout) / "Level.sav"
            backup.create(layout, self.backup_folder, "edit", task)
            before = level.stat().st_mtime_ns
            task.update("PalworldSaveTools is open. Close it when you are done.", can_cancel=False)
            self.process.run_beside(program)
            changed = level.stat().st_mtime_ns != before
            detail = "The world was changed. A backup from before is in your list." if changed else "Nothing was changed."
            self.announce_event(Kind.NOTE, "Save editor closed", detail, Level.GOOD if changed else Level.INFO)

        return self._begin("Editing the world", State.STOPPING, work)

    # World settings

    def change_world_settings(self, changes: Mapping[str, str]) -> bool:
        """Returns True when the changes are in place, False when they wait for the next start."""
        _, process, world = self._need()
        if self._task is not None and self._task_state is not None:
            raise Busy(f"Wait for this to finish first: {self._task.name}.")
        if process.find() is not None:
            world.hold(changes)
            self._wake.set()
            return False
        world.write(changes)
        self._wake.set()
        return True

    def change_tuning(self, changes: Mapping[str, object]) -> bool:
        """The server's speed, in Engine.ini. The answer means the same as for the world settings."""
        process = self._need()[1]
        if self._task is not None and self._task_state is not None:
            raise Busy(f"Wait for this to finish first: {self._task.name}.")
        assert self.tuning is not None
        running = process.find() is not None
        (self.tuning.hold if running else self.tuning.write)(changes)
        self._wake.set()
        return not running

    def check_settings(self) -> list[doctor.Finding]:
        layout, _, world = self._need()
        assert self.tuning is not None
        return doctor.check(layout, world, self.tuning, self.settings.server.launch)

    def fix_settings(self, findings: Sequence[doctor.Finding]) -> bool:
        """Put these right. Returns False when that waits for the next start."""
        _, process, world = self._need()
        if self._task is not None and self._task_state is not None:
            raise Busy(f"Wait for this to finish first: {self._task.name}.")
        assert self.tuning is not None
        stopped = process.find() is None
        doctor.fix(findings, world, self.tuning, self.settings.server.launch, now=stopped)
        self.save_settings()
        aside = next((item.world for item in findings if item.world is not None), None)
        if aside is not None:
            self.set_options_aside(aside)
        return stopped or aside is not None

    # Steps shared by the jobs

    def _port_free(self, port: int, kind: socket.SocketKind) -> bool:
        with socket.socket(socket.AF_INET, kind) as probe:
            try:
                probe.bind(("0.0.0.0", port) if kind is socket.SOCK_DGRAM else ("127.0.0.1", port))
            except OSError:
                return False
        return True

    def _bring_up(self, task: Task, title: str) -> None:
        _, process, world = self._need()
        self._task_state = State.STARTING
        self._expect_exit = True
        task.update("Getting the world settings ready", can_cancel=True)
        if process.find() is not None:
            raise LaunchError("The server is already running.")
        self._write_settings(world)
        port = self.settings.server.launch.port
        if (sleeper := self.features.get("sleep")) is not None:
            sleeper.release()
        for _ in range(10):
            if self._port_free(port, socket.SOCK_DGRAM):
                break
            task.sleep(1)
        else:
            raise LaunchError(f"Port {port} is already in use by another program.")
        task.update("Starting", can_cancel=False)
        process.start(self.settings.server.launch, map_data=bool(self.settings.features.get("world_map")))
        for _ in range(20):
            task.sleep(0.25)
            if process.find() is None and process.exit_code() is not None:
                break
        if process.find() is None:
            code = process.exit_code()
            raise LaunchError(f"The server closed right after starting (exit code {code}). Open Console to see why.")
        self._was_running = True
        self._expect_exit = False
        self.announce_event(Kind.STARTED, title, f"Port {port}", Level.GOOD)

    def _write_settings(self, world: WorldConfig) -> None:
        """Everything that waited, and a file the server can read. It would drop a damaged one without a word."""
        damage = [] if world.whole else world.found().damage
        if damage:
            world.write({})
            words = "; ".join(damage)
            detail = f"What was wrong: {words}. The old file is beside it, ending in .before-repair."
            self.announce_event(Kind.NOTE, "The world settings file was repaired", detail, Level.GOOD)
        elif not world.apply_waiting() and not world.layout.world_settings.is_file():
            world.write({})
        if self.tuning is not None:
            self.tuning.apply_waiting()

    def _bring_down(self, task: Task, seconds: int, message: str) -> None:
        _, process, world = self._need()
        running = process.find()
        if running is None:
            self._after_down(world)
            return
        client: RestClient | None = None
        try:
            client = self.client(timeout=10)
            client.metrics()
        except RestError:
            client = None
        if client is not None:
            self._count_down(task, client, seconds, message)
            task.update("Saving the world", can_cancel=False)
            self._expect_exit = True
            with contextlib.suppress(RestError):
                client.save()
            task.update("Waiting for the server to close", can_cancel=False)
            try:
                client.shutdown(1, message)
            except RestError:
                if process.find() is not None:
                    ask_to_close(running.pid)
        else:
            task.update("Asking the server to close", can_cancel=False)
            self._expect_exit = True
            ask_to_close(running.pid)
        if not process.wait_gone(self.settings.server.stop_timeout):
            process.kill()
            self.announce_event(
                Kind.NOTE,
                "Server had to be ended",
                f"It did not close within {self.settings.server.stop_timeout} seconds.",
                Level.WARNING,
            )
        self._after_down(world)

    def _bring_down_distant(self, task: Task, seconds: int, message: str) -> None:
        client = self.client(timeout=10)
        client.metrics()
        self._count_down(task, client, seconds, message)
        task.update("Saving the world", can_cancel=False)
        client.save()
        task.update("Waiting for the server to close", can_cancel=False)
        self._expect_exit = True
        client.shutdown(1, message)
        for _ in range(self.settings.server.stop_timeout):
            task.sleep(1)
            try:
                self.client(timeout=2).metrics()
            except RestError:
                return
        raise RestError("The server was asked to close, but it is still answering.")

    def _after_down(self, world: WorldConfig) -> None:
        self._was_running = False
        world.apply_waiting()
        if self.tuning is not None:
            self.tuning.apply_waiting()
        self.speeds.keep()

    def _count_down(self, task: Task, client: RestClient, seconds: int, message: str) -> None:
        if seconds <= 0:
            return
        deadline = time.monotonic() + seconds
        for mark in warning_marks(seconds):
            while (left := deadline - time.monotonic()) > mark:
                task.update(f"{message} in {text.duration(left)}")
                task.sleep(min(1.0, left - mark))
            with contextlib.suppress(RestError):
                client.announce(f"{message} in {text.duration(mark)}")
        while (left := deadline - time.monotonic()) > 0:
            task.update(f"{message} in {text.duration(left)}")
            task.sleep(min(1.0, left))

    def _backup(self, task: Task, reason: str) -> Backup:
        layout, process, _ = self._need()
        if process.find() is not None:
            with contextlib.suppress(RestError):
                task.update("Saving the world")
                self.client().save()
                task.sleep(1)
        made = backup.create(layout, self.backup_folder, reason, task)
        options = self.settings.backup
        backup.tidy(self.backup_folder, options)
        if elsewhere := options.copy_to.strip():
            task.update("Copying the backup to the second folder")
            try:
                backup.copy_elsewhere(made, Path(elsewhere))
                backup.tidy(Path(elsewhere), options)
            except (OSError, BackupError) as error:
                self.announce_event(Kind.BACKUP_FAILED, "Second copy failed", str(error), Level.WARNING)
        self.announce_event(Kind.BACKUP_DONE, "Backup finished", text.size(made.size), Level.GOOD)
        return made

    def _backup_or_warn(self, task: Task, reason: str) -> None:
        """A failed backup is reported but never leaves the server down."""
        try:
            self._backup(task, reason)
        except (BackupError, OSError) as error:
            self.announce_event(Kind.BACKUP_FAILED, "Backup failed", str(error), Level.ERROR)

    # Live controls

    def say(self, message: str) -> None:
        self.client().announce(message)

    def save_world(self) -> None:
        self.client().save()

    def kick(self, player: Player, message: str = "") -> None:
        self.client().kick(player.user_id, message)
        self.announce_event(Kind.PLAYER_MODERATED, f"{player.name} was kicked", message)

    def ban(self, player: Player, message: str = "", hours: float = 0) -> None:
        self.ban_id(player.user_id, message, hours, name=player.name)

    def ban_id(self, user_id: str, message: str = "", hours: float = 0, *, name: str = "") -> None:
        """Works for people who are offline too. With hours, the ban is lifted by itself."""
        self.client().ban(user_id, message)
        if hours:
            self.settings.timed_bans[user_id] = time.time() + hours * 3600
            self.store.save()
        elif self.settings.timed_bans.pop(user_id, None) is not None:
            self.store.save()
        detail = f"For {text.duration(hours * 3600)}. {message}".strip() if hours else message
        self.announce_event(Kind.PLAYER_MODERATED, f"{name or user_id} was banned", detail)

    def run_command(self, command: str) -> str:
        """A typed console command. The server must have RCON turned on."""
        world = self._need()[2]
        values = world.raw(include_waiting=False)
        if values.get("RCONEnabled", "").strip().lower() != "true":
            raise RconError("Typed commands need RCON. Turn it on in World settings, then restart the server.")
        return rcon.run(int(float(values.get("RCONPort", "25575"))), world.connection().password, command)

    def unban(self, user_id: str) -> None:
        self.client().unban(user_id)
        if self.settings.timed_bans.pop(user_id, None) is not None:
            self.store.save()
        self.announce_event(Kind.PLAYER_MODERATED, "Ban removed", user_id)

    def banned(self) -> list[str]:
        if self.layout is None:
            return []
        try:
            lines = self.layout.ban_list.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return []
        return [line.strip() for line in lines if line.strip()]

    def uptime_started(self) -> datetime | None:
        started = self.snapshot.started_at
        return datetime.fromtimestamp(started) if started else None
