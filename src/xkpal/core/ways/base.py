"""What all ways to run the server share: finding other programs and asking them things."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from ..layout import WINDOWS
from ..process import LaunchError

_COLORS = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")


class WayError(LaunchError):
    """The server cannot run this way, in words the user can read."""


def arm() -> bool:
    """Says if this computer has an ARM processor, on which the server only runs through a translator."""
    return platform.machine().lower() in ("arm64", "aarch64")


def program(strName: str, *tupPlaces: str) -> str:
    """Where a program is, or nothing. Apps opened from a Mac's Dock are not told the usual places, so those are given."""
    if strFound := shutil.which(strName):
        return strFound
    for strPlace in tupPlaces:
        pthPlace = Path(os.path.expandvars(strPlace)).expanduser()
        if pthPlace.is_file():
            return str(pthPlace)
    return ""


def ask(
    lstCommand: Sequence[str],
    *,
    dblLimit: float = 20,
    dicMore: Mapping[str, str] | None = None,
    pthFolder: Path | None = None,
) -> tuple[int, str]:
    """Runs a short command. Returns its code and everything it said, without color codes."""
    try:
        objDone = subprocess.run(
            list(lstCommand),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=dblLimit,
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
            env={**os.environ, **dicMore} if dicMore else None,
            cwd=pthFolder,
            check=False,
        )
    except subprocess.TimeoutExpired as excError:
        raise WayError(f"{Path(lstCommand[0]).name} did not answer within {dblLimit:.0f} seconds.") from excError
    except OSError as excError:
        raise WayError(f"{Path(lstCommand[0]).name} could not be started: {excError.strerror or excError}.") from excError
    return objDone.returncode, _COLORS.sub("", objDone.stdout.decode("utf-8", "replace")).strip()


def last_line(strOutput: str) -> str:
    """The last thing a program said, short enough to show."""
    return next((strLine.strip()[:300] for strLine in reversed(strOutput.splitlines()) if strLine.strip()), "")
