"""A second server that nobody sees: the same files, world and mods, but other ports and another password.

It lives in a folder inside the server's own one, so it is on the same disk. File systems that can share the content of
two equal files make the copy at once and without using space.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import shutil
import socket
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import psutil

from .. import backup, ini, versions, ways
from ..guard import Guard
from ..layout import COPY_FOLDER, WINDOWS, ServerLayout
from ..power import clone_file
from ..process import split_arguments
from ..rest import RestClient, RestError
from ..worldconfig import WorldConfig, make_password

if TYPE_CHECKING:
    from ..backup import Backup
    from ..rest import Metrics, ServerInfo
    from ..settings import ServerSettings
    from ..tasks import Task

_STEP = 8 * 1024**2
# What a copy does not need, seen from the server's folder. The world comes from a fresh backup instead.
_LEAVE_OUT = (
    versions.FOLDER,
    COPY_FOLDER,
    "steamapps/downloading",
    "steamapps/temp",
    "Pal/Saved/SaveGames",
    "Pal/Saved/Logs",
)
_LEAVE_OUT += ("Pal/Saved/Crashes",)
# Start options that would make the copy visible or put it in the way of the real server.
_NOT_THESE = ("-port", "-queryport", "-publicport", "-publicip", "-publiclobby", "-rconport", "epicapp")


class TrialError(RuntimeError):
    """The test could not take place. That says nothing about the new version."""

    pass


def _port(objKind: socket.SocketKind) -> int:
    """A port that is free now."""
    with socket.socket(socket.AF_INET, objKind) as sckProbe:
        sckProbe.bind(("127.0.0.1", 0))
        return sckProbe.getsockname()[1]


def _place(objReal: ServerLayout) -> Path:
    """Where the copy is."""
    return objReal.pthRoot / COPY_FOLDER


def clear(objReal: ServerLayout) -> None:
    """Ends and deletes a copy that is still there, for example because the computer went off."""
    pthCopy = _place(objReal)
    if not pthCopy.is_dir():
        return
    for prcOne in psutil.process_iter(["exe"]):
        with contextlib.suppress(psutil.Error, OSError):
            if prcOne.info["exe"] and Path(prcOne.info["exe"]).is_relative_to(pthCopy.resolve()):
                prcOne.kill()
                prcOne.wait(10)
    # Windows keeps a program's file for a moment after it has ended.
    for _ in range(20):
        shutil.rmtree(pthCopy, ignore_errors=True)
        if not pthCopy.exists():
            return
        time.sleep(0.5)


class Double:
    """The copy of one server."""

    def __init__(self, objReal: ServerLayout, objSettings: ServerSettings, pthData: Path, pthLogs: Path) -> None:
        """Only gets ready. Nothing is copied yet."""
        # A container with a name of its own belongs to the real server.
        objWay = dataclasses.replace(objSettings.objWay, strContainer="")
        self.objReal, self.objWay = objReal, objWay
        self.objLayout = ServerLayout(_place(objReal), objReal.blnWindows)
        self.objProcess = ways.make(self.objLayout, objWay, pthData, pthLogs / COPY_FOLDER)
        self._strPassword = make_password()
        self._intPort, self._intRest = _port(socket.SOCK_DGRAM), _port(socket.SOCK_STREAM)
        self._objLaunch = dataclasses.replace(
            objSettings.objLaunch,
            intPort=self._intPort,
            blnCommunity=False,
            blnShowConsole=False,
            strPriority="normal",
            strExtra=" ".join(
                f'"{strWord}"' if " " in strWord else strWord
                for strWord in split_arguments(objSettings.objLaunch.strExtra)
                if not strWord.lower().startswith(_NOT_THESE)
            ),
        )
        self.objGuard = Guard(self.objLayout, self.objLayout.pthRoot / "no-waiting-paldefender.json")

    # Making and ending it

    def _files(self) -> Iterator[Path]:
        """Everything to copy, seen from the server's folder."""
        pthRoot = self.objReal.pthRoot
        setOut = {strPart.lower() for strPart in _LEAVE_OUT}
        for strFolder, lstFolders, lstFiles in os.walk(pthRoot):
            pthFolder = Path(strFolder).relative_to(pthRoot)
            lstFolders[:] = [strName for strName in lstFolders if (pthFolder / strName).as_posix().lower() not in setOut]
            # Backups can be in here as well, and they are the largest files of all.
            yield from (pthFolder / strName for strName in lstFiles if not strName.lower().startswith("palworld-20"))

    def make(self, objTask: Task) -> None:
        """Copies the server's files."""
        clear(self.objReal)
        lstFiles = [pthFile for pthFile in self._files() if (self.objReal.pthRoot / pthFile).is_file()]
        intTotal = sum((self.objReal.pthRoot / pthFile).stat().st_size for pthFile in lstFiles)
        # The new version needs about as much again while Steam puts it in place.
        if shutil.disk_usage(self.objReal.pthRoot).free < intTotal * 2 + 1024**3:
            raise TrialError("There is not enough free space for a copy of the server.")
        intDone = 0
        for pthFile in lstFiles:
            objTask.check()
            pthFrom, pthTo = self.objReal.pthRoot / pthFile, self.objLayout.pthRoot / pthFile
            pthTo.parent.mkdir(parents=True, exist_ok=True)
            try:
                intDone = self._copy(pthFrom, pthTo, objTask, intDone, intTotal)
            except FileNotFoundError:
                continue  # A log or a temporary file that is gone by now.

    def _copy(self, pthFrom: Path, pthTo: Path, objTask: Task, intDone: int, intTotal: int) -> int:
        """Copies one file and says how far everything is."""
        if clone_file(pthFrom, pthTo):
            return intDone + pthTo.stat().st_size
        with pthFrom.open("rb") as filFrom, pthTo.open("wb") as filTo:
            while bytPiece := filFrom.read(_STEP):
                objTask.check()
                filTo.write(bytPiece)
                intDone += len(bytPiece)
                objTask.update("Copying the server", min(100.0, intDone * 100 / max(1, intTotal)))
        shutil.copystat(pthFrom, pthTo)
        return intDone

    def remove(self) -> None:
        """Ends the copy and deletes it."""
        with contextlib.suppress(Exception):
            if self.objProcess.running():
                self.objProcess.kill()
                self.objProcess.wait_gone(20)
            self.objProcess.close()
        if self.objWay.blnSandbox:
            with contextlib.suppress(OSError):
                ways.leave_sandbox(self.objLayout.pthRoot)
        clear(self.objReal)

    # Running it

    def put_world(self, objWorld: Backup, objTask: Task) -> None:
        """Gives it the world of the backup, as if it had never run, and settings that keep it out of sight."""
        shutil.rmtree(self.objLayout.worlds, ignore_errors=True)
        strWorldId = backup.restore(self.objLayout, objWorld.pthLocation, objTask)
        # Settings inside the world would win over the ones written here.
        (self.objLayout.worlds / strWorldId / "WorldOption.sav").unlink(missing_ok=True)
        objConfig = WorldConfig(self.objLayout, self.objLayout.pthRoot / "no-waiting-settings.json")
        objConfig.write(
            {
                "RESTAPIEnabled": "True",
                "RESTAPIPort": str(self._intRest),
                "RCONEnabled": "False",
                "AdminPassword": ini.quote(self._strPassword),
                "ServerPassword": ini.quote(self._strPassword),
                "PublicPort": str(self._intPort),
                "ServerName": ini.quote("Test run"),
            }
        )
        if self.objGuard.installed:
            self.objGuard.move_line(_port(socket.SOCK_STREAM))

    def client(self) -> RestClient:
        """The control connection."""
        return RestClient(self._intRest, self._strPassword)

    def start(self, objTask: Task) -> None:
        """Starts it with less right to the processor than the real server."""
        if strProblem := self.objProcess.problem():
            raise TrialError(strProblem)
        self.objProcess.get_ready(objTask)
        self.objProcess.tupInnerPorts = (self._intRest,)
        self.objProcess.start(self._objLaunch, dicEnvironment=self.objGuard.environment())

    def step_back(self) -> None:
        """Lets the real server go first when both want the processor."""
        prcServer = self.objProcess.find()
        if prcServer is not None:
            with contextlib.suppress(psutil.Error, OSError):
                prcServer.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if WINDOWS else 10)

    def answer(self) -> tuple[ServerInfo, Metrics] | None:
        """What it says about itself, or nothing while it is not ready."""
        with contextlib.suppress(RestError):
            objClient = self.client()
            return objClient.info(), objClient.metrics()
        return None

    def stop(self, objTask: Task) -> bool:
        """Lets it save and close. Says if it did."""
        objTask.update("Closing the copy")
        with contextlib.suppress(RestError):
            self.client().save()
            self.client().shutdown(1)
            if self.objProcess.wait_gone(60):
                return True
        self.objProcess.kill()
        self.objProcess.wait_gone(20)
        return False
