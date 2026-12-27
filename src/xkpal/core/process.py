"""Finds, starts and ends the Palworld server process."""

from __future__ import annotations

import contextlib
import os
import shlex
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psutil

from .layout import WINDOWS, ServerLayout
from .settings import LaunchSettings


class LaunchError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Usage:
    cpu_percent: float
    memory: int


def split_arguments(text: str) -> list[str]:
    """Split typed options, keeping quoted values together and backslashes intact."""
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=False)
        lexer.whitespace_split = True
        lexer.escape = ""
        lexer.commenters = ""
        return list(lexer)
    except ValueError as error:
        raise LaunchError("The extra start options have a quotation mark that is never closed.") from error


def build_arguments(launch: LaunchSettings, *, map_data: bool = False) -> list[str]:
    arguments = [f"-port={launch.port}"]
    if launch.community:
        arguments.append("-publiclobby")
        if launch.public_ip.strip():
            arguments.append(f"-publicip={launch.public_ip.strip()}")
        if launch.public_port:
            arguments.append(f"-publicport={launch.public_port}")
    if launch.performance_flags:
        arguments += ["-useperfthreads", "-NoAsyncLoadingThread", "-UseMultithreadForDS"]
        if launch.worker_threads:
            arguments.append(f"-NumberOfWorkerThreadsServer={launch.worker_threads}")
    if launch.json_log:
        arguments.append("-logformat=json")
    if map_data:
        arguments.append("-enable-gamedata-api")
    return arguments + split_arguments(launch.extra)


class ServerProcess:
    """Tracks one server folder. Servers from other folders are never touched."""

    def __init__(self, layout: ServerLayout, log_folder: Path) -> None:
        self.layout = layout
        self._logs = log_folder
        self._process: psutil.Process | None = None
        self._child: subprocess.Popen[bytes] | None = None
        self.log_file: Path | None = self._newest_log()

    def _newest_log(self) -> Path | None:
        logs = sorted(self._logs.glob("server-*.log"))
        return logs[-1] if logs else None

    def find(self) -> psutil.Process | None:
        """The running server, or None. Cheap when it is already known."""
        if self._process is not None:
            try:
                if self._process.is_running() and self._process.status() != psutil.STATUS_ZOMBIE:
                    return self._process
            except psutil.Error:
                pass
            self._process = None
        root = os.path.normcase(str(_resolve(self.layout.root)))
        found: list[psutil.Process] = []
        for process in psutil.process_iter(["name"]):
            name = (process.info["name"] or "").lower()
            if not name.startswith("palserver-"):
                continue
            with contextlib.suppress(psutil.Error, OSError):
                location = os.path.normcase(str(_resolve(Path(process.exe()))))
                if location.startswith(root + os.sep) and process.status() != psutil.STATUS_ZOMBIE:
                    found.append(process)
        if found:
            # The console build can start the real server as a child, so prefer the largest.
            self._process = max(found, key=_memory)
        return self._process

    def usage(self) -> Usage | None:
        process = self.find()
        if process is None:
            return None
        try:
            with process.oneshot():
                cpu = process.cpu_percent(None) / (psutil.cpu_count() or 1)
                return Usage(round(cpu, 1), process.memory_info().rss)
        except psutil.Error:
            return None

    def started_at(self) -> float | None:
        process = self.find()
        try:
            return process.create_time() if process else None
        except psutil.Error:
            return None

    def exit_code(self) -> int | None:
        """How the last server ended, when this app started it."""
        return self._child.poll() if self._child else None

    def command(self, launch: LaunchSettings, *, map_data: bool = False) -> list[str]:
        return [str(self.layout.console_binary), "Pal", *build_arguments(launch, map_data=map_data)]

    def apply_limits(self, launch: LaunchSettings) -> None:
        """The game picks its own cores a little after starting, so this is repeated now and then."""
        process = self.find()
        if process is None:
            return
        with contextlib.suppress(psutil.Error, OSError, ValueError, AttributeError):
            if WINDOWS:
                level = {"above": psutil.ABOVE_NORMAL_PRIORITY_CLASS, "high": psutil.HIGH_PRIORITY_CLASS}.get(
                    launch.priority, psutil.NORMAL_PRIORITY_CLASS
                )
                if process.nice() != level:
                    process.nice(level)
            total = psutil.cpu_count() or 1
            # The last cores are used, because Windows does most of its own work on the first ones.
            wanted = list(range(max(0, total - launch.cores), total)) if 0 < launch.cores < total else list(range(total))
            if process.cpu_affinity() != wanted:
                process.cpu_affinity(wanted)

    def start(self, launch: LaunchSettings, *, map_data: bool = False) -> None:
        if not self.layout.installed:
            raise LaunchError(f"There is no Palworld server in {self.layout.root}.")
        if self.find() is not None:
            raise LaunchError("The server is already running.")
        command = self.command(launch, map_data=map_data)
        options: dict[str, object] = {"cwd": self.layout.root, "stdin": subprocess.DEVNULL, "close_fds": True}
        if WINDOWS:
            group = subprocess.CREATE_NEW_PROCESS_GROUP
            window = subprocess.CREATE_NEW_CONSOLE if launch.show_console else subprocess.CREATE_NO_WINDOW
            options["creationflags"] = group | window
        else:
            options["start_new_session"] = True
        try:
            if launch.show_console and WINDOWS:
                self.log_file = None
                options.pop("stdin")
                self._child = subprocess.Popen(command, **options)  # type: ignore[call-overload]
            else:
                # Output goes to a file, not a pipe, so the server survives this app closing.
                self._trim_logs()
                self._logs.mkdir(parents=True, exist_ok=True)
                self.log_file = self._logs / f"server-{datetime.now():%Y%m%d-%H%M%S}.log"
                with self.log_file.open("ab") as output:
                    self._child = subprocess.Popen(  # type: ignore[call-overload]
                        command, stdout=output, stderr=subprocess.STDOUT, **options
                    )
        except OSError as error:
            raise LaunchError(f"The server could not be started: {error.strerror or error}") from error

    def run_beside(self, program: Path) -> None:
        """Open another program and wait until it is closed."""
        try:
            subprocess.run([str(program)], cwd=program.parent, stdin=subprocess.DEVNULL, check=False)
        except OSError as error:
            raise LaunchError(f"{program.stem} could not be opened: {error.strerror or error}") from error

    def _trim_logs(self, keep: int = 10) -> None:
        for old in sorted(self._logs.glob("server-*.log"))[: -(keep - 1)]:
            with contextlib.suppress(OSError):
                old.unlink()

    def wait_gone(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.find() is None:
                self._reap()
                return True
            time.sleep(0.25)
        return self.find() is None

    def _reap(self) -> None:
        if self._child is not None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                self._child.wait(timeout=5)

    def kill(self) -> None:
        """End the server and anything it started, at once."""
        process = self.find()
        if process is None:
            return
        family: Sequence[psutil.Process] = [process]
        with contextlib.suppress(psutil.Error):
            family = [*process.children(recursive=True), process]
        for member in family:
            with contextlib.suppress(psutil.Error):
                member.kill()
        psutil.wait_procs(list(family), timeout=15)
        self._process = None
        self._reap()


def _resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _memory(process: psutil.Process) -> int:
    try:
        return int(process.memory_info().rss)
    except psutil.Error:
        return 0
