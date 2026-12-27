"""Installs and updates the server with Valve's SteamCMD."""

from __future__ import annotations

import contextlib
import re
import shutil
import subprocess
import tarfile
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

from .download import download
from .layout import CAN_HOST, SERVER_APP, WINDOWS, ServerLayout
from .tasks import Cancelled, Task

WINDOWS_PACKAGE = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
LINUX_PACKAGE = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz"
MINIMUM_FREE = 8 * 1024**3

_PROGRESS = re.compile(r"Update state \(0x[0-9a-fA-F]+\) ([^,]+), progress: ([\d.]+)")
_WORDS = {
    "downloading": "Downloading the server",
    "verifying install": "Checking files",
    "verifying update": "Checking files",
    "preallocating": "Preparing disk space",
    "committing": "Finishing up",
    "reconfiguring": "Getting ready",
    "staging": "Moving files into place",
}

Line = Callable[[str], None]


class SteamError(RuntimeError):
    pass


def executable(folder: Path) -> Path:
    return folder / ("steamcmd.exe" if WINDOWS else "steamcmd.sh")


class SteamCmd:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    @property
    def installed(self) -> bool:
        return executable(self.folder).is_file()

    def ensure(self, task: Task) -> None:
        if self.installed:
            return
        task.update("Downloading SteamCMD from Valve")
        self.folder.mkdir(parents=True, exist_ok=True)
        package = self.folder / ("steamcmd.zip" if WINDOWS else "steamcmd_linux.tar.gz")
        download(WINDOWS_PACKAGE if WINDOWS else LINUX_PACKAGE, package, task, limit=64 * 1024**2)
        try:
            if WINDOWS:
                with zipfile.ZipFile(package) as archive:
                    archive.extractall(self.folder)  # noqa: S202
            else:
                with tarfile.open(package) as archive:
                    archive.extractall(self.folder, filter="data")
        except (OSError, zipfile.BadZipFile, tarfile.TarError) as error:
            raise SteamError("SteamCMD downloaded but could not be unpacked.") from error
        finally:
            with contextlib.suppress(OSError):
                package.unlink()
        if not self.installed:
            raise SteamError("SteamCMD could not be set up.")

    def _run(self, arguments: list[str], task: Task, line: Line, idle_timeout: float = 900) -> tuple[int, list[str]]:
        command = [str(executable(self.folder)), *arguments]
        flags = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
        try:
            process = subprocess.Popen(
                command,
                cwd=self.folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=flags,
                start_new_session=not WINDOWS,
            )
        except OSError as error:
            raise SteamError(f"SteamCMD could not be started: {error.strerror or error}") from error
        lines: list[str] = []
        activity = threading.Event()

        def read() -> None:
            assert process.stdout is not None
            for raw in process.stdout:
                activity.set()
                text = re.sub(r"\x1b\[[0-9;]*m", "", raw.decode("utf-8", errors="replace")).strip()
                if text:
                    lines.append(text)
                    line(text)

        reader = threading.Thread(target=read, name="steamcmd-output", daemon=True)
        reader.start()
        idle = 0.0
        try:
            while reader.is_alive():
                reader.join(0.25)
                task.check()
                if activity.is_set():
                    activity.clear()
                    idle = 0.0
                else:
                    idle += 0.25
                if idle > idle_timeout:
                    raise SteamError("SteamCMD stopped responding, so it was closed. Try again.")
            return process.wait(timeout=30), lines
        except (Cancelled, SteamError, subprocess.TimeoutExpired):
            _end_tree(process)
            raise
        finally:
            if process.stdout is not None and not reader.is_alive():
                process.stdout.close()

    def install(self, server: Path, task: Task, line: Line, *, validate: bool = True) -> None:
        """Install or update. Existing worlds and settings are left alone by SteamCMD."""
        if not CAN_HOST:
            raise SteamError("Palworld's server does not run on a Mac.")
        self.ensure(task)
        server.mkdir(parents=True, exist_ok=True)
        layout = ServerLayout(server)
        if not layout.installed and shutil.disk_usage(server).free < MINIMUM_FREE:
            raise SteamError(f"The server needs about 8 GB of free space, and {server.anchor or server} has less.")
        arguments = ["+force_install_dir", str(server), "+login", "anonymous", "+app_update", str(SERVER_APP)]
        if validate:
            arguments.append("validate")
        arguments.append("+quit")

        def follow(text: str) -> None:
            if match := _PROGRESS.search(text):
                stage = _WORDS.get(match[1].strip().lower(), match[1].strip().capitalize())
                task.update(stage, min(float(match[2]), 100.0))
            else:
                line(text)

        task.update("Starting SteamCMD")
        # A new SteamCMD updates itself first and can fail once while doing so.
        problem = ""
        for _ in range(3):
            code, lines = self._run(arguments, task, follow)
            if any("Success! App" in item for item in lines) and layout.installed:
                if not WINDOWS:
                    self._share_steam_library()
                return
            problem = next((item for item in reversed(lines) if "error" in item.lower()), f"exit code {code}")
            task.update("Trying again")
            task.sleep(3)
        raise SteamError(f"SteamCMD did not finish the install: {problem}")

    def _share_steam_library(self) -> None:
        """On Linux the server looks for Steam's library in the home folder, and does not bring its own."""
        source, target = self.folder / "linux64" / "steamclient.so", Path.home() / ".steam" / "sdk64" / "steamclient.so"
        if source.is_file() and not target.exists():
            with contextlib.suppress(OSError):
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)

    def latest_build(self, task: Task) -> str:
        """Ask Steam for the newest public build number."""
        self.ensure(task)
        arguments = ["+login", "anonymous", "+app_info_update", "1", "+app_info_print", str(SERVER_APP), "+quit"]
        for _ in range(2):
            _, lines = self._run(arguments, task, lambda _text: None, idle_timeout=120)
            if build := public_build("\n".join(lines)):
                return build
        return ""


def public_build(text: str) -> str:
    match = re.search(r'"branches"\s*\{\s*"public"\s*\{[^{}]*?"buildid"\s+"(\d+)"', text)
    return match[1] if match else ""


def _end_tree(process: subprocess.Popen[bytes]) -> None:
    import psutil

    with contextlib.suppress(psutil.Error):
        parent = psutil.Process(process.pid)
        for child in parent.children(recursive=True):
            with contextlib.suppress(psutil.Error):
                child.kill()
    with contextlib.suppress(OSError):
        process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=10)
