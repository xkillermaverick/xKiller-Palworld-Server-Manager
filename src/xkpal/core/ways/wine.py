"""Runs the server for Windows on Linux or a Mac, with Wine or with the Proton that Steam uses.

Everything Wine needs is kept in a folder of this app, so a Wine the user has set up for other things stays as it is.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil

from ..layout import MAC, WINDOWS, ServerLayout
from ..process import ServerProcess
from ..settings import WaySettings
from ..tasks import Task
from .base import WayError, ask, last_line, program

_WINE_PLACES = (
    "/opt/wine-stable/bin/wine",
    "/opt/wine-staging/bin/wine",
    "/opt/homebrew/bin/wine",
    "/usr/local/bin/wine",
    "/Applications/Wine Stable.app/Contents/Resources/wine/bin/wine",
    "/Applications/Wine Staging.app/Contents/Resources/wine/bin/wine",
    "/Applications/Whisky.app/Contents/Resources/Libraries/Wine/bin/wine64",
)
_STEAM_PLACES = (
    "~/.steam/root",
    "~/.local/share/Steam",
    "~/.var/app/com.valvesoftware.Steam/data/Steam",
    "/usr/share/steam",
)
_DRIVE = re.compile(r"^([a-zA-Z]):[\\/]")
# Mods for Windows come as a changed copy of one of these files, which Wine would otherwise not look at.
_OVERRIDES = "mscoree,mshtml=d;dwmapi,d3d9,winmm,version,dsound=n,b"
_READY = "ready.txt"


@dataclass(frozen=True, slots=True)
class Wine:
    """One Wine or Proton on this computer."""

    strProgram: str
    strTitle: str


def find_wines() -> list[Wine]:
    """Every Wine and Proton that is found, the newest Proton first among the Protons."""
    if WINDOWS:
        return []
    lstFound: list[Wine] = []
    if strWine := program("wine", *_WINE_PLACES) or program("wine64"):
        lstFound.append(Wine(strWine, "Wine"))
    setSeen: set[Path] = set()
    for strPlace in _STEAM_PLACES:
        pthSteam = Path(strPlace).expanduser()
        lstFolders = [*pthSteam.glob("steamapps/common/Proton*"), *pthSteam.glob("compatibilitytools.d/*")]
        for pthFolder in sorted(lstFolders, reverse=True):
            for strInside in ("files/bin/wine", "files/bin/wine64", "dist/bin/wine", "dist/bin/wine64"):
                pthWine = pthFolder / strInside
                if pthWine.is_file() and pthFolder.resolve() not in setSeen:
                    setSeen.add(pthFolder.resolve())
                    lstFound.append(Wine(str(pthWine), pthFolder.name))
    return lstFound


def find_wine(strWanted: str = "") -> str:
    """The one the user chose, or the first one that is here."""
    if strWanted:
        return strWanted if Path(strWanted).is_file() else ""
    lstFound = find_wines()
    return lstFound[0].strProgram if lstFound else ""


class WineServer(ServerProcess):
    """The server for Windows, started by Wine."""

    dblPatience = 60.0

    def __init__(self, objLayout: ServerLayout, pthLogFolder: Path, objWay: WaySettings, pthData: Path) -> None:
        """Uses the chosen Wine and a drive C of its own."""
        super().__init__(objLayout, pthLogFolder)
        self.strWine = find_wine(objWay.strWine.strip())
        self.pthPrefix = pthData / "wine"

    def problem(self) -> str:
        """Why Wine cannot run the server here, or nothing."""
        if not self.strWine:
            return "Wine is not on this computer yet. Server setup, How it runs can install it."
        return ""

    def environment(self) -> dict[str, str]:
        """What Wine is told: where its folder is, and to keep quiet."""
        return {
            "WINEPREFIX": str(self.pthPrefix),
            "WINEARCH": "win64",
            "WINEDEBUG": "-all",
            "WINEDLLOVERRIDES": _OVERRIDES,
        }

    def get_ready(self, objTask: Task) -> None:
        """Lets Wine make its folder, and again after Wine itself was updated."""
        _, strVersion = ask([self.strWine, "--version"], dicMore=self.environment(), dblLimit=60)
        pthNote = self.pthPrefix / _READY
        strNow = f"{self.strWine} {last_line(strVersion)}"
        with contextlib.suppress(OSError):
            if pthNote.read_text(encoding="utf-8") == strNow:
                return
        objTask.update("Getting Wine ready, which takes a minute the first time")
        self.pthPrefix.mkdir(parents=True, exist_ok=True)
        # Without a screen Wine still works, but its first start must not wait for a window.
        dicQuiet = {**self.environment(), "WINEDLLOVERRIDES": f"{_OVERRIDES};winemenubuilder.exe=d"}
        strBoot = "--init" if not (self.pthPrefix / "system.reg").is_file() else "--update"
        intCode, strOutput = ask([self.strWine, "wineboot", strBoot], dicMore=dicQuiet, dblLimit=300)
        if intCode or not (self.pthPrefix / "drive_c").is_dir():
            raise WayError(f"Wine could not get ready: {last_line(strOutput) or f'exit code {intCode}'}")
        self._wait_for_wine()
        self._add_runtime(objTask)
        pthNote.write_text(strNow, encoding="utf-8")

    def _add_runtime(self, objTask: Task) -> None:
        """Installs Microsoft's runtime when the server brings it along. Wine has its own, so this may fail."""
        for pthSetup in sorted(self.objLayout.pthRoot.glob("_CommonRedist/vcredist/*/VC_redist.x64.exe"), reverse=True)[:1]:
            objTask.update("Installing Microsoft's runtime for Wine")
            with contextlib.suppress(WayError):
                lstCommand = [self.strWine, str(pthSetup), "/install", "/quiet", "/norestart"]
                ask(lstCommand, dicMore=self.environment(), dblLimit=300)
                self._wait_for_wine()

    def _wait_for_wine(self) -> None:
        """Waits until Wine has written everything down. Its helper that all programs share knows when that is."""
        pthBeside = Path(self.strWine).resolve().with_name("wineserver")
        strHelper = str(pthBeside) if pthBeside.is_file() else shutil.which("wineserver")
        if strHelper:
            with contextlib.suppress(WayError):
                ask([strHelper, "-w"], dicMore=self.environment(), dblLimit=60)

    def _arrange(self, lstCommand: list[str], dicExtra: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """Puts Wine in front of the command."""
        return [self.strWine, *lstCommand], {**dicExtra, **self.environment()}

    def _program_of(self, prcServer: psutil.Process) -> str:
        """Wine shows itself as the program, so the server is known by what it was started with."""
        strProgram = prcServer.cmdline()[0]
        if mchDrive := _DRIVE.match(strProgram):
            strRest = strProgram[mchDrive.end() :].replace("\\", "/")
            # Drive Z is this computer's own disk in every Wine.
            pthDrive = self.pthPrefix / "dosdevices" / f"{mchDrive[1].lower()}:"
            pthRoot = Path("/") if mchDrive[1].lower() == "z" else pthDrive
            strProgram = str(pthRoot / strRest)
        return os.path.normcase(os.path.realpath(strProgram))

    def kill(self) -> None:
        """Ends the server and what Wine started for it."""
        super().kill()
        with contextlib.suppress(WayError):
            ask([self.strWine, "wineboot", "--kill"], dicMore=self.environment(), dblLimit=30)

    def run_beside(self, pthProgram: Path) -> None:
        """Opens a program for Windows with the same Wine."""
        if pthProgram.suffix.lower() != ".exe":
            super().run_beside(pthProgram)
            return
        lstCommand = [self.strWine, str(pthProgram)]
        try:
            subprocess.run(
                lstCommand,
                cwd=pthProgram.parent,
                stdin=subprocess.DEVNULL,
                env={**os.environ, **self.environment()},
                check=False,
            )
        except OSError as excError:
            raise WayError(f"{pthProgram.stem} could not be opened: {excError.strerror or excError}") from excError


def why_not() -> str:
    """What to know about Wine on this computer."""
    if MAC:
        return "On a Mac with an Apple processor, Wine also needs Rosetta. A container is easier there."
    return ""
