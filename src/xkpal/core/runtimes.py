"""Microsoft's own parts that the Palworld server needs on Windows: finds out what is missing, and installs it.

They are never part of this app. Steam puts Microsoft's installers beside the server, and the newest one comes from
Microsoft itself. Before anything runs, Windows confirms that Microsoft made it.
"""

from __future__ import annotations

import contextlib
import os
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import administrator
from .download import DownloadError, download, fetch_bytes
from .layout import WINDOWS, ServerLayout
from .signer import signed_by
from .tasks import Task

Version = tuple[int, ...]

MAKER = "Microsoft Corporation"
# Windows writes this in front of the version inside every program.
_MARK = bytes.fromhex("bd04effe")
_READ = 1024 * 1024  # The version stands in the first part of the installer, so the rest stays where it is.
_LIMIT = 200 * 1024 * 1024
_LONGEST = 900


class RuntimeProblem(RuntimeError):
    """A part could not be installed, in words the user can read."""


@dataclass(frozen=True, slots=True)
class Runtime:
    """One part, with the files that show if it is here, and where its installer comes from."""

    strId: str
    strName: str
    tupFiles: tuple[str, ...]
    # Microsoft's installer, as Steam lays it beside the server.
    strBeside: str
    tupQuiet: tuple[str, ...]
    strPage: str
    # The newest installer. Empty when there will never be a newer one.
    strNewest: str = ""


VISUAL = Runtime(
    "visual",
    "Microsoft Visual C++",
    ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"),
    "_CommonRedist/vcredist/*/VC_redist.x64.exe",
    ("/install", "/quiet", "/norestart"),
    "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist",
    "https://aka.ms/vc14/vc_redist.x64.exe",
)
# The server runs without it. Only the program that Palworld starts after a crash asks for it.
DIRECTX = Runtime(
    "directx",
    "DirectX for older programs",
    ("xinput1_3.dll",),
    "_CommonRedist/DirectX/*/DXSETUP.exe",
    ("/silent",),
    "https://www.microsoft.com/en-us/download/details.aspx?id=8109",
)
ALL = (VISUAL, DIRECTX)


def _system() -> Path:
    """The folder where Windows keeps the parts that all programs share."""
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"


def said(tupVersion: Version) -> str:
    """A version the way people write it."""
    return ".".join(str(intPart) for intPart in tupVersion[:3])


def read_version(bytProgram: bytes) -> Version:
    """The version that stands inside a program, or nothing."""
    intAt = bytProgram.find(_MARK)
    if intAt < 0 or len(bytProgram) < intAt + 16:
        return ()
    intHigh, intLow = struct.unpack_from("<II", bytProgram, intAt + 8)
    return intHigh >> 16, intHigh & 0xFFFF, intLow >> 16


def version_of(pthProgram: Path) -> Version:
    """The version of a program on this computer, or nothing."""
    with contextlib.suppress(OSError), pthProgram.open("rb") as filProgram:
        return read_version(filProgram.read(_READ))
    return ()


def built_with(pthProgram: Path) -> Version:
    """The version of Microsoft's tools a program was made with. What it needs has to be at least as new."""
    with contextlib.suppress(OSError, struct.error), pthProgram.open("rb") as filProgram:
        bytHead = filProgram.read(4096)
        intAt = struct.unpack_from("<I", bytHead, 60)[0]
        if bytHead[:2] == b"MZ" and bytHead[intAt : intAt + 4] == b"PE\0\0":
            # Behind the mark and twenty bytes about the file comes a number for the kind, then the two we want.
            return tuple(struct.unpack_from("<BB", bytHead, intAt + 26))
    return ()


def version_here(objRuntime: Runtime = VISUAL) -> Version:
    """The version Windows has, or nothing when a file of it is missing."""
    lstFound = [version_of(_system() / strFile) for strFile in objRuntime.tupFiles]
    return min(lstFound) if all(lstFound) else ()


