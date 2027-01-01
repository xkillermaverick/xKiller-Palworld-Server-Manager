"""Lets the computer look after the server by itself, from the moment it starts until it is turned off.

A plan says what the service needs: how it is started, and which folders and ports it may use. Windows, Linux and a Mac
each put it in place in their own way. What was put in place is remembered, so that the app can say when it no longer fits.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from ... import APP_NAME
from .. import account, pieces
from ..files import from_row, read_json, to_row, write_json
from ..layout import LINUX, MAC, WINDOWS
from ..paths import AppPaths, appimage, default_data_folder, is_finished, is_portable, program_folder
from ..settings import AppSettings
from .deputy import FOLDER

if TYPE_CHECKING:
    from ..engine import Engine

logApp = logging.getLogger(__name__)

PLAN = "plan.json"
SHORT_NAME = "xkiller-palworld"
# These belong to the system. A service with rights there could change the computer itself.
_FORBIDDEN = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "SystemDrive", "USERPROFILE", "PUBLIC")


class ServiceError(RuntimeError):
    """The service could not be set up or removed, in words the user can read."""


@dataclass(slots=True)
class Plan:
    """What a service needs."""

    strName: str = ""
    strTitle: str = ""
    lstCommand: list[str] = field(default_factory=list)
    dicEnvironment: dict[str, str] = field(default_factory=dict)
    # Folders it may change files in, and folders it only has to read.
    lstWrite: list[str] = field(default_factory=list)
    lstRead: list[str] = field(default_factory=list)
    # The port of the own control panel, or 0.
    intPort: int = 0
    # Says if nothing that is started may ever get more rights. Containers and Wine need that sometimes.
    blnStrict: bool = False


@dataclass(frozen=True, slots=True)
class Status:
    """How it is with the service now."""

    blnSetUp: bool = False
    blnRunning: bool = False
    # Says if folders, ports or the app itself moved since it was set up.
    blnOld: bool = False
    # Why it cannot be used here, or nothing.
    strProblem: str = ""


class System(Protocol):
    """What each kind of computer has to be able to do."""

    def problem(self) -> str:
        """Why this computer cannot do it, or nothing."""

    def there(self, strName: str) -> bool:
        """Says if the service is set up."""

    def runs(self, strName: str) -> bool:
        """Says if the service runs now."""

    def turn_on(self, objPlan: Plan, pthNotes: Path) -> None:
        """Puts it in place and starts it."""

    def turn_off(self, objPlan: Plan, pthNotes: Path) -> None:
        """Stops it and removes everything that was put in place."""


def system() -> System:
    """The part that knows this kind of computer."""
    if WINDOWS:
        from .onwindows import WindowsServices

        return WindowsServices()
    if MAC:
        from .onmac import MacDaemons

        return MacDaemons()
    from .onlinux import UserUnits

    return UserUnits()


def name_of(objPaths: AppPaths) -> str:
    """What the system calls the service. Every server has its own, and so has every copy with its own settings folder."""
    strPlain = unicodedata.normalize("NFKD", objPaths.strProfile).encode("ascii", "ignore").decode().lower()
    strTail = re.sub(r"[^a-z0-9]+", "-", strPlain).strip("-")
    blnApart = is_portable() or bool(os.environ.get("XKPAL_DATA"))
    if blnApart or (objPaths.strProfile and strTail != objPaths.strProfile.lower()):
        strShort = hashlib.sha256(str(objPaths.pthRoot).encode()).hexdigest()[:6]
        strTail = f"{strTail}-{strShort}".strip("-")
    return f"{SHORT_NAME}-{strTail}" if strTail else SHORT_NAME


def make(objPaths: AppPaths, objSettings: AppSettings) -> Plan:
    """Works out what the service for these settings needs."""
    objServer = objSettings.objServer
    lstWrite = [str(default_data_folder()), str(objPaths.pthRoot)]
    if not objServer.strAddress.strip():
        lstWrite.append(objServer.strFolder)
    lstWrite += [objSettings.objBackup.strFolder, objServer.strSteamcmdFolder]
    blnSite = objSettings.dicFeatures.get("site", False)
    if blnSite:
        lstWrite.append(objSettings.objSite.strFolder)
    if objSettings.dicFeatures.get("websites", False):
        lstWrite += [objSite.strFolder for objSite in objSettings.objWebsites.lstSites if objSite.blnOn]
    if objSettings.dicFeatures.get("games", False):
        lstWrite += [objOwn.strFolder for objOwn in objSettings.objGames.lstServers]
    dicEnvironment = {"XKPAL_DATA": str(default_data_folder())}
    lstRead = [str(program_folder())]
    if not is_finished():
        lstRead.append(sys.base_prefix)
        pthHome = pieces.home()
        if pthHome is not None and pieces.can_replace_app():
            lstWrite.append(str(pthHome))
        elif pthHome is None:
            # Started by hand from the source, so the service has to be told where that is.
            dicEnvironment["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
            lstRead.append(sys.prefix)
    lstProfile = ["--profile", objPaths.strProfile] if objPaths.strProfile else []
    lstOwn = _tidy(lstWrite)
    return Plan(
        strName=name_of(objPaths),
        strTitle=f"{APP_NAME} ({objPaths.strProfile})" if objPaths.strProfile else APP_NAME,
        lstCommand=pieces.start_command("--service", *lstProfile),
        dicEnvironment=dicEnvironment,
        lstWrite=lstOwn,
        lstRead=[strFolder for strFolder in _tidy(lstRead) if strFolder not in lstOwn],
        intPort=objSettings.objSite.intPort if blnSite and objSettings.objSite.strReach != "here" else 0,
        # An AppImage opens itself like a disk, which needs more rights for a moment too.
        blnStrict=objServer.objWay.strWay == "direct" and not objServer.objWay.blnSandbox and appimage() is None,
    )


def _tidy(lstFolders: list[str]) -> list[str]:
    """Every folder once, without empty ones and without those inside another one."""
    lstKept: list[Path] = []
    for pthFolder in sorted({Path(strFolder.strip()).absolute() for strFolder in lstFolders if strFolder.strip()}):
        if not any(pthOther in pthFolder.parents for pthOther in lstKept):
            lstKept.append(pthFolder)
    return [str(pthFolder) for pthFolder in lstKept]


def _why_not(objPlan: Plan, objSettings: AppSettings) -> str:
    """Why these settings cannot be used by a service, or nothing."""
    objServer = objSettings.objServer
    if (WINDOWS or MAC) and objServer.objWay.strWay == "container" and not objServer.strAddress.strip():
        return "Docker Desktop and Podman only run while you are signed in here, so a service cannot use them."
    if not WINDOWS:
        return ""
    if not is_finished() and "WindowsApps" in sys.base_prefix:
        return "Python from the Microsoft Store only runs for the user who installed it. Use the finished app instead."
    return next(filter(None, map(_why_not_there, objPlan.lstWrite)), "")


def _why_not_there(strFolder: str) -> str:
    """Why a service of Windows may not get this folder, or nothing."""
    if strFolder.startswith("\\\\"):
        return f"This folder is on another computer, where a service has no access: {strFolder}"
    pthFolder = Path(os.path.normcase(strFolder))
    lstSystem = [Path(os.path.normcase(os.environ[strName])) for strName in _FORBIDDEN if os.environ.get(strName)]
    if pthFolder == Path(pthFolder.anchor) or any(pthFolder in (pthOther, *pthOther.parents) for pthOther in lstSystem):
        return f"This folder is too important to give to a service. Choose one inside it: {strFolder}"
    return ""


def check(objPlan: Plan) -> None:
    """Looks at a plan before an administrator carries it out. It came from a program without those rights."""
    if not re.fullmatch(rf"{SHORT_NAME}(-[a-z0-9-]+)?", objPlan.strName):
        raise ServiceError(f"This service does not belong to the app: {objPlan.strName}")
    if strProblem := next(filter(None, map(_why_not_there, objPlan.lstWrite)), ""):
        raise ServiceError(strProblem)


def _remembered(objPaths: AppPaths) -> Plan | None:
    """What was put in place the last time, or None."""
    varRow = read_json(objPaths.pthRoot / FOLDER / PLAN)
    with contextlib.suppress(TypeError, ValueError, KeyError):
        if isinstance(varRow, dict):
            return from_row(Plan, varRow)
    return None


def status(objPaths: AppPaths, objSettings: AppSettings) -> Status:
    """How it is with the service. This asks the system, so it may take a moment."""
    objSystem, objPlan = system(), make(objPaths, objSettings)
    if not objSystem.there(objPlan.strName):
        return Status(strProblem=objSystem.problem() or _why_not(objPlan, objSettings))
    return Status(
        blnSetUp=True,
        blnRunning=objSystem.runs(objPlan.strName),
        blnOld=_remembered(objPaths) != objPlan,
        strProblem=_why_not(objPlan, objSettings),
    )


def _check_server(objEngine: Engine) -> None:
    """On Windows a running server belongs to whoever started it, and nobody else can end it."""
    if WINDOWS and not objEngine.distant and objEngine.objProcess is not None and objEngine.objProcess.running():
        raise ServiceError("Stop the server first. Windows lets only the one who started a server end it.")


def turn_on(objEngine: Engine) -> None:
    """Sets the service up, or sets it up again when something moved. This app has to be the one that looks after the server."""
    objSystem, objPaths = system(), objEngine.objPaths
    objPlan = make(objPaths, objEngine.settings)
    if strProblem := objSystem.problem() or _why_not(objPlan, objEngine.settings):
        raise ServiceError(strProblem)
    blnFirst = not objSystem.there(objPlan.strName)
    if blnFirst:
        _check_server(objEngine)
    for strFolder in objPlan.lstWrite:
        Path(strFolder).mkdir(parents=True, exist_ok=True)
    pthNotes = objPaths.pthRoot / FOLDER
    pthNotes.mkdir(exist_ok=True)
    account.keep_for_service(objEngine, True)
    try:
        objSystem.turn_on(objPlan, pthNotes)
    except BaseException:
        if blnFirst:
            account.keep_for_service(objEngine, False)
        raise
    write_json(pthNotes / PLAN, to_row(objPlan))
    logApp.info("The service %s was set up", objPlan.strName)


def turn_off(objEngine: Engine) -> None:
    """Removes the service. The server stays where it is."""
    objPaths = objEngine.objPaths
    _check_server(objEngine)
    system().turn_off(_remembered(objPaths) or make(objPaths, objEngine.settings), objPaths.pthRoot / FOLDER)
    (objPaths.pthRoot / FOLDER / PLAN).unlink(missing_ok=True)
    account.keep_for_service(objEngine, False)
    logApp.info("The service was removed")


def is_linux_without_systemd() -> bool:
    """Says if this Linux starts its services in another way."""
    return LINUX and not Path("/run/systemd/system").is_dir()
