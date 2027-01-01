"""What every part of the build needs: names, places, and how a program is run or a file is fetched."""

from __future__ import annotations

import hashlib
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "src"))
OUT, WORK = HERE / "dist", HERE / "build"
NAME, BEFORE = "xKiller Outpost", "xKiller Palworld Server Manager"  # now, and until version 3.6
FILE = "xKiller-Outpost"
# The package with only the app itself. Every older version looks for this name when it updates itself, so it stays.
PACKAGE = "xKiller-Palworld-Manager"
IDENTITY = "com.xkillerclan.palworld"
VERSION = re.search(r'^__version__ = "(.+)"', (HERE / "src/xkpal/__init__.py").read_text(encoding="utf-8"), re.MULTILINE)[1]
WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
SYSTEM = "windows" if WINDOWS else "mac" if MAC else "linux"
ARM = platform.machine().lower() in ("arm64", "aarch64")
MACHINE = "arm64" if ARM else "intel" if MAC else "x64"

PORTABLE = (
    "This file makes the app keep its settings, backups and downloads in the folder \"data\" beside it.\n"
    "Delete this file to keep them among your user files instead.\n"
)  # fmt: skip


def run(*varWords: object, **dicMore) -> None:
    """Runs a program and stops when it fails."""
    print("+", *varWords, flush=True)
    subprocess.run([str(varWord) for varWord in varWords], check=True, **dicMore)


def fingerprint(pthFile: Path) -> str:
    """The SHA-256 of a file."""
    with pthFile.open("rb") as filData:
        return hashlib.file_digest(filData, "sha256").hexdigest()


def fetch(strAddress: str, strPrint: str) -> Path:
    """Downloads a file once, and refuses it when it is not the one its makers published."""
    pthFile = WORK / "downloads" / strAddress.rpartition("/")[2].replace("%2B", "+")
    if not pthFile.is_file():
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        print("Downloading", strAddress, flush=True)
        with urllib.request.urlopen(strAddress, timeout=120) as filFrom, pthFile.open("wb") as filTo:
            shutil.copyfileobj(filFrom, filTo)
    if fingerprint(pthFile) != strPrint:
        pthFile.unlink()
        raise SystemExit(f"{pthFile.name} is not what its makers published.")
    return pthFile