def missing(objRuntime: Runtime, objLayout: ServerLayout | None = None) -> bool:
    """Says if a part is not here, or is older than what this server was made with."""
    if not WINDOWS:
        return False
    tupHave = version_here(objRuntime)
    if not tupHave or objRuntime is not VISUAL or objLayout is None:
        return not tupHave
    tupNeed = built_with(objLayout.console_binary)
    # Other numbers belong to other tools, which say nothing about this part.
    return tupNeed[:1] == tupHave[:1] and tupNeed > tupHave[:2]


def newest(objRuntime: Runtime = VISUAL) -> Version:
    """The newest version Microsoft has. Only the beginning of the installer is read for it."""
    try:
        bytStart = fetch_bytes(objRuntime.strNewest, intLimit=_READ, dicHeaders={"Range": f"bytes=0-{_READ - 1}"})
    except DownloadError as excError:
        raise DownloadError(f"Microsoft could not be asked for {objRuntime.strName}. {excError}") from excError
    return read_version(bytStart)


def can_add() -> bool:
    """Says if this app may install something here, or may at least ask for it."""
    return administrator.all_rights() or administrator.may_ask()


def _installer(objRuntime: Runtime, objLayout: ServerLayout | None, pthWork: Path, objTask: Task) -> Path:
    """The installer beside the server when it is the newest one, otherwise the one from Microsoft."""
    lstBeside = sorted(objLayout.pthRoot.glob(objRuntime.strBeside), reverse=True)[:1] if objLayout else []
    if lstBeside and not objRuntime.strNewest:
        return lstBeside[0]
    if not objRuntime.strNewest:
        raise RuntimeProblem(f"The installer of {objRuntime.strName} is not beside the server. Repair the server first.")
    try:
        if lstBeside and version_of(lstBeside[0]) >= newest(objRuntime):
            return lstBeside[0]
        pthInstaller = pthWork / f"{objRuntime.strId}.exe"
        return download(objRuntime.strNewest, pthInstaller, objTask, intLimit=_LIMIT, strName=objRuntime.strName)
    except DownloadError as excError:
        # Without the internet the one that came with the server is still good enough for it.
        if lstBeside:
            return lstBeside[0]
        raise RuntimeProblem(str(excError)) from excError


def add(objRuntime: Runtime, objLayout: ServerLayout | None, pthWork: Path, objTask: Task) -> None:
    """Installs or updates one part. Windows asks the user first, unless this app may do everything already."""
    if not can_add():
        raise RuntimeProblem(
            f"Only an administrator can install {objRuntime.strName}. Microsoft has it here: {objRuntime.strPage}"
        )
    objTask.update(f"Getting {objRuntime.strName}")
    pthInstaller = _installer(objRuntime, objLayout, pthWork, objTask)
    try:
        if not signed_by(pthInstaller, MAKER):
            raise RuntimeProblem(f"The installer of {objRuntime.strName} is not from Microsoft, so it was not opened.")
        objTask.update(f"Installing {objRuntime.strName}", blnCanCancel=False)
        lstCommand = [str(pthInstaller), *objRuntime.tupQuiet]
        if administrator.all_rights():
            subprocess.run(lstCommand, timeout=_LONGEST, check=False)
        else:
            administrator.run_as_administrator(lstCommand)
    except administrator.NotAllowed as excError:
        raise RuntimeProblem(f"{objRuntime.strName} was not installed. {excError}") from excError
    except (OSError, subprocess.TimeoutExpired) as excError:
        raise RuntimeProblem(f"The installer of {objRuntime.strName} did not finish.") from excError
    finally:
        objTask.update("", blnCanCancel=True)
        if pthInstaller.parent == pthWork:
            with contextlib.suppress(OSError):
                pthInstaller.unlink()
    if missing(objRuntime, objLayout):
        raise RuntimeProblem(f"{objRuntime.strName} is not ready yet. Restart this computer, then try again.")
