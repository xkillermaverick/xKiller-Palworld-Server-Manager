"""Runs other programs that take a while, in a way that can be stopped and does not get in the server's way."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from .layout import WINDOWS
from .power import quiet_process
from .tasks import Task


class ProgramError(RuntimeError):
    """Another program could not do its job, in words the user can read."""


# Programs that open a window with a command in it, and what they want before the command.
_TERMINALS = (
    ("x-terminal-emulator", "-e"),
    ("gnome-terminal", "--"),
    ("konsole", "-e"),
    ("xfce4-terminal", "-x"),
    ("ptyxis", "--"),
    ("kitty",),
    ("alacritty", "-e"),
    ("foot",),
    ("xterm", "-e"),
)


def open_console(lstCommand: Sequence[str], pthFolder: Path) -> bool:
    """Opens a program in a text window of its own, where somebody can type. Says if there was a way to do that."""
    if WINDOWS:
        subprocess.Popen(list(lstCommand), cwd=pthFolder, creationflags=subprocess.CREATE_NEW_CONSOLE, close_fds=True)
        return True
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    for strProgram, *lstWords in _TERMINALS:
        if strFound := shutil.which(strProgram):
            with contextlib.suppress(OSError):
                subprocess.Popen(
                    [strFound, *lstWords, *lstCommand],
                    cwd=pthFolder,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
    return False


def run_long(
    lstCommand: Sequence[str],
    objTask: Task,
    *,
    dicMore: Mapping[str, str] | None = None,
    dblLimit: float = 3600,
    pthInput: Path | None = None,
    pthFolder: Path | None = None,
) -> tuple[int, str]:
    """Runs a program at low priority until it is done. Returns its code and everything it said.

    ``pthInput`` is a file that it reads as if somebody typed it. ``pthFolder`` is where it works.
    """
    intFlags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if WINDOWS else 0
    dblEnd = time.monotonic() + dblLimit
    # A file and not a pipe: a program that says a lot would otherwise stop and wait for somebody to read it.
    with tempfile.TemporaryFile() as filOutput, Path(pthInput or os.devnull).open("rb") as filInput:
        try:
            prcOther = subprocess.Popen(
                list(lstCommand),
                stdin=filInput,
                stdout=filOutput,
                stderr=subprocess.STDOUT,
                creationflags=intFlags,
                cwd=pthFolder,
                env={**os.environ, **(dicMore or {})},
            )
        except OSError as excError:
            raise ProgramError(f"It could not be started: {excError.strerror or excError}.") from excError
        try:
            quiet_process(prcOther.pid)
            while prcOther.poll() is None:
                objTask.sleep(0.1)  # Stops here when somebody cancels.
                if time.monotonic() > dblEnd:
                    raise ProgramError("It took too long.")
        finally:
            if prcOther.poll() is None:
                prcOther.kill()
                prcOther.wait(10)
        filOutput.seek(0)
        return prcOther.returncode, filOutput.read().decode("utf-8", "replace")


def own_command(pthFile: Path) -> list[str]:
    """How a program or a script of the user is started. Windows starts .bat and .cmd files by itself."""
    if not pthFile.is_file():
        raise ProgramError("That file is not there any more.")
    if pthFile.suffix.casefold() == ".ps1":
        strShell = shutil.which("powershell") or shutil.which("pwsh") or "powershell"
        return [strShell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(pthFile)]
    if not WINDOWS and not os.access(pthFile, os.X_OK):
        return ["sh", str(pthFile)]
    return [str(pthFile)]
