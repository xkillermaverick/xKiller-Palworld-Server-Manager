"""The service on Windows: a real one, which runs as an account of its own with hardly any rights.

Setting it up needs an administrator. One small job does that after Windows has asked, and nothing else does. The
service itself can only use the folders that were given to it, and it cannot do anything to the computer.
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import hashlib
import json
import logging
import re
import subprocess
import sys
import threading
import time
from ctypes import POINTER, Structure, byref, c_uint32, c_void_p, c_wchar_p
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil

from ..administrator import NotAllowed, run_as_administrator
from ..files import from_row, read_json, to_row, write_json
from ..layout import of_windows
from ..paths import helper_command
from ..ways.base import WayError, ask, last_line
from .plan import Plan, ServiceError, check

if TYPE_CHECKING:
    from .runner import Runner

logApp = logging.getLogger(__name__)

ANSWER, SETUP = "setup.json", "--service-setup"
_ABOUT = "Looks after a Palworld server, also when nobody is signed in. Turn it off in the app's settings."
_KEY = r"SYSTEM\CurrentControlSet\Services"
# What the account may do on the computer. Without the first one it could not reach folders inside closed ones.
_PRIVILEGES = "SeChangeNotifyPrivilege/SeIncreaseWorkingSetPrivilege"
_SHUTDOWN_LIMIT = 150_000
# Windows' own rules for a service, and one more: the user who set it up may start and stop it.
_RULES = (
    "D:(A;;CCLCSWRPWPDTLOCRRC;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWLOCRRC;;;IU)(A;;CCLCSWLOCRRC;;;SU)"
    "(A;;CCLCSWRPWPDTLOCRRC;;;{user})"
)
_NOT_THERE, _ALREADY_STOPPED, _GOING, _STARTED = 1060, 1062, 1072, 1056


def sid_of(strName: str) -> str:
    """The number of a service's own account. Windows makes it from the name, so it is known before the service exists."""
    bytHash = hashlib.sha1(strName.upper().encode("utf-16-le"), usedforsecurity=False).digest()
    return "S-1-5-80-" + "-".join(
        str(int.from_bytes(bytHash[intAt : intAt + 4], "little")) for intAt in range(0, len(bytHash), 4)
    )


def _own_sid() -> str:
    """The number of the user who runs this app."""
    _, strOutput = ask([of_windows("whoami.exe"), "/user", "/fo", "csv", "/nh"])
    objFound = re.search(r"S-1-[0-9-]+", strOutput)
    if objFound is None:
        raise ServiceError("Windows did not say who is signed in.")
    return objFound.group()


class WindowsServices:
    """Services of Windows. It asks for permission when one is added or removed."""

    def problem(self) -> str:
        """Every Windows can do it."""
        return ""

    def _state(self, strName: str) -> str:
        """What Windows says about the service, or nothing when there is none."""
        try:
            return str(psutil.win_service_get(strName).status())  # type: ignore[attr-defined]
        except (psutil.Error, OSError):
            return ""

    def there(self, strName: str) -> bool:
        """Says if the service is set up."""
        return bool(self._state(strName))

    def runs(self, strName: str) -> bool:
        """Says if the service runs now."""
        return self._state(strName) == "running"

    def turn_on(self, objPlan: Plan, pthNotes: Path) -> None:
        """Puts it in place and starts it."""
        self._as_administrator("on", objPlan, pthNotes)

    def turn_off(self, objPlan: Plan, pthNotes: Path) -> None:
        """Stops it and removes it."""
        self._as_administrator("off", objPlan, pthNotes)

    def _as_administrator(self, strWhat: str, objPlan: Plan, pthNotes: Path) -> None:
        """Starts the small job that does it, and waits. Windows asks the user first."""
        pthAnswer = pthNotes / ANSWER
        pthAnswer.unlink(missing_ok=True)
        dicJob = {"do": strWhat, "plan": to_row(objPlan), "user": _own_sid(), "answer": str(pthAnswer)}
        strJob = base64.urlsafe_b64encode(json.dumps(dicJob).encode()).decode("ascii")
        try:
            run_as_administrator(helper_command(SETUP, strJob))
        except NotAllowed as excError:
            raise ServiceError(str(excError)) from excError
        varAnswer = read_json(pthAnswer)
        pthAnswer.unlink(missing_ok=True)
        if not isinstance(varAnswer, dict):
            raise ServiceError("Setting up the service ended without an answer.")
        if strProblem := str(varAnswer.get("problem") or ""):
            raise ServiceError(strProblem)


# The small job that runs as administrator


def set_up(strJob: str) -> int:
    """Does what the app asked for, and leaves an answer for it."""
    dicJob = json.loads(base64.urlsafe_b64decode(strJob))
    pthAnswer = Path(dicJob["answer"])
    # Nothing else may be overwritten with the rights that this has.
    if pthAnswer.name != ANSWER or pthAnswer.is_symlink() or pthAnswer.exists():
        return 1
    strProblem = ""
    try:
        objPlan = from_row(Plan, dicJob["plan"])
        check(objPlan)
        (_install if dicJob["do"] == "on" else _remove)(objPlan, str(dicJob["user"]))
    except (RuntimeError, OSError, subprocess.SubprocessError) as excError:
        strProblem = str(excError)
    write_json(pthAnswer, {"problem": strProblem})
    # The answer has to be readable by the user, who may not be the administrator that agreed.
    _icacls(str(pthAnswer), "/grant", f"*{dicJob['user']}:F")
    return 1 if strProblem else 0


def _sc(*tupWords: str, setFine: frozenset[int] = frozenset()) -> int:
    """Asks Windows to change a service."""
    intCode, strOutput = ask([of_windows("sc.exe"), *tupWords], dblLimit=60)
    if intCode and intCode not in setFine:
        raise ServiceError(f"Windows did not accept the service ({tupWords[0]}, {intCode}): {last_line(strOutput)}")
    return intCode


def _icacls(strPlace: str, *tupWords: str) -> str:
    """Changes who may use a folder. Gives what went wrong, or nothing."""
    try:
        intCode, strOutput = ask([of_windows("icacls.exe"), strPlace, *tupWords, "/C", "/Q"], dblLimit=600)
    except WayError as excError:
        return str(excError)
    return last_line(strOutput) if intCode else ""


def _stop(strName: str) -> None:
    """Stops the service and waits until its program is gone."""
    if _sc("stop", strName, setFine=frozenset((_NOT_THERE, _ALREADY_STOPPED, _GOING))) == _NOT_THERE:
        return
    dblEnd = time.monotonic() + 60
    while time.monotonic() < dblEnd:
        try:
            if psutil.win_service_get(strName).status() == "stopped":  # type: ignore[attr-defined]
                return
        except (psutil.Error, OSError):
            return
        time.sleep(0.5)
    raise ServiceError("The service does not stop.")


def _install(objPlan: Plan, strUser: str) -> None:
    """Adds the service, or changes the one that is there, and starts it."""
    strName, strSid = objPlan.strName, sid_of(objPlan.strName)
    _stop(strName)
    blnThere = _sc("query", strName, setFine=frozenset((_NOT_THERE,))) != _NOT_THERE
    lstDetails = [
        "binPath=",
        subprocess.list2cmdline(objPlan.lstCommand),
        "start=",
        "auto",
        "DisplayName=",
        objPlan.strTitle,
    ]
    _sc("config" if blnThere else "create", strName, *lstDetails, "obj=", f"NT SERVICE\\{strName}")
    _sc("description", strName, _ABOUT)
    # After a crash it starts again, and it also does when it ends to make room for a newer version of itself.
    _sc("failure", strName, "reset=", "3600", "actions=", "restart/2000/restart/10000/restart/60000")
    _sc("failureflag", strName, "1")
    _sc("privs", strName, _PRIVILEGES)
    _sc("sdset", strName, _RULES.format(user=strUser))
    _write_registry(objPlan)
    for lstFolders, strRight in ((objPlan.lstWrite, "F"), (objPlan.lstRead, "RX")):
        for strFolder in lstFolders:
            # What the service makes has to stay the user's too.
            lstUser = [f"*{strUser}:(OI)(CI)F"] if strRight == "F" else []
            strProblem = _icacls(strFolder, "/grant", f"*{strSid}:(OI)(CI){strRight}", *lstUser, "/T")
            if strProblem:
                logApp.warning("Not everything in %s could be given to the service: %s", strFolder, strProblem)
    _firewall(objPlan)
    _sc("start", strName, setFine=frozenset((_STARTED,)))


def _write_registry(objPlan: Plan) -> None:
    """Two things that Windows' own program for services cannot set."""
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{_KEY}\\{objPlan.strName}", 0, winreg.KEY_SET_VALUE) as objKey:
        lstPairs = [f"{strName}={strValue}" for strName, strValue in objPlan.dicEnvironment.items()]
        winreg.SetValueEx(objKey, "Environment", 0, winreg.REG_MULTI_SZ, lstPairs)
        # How long Windows waits for it when the computer shuts down. The world has to be saved in that time.
        winreg.SetValueEx(objKey, "PreshutdownTimeout", 0, winreg.REG_DWORD, _SHUTDOWN_LIMIT)


def _firewall(objPlan: Plan) -> None:
    """Lets visitors in to the control panel. Nobody can answer the question that Windows usually shows for that."""
    strRule = f"name={objPlan.strTitle} (control site)"
    ask([of_windows("netsh.exe"), "advfirewall", "firewall", "delete", "rule", strRule])
    if objPlan.intPort:
        lstRule = [strRule, "dir=in", "action=allow", "protocol=TCP", f"localport={objPlan.intPort}"]
        ask([of_windows("netsh.exe"), "advfirewall", "firewall", "add", "rule", *lstRule])


def _remove(objPlan: Plan, _strUser: str) -> None:
    """Takes everything away again that _install put in place."""
    _stop(objPlan.strName)
    _sc("delete", objPlan.strName, setFine=frozenset((_NOT_THERE, _GOING)))
    for strFolder in (*objPlan.lstWrite, *objPlan.lstRead):
        _icacls(strFolder, "/remove", f"*{sid_of(objPlan.strName)}", "/T")
    objPlan.intPort = 0
    _firewall(objPlan)


# Running as a service

_STOPPED, _START_PENDING, _STOP_PENDING, _RUNNING = 1, 2, 3, 4
_ACCEPTS_STOP, _ACCEPTS_PRESHUTDOWN = 0x1, 0x100
_STOP, _INTERROGATE, _PRESHUTDOWN = 0x1, 0x4, 0xF
_OWN_CODE, _UNKNOWN_ORDER = 1066, 120


class _Report(Structure):
    """How a service tells Windows what it does."""

    _fields_ = (
        ("intKind", c_uint32),
        ("intState", c_uint32),
        ("intAccepts", c_uint32),
        ("intCode", c_uint32),
        ("intOwnCode", c_uint32),
        ("intStep", c_uint32),
        ("intWait", c_uint32),
    )


class _Talk:
    """The conversation between Windows and this service."""

    def __init__(self, objAdvapi32: Any, objRunner: Runner) -> None:
        """Knows who does the work."""
        self._objAdvapi32, self._objRunner = objAdvapi32, objRunner
        self._ptrStatus: int | None = None
        self._objReport = _Report(intKind=0x10, intState=_START_PENDING)
        self._lckGuard = threading.Lock()
        self._evtOver = threading.Event()
        self.intCode = 0

    def open(self, varHandler: object) -> None:
        """Tells Windows which function takes its orders."""
        self._ptrStatus = self._objAdvapi32.RegisterServiceCtrlHandlerExW("", varHandler, None)

    def tell(self, intState: int, intCode: int = 0) -> None:
        """Tells Windows what this service does now."""
        with self._lckGuard:
            objReport = self._objReport
            objReport.intState = intState
            objReport.intAccepts = _ACCEPTS_STOP | _ACCEPTS_PRESHUTDOWN if intState == _RUNNING else 0
            blnBusy = intState in (_START_PENDING, _STOP_PENDING)
            objReport.intStep = objReport.intStep + 1 if blnBusy else 0
            objReport.intWait = 10_000 if blnBusy else 0
            objReport.intCode, objReport.intOwnCode = (_OWN_CODE, intCode) if intCode else (0, 0)
            self._objAdvapi32.SetServiceStatus(self._ptrStatus, byref(objReport))

    def order(self, intOrder: int, *_tupMore: object) -> int:
        """Does what Windows wants. It has to be answered at once, so the work itself is done elsewhere."""
        if intOrder in (_STOP, _PRESHUTDOWN):
            self.tell(_STOP_PENDING)
            self._objRunner.end(blnShutdown=intOrder == _PRESHUTDOWN)
            threading.Thread(target=self._keep_telling, name="service-end", daemon=True).start()
            return 0
        return 0 if intOrder == _INTERROGATE else _UNKNOWN_ORDER

    def _keep_telling(self) -> None:
        """Windows gives up on a service that is silent for too long while it ends."""
        while not self._evtOver.wait(3):
            self.tell(_STOP_PENDING)

    def work(self) -> None:
        """Looks after the server until the end."""
        self.tell(_RUNNING)
        intCode = 1
        try:
            intCode = self._objRunner.run()
        except Exception:
            logApp.critical("The service failed", exc_info=True)
        finally:
            self._evtOver.set()
            self.intCode = intCode
            self.tell(_STOPPED, intCode)


def serve(objRunner: Runner) -> int:
    """Runs as a service. Windows starts the work in a thread of its own, and this one waits for it."""
    if sys.platform != "win32":
        raise ServiceError("Only Windows can do this.")
    objAdvapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    typMain = ctypes.WINFUNCTYPE(None, c_uint32, POINTER(c_wchar_p))
    typHandler = ctypes.WINFUNCTYPE(c_uint32, c_uint32, c_uint32, c_void_p, c_void_p)

    class Entry(Structure):
        """One line of the list of services in this program."""

        _fields_ = (("strName", c_wchar_p), ("fncMain", typMain))

    objAdvapi32.RegisterServiceCtrlHandlerExW.argtypes = (c_wchar_p, typHandler, c_void_p)
    objAdvapi32.RegisterServiceCtrlHandlerExW.restype = c_void_p
    objAdvapi32.SetServiceStatus.argtypes = (c_void_p, POINTER(_Report))
    objTalk = _Talk(objAdvapi32, objRunner)
    fncHandler = typHandler(objTalk.order)

    def begin(_intCount: int, _ptrWords: object) -> None:
        """Windows calls this when the service may start."""
        objTalk.open(fncHandler)
        objTalk.work()

    fncMain = typMain(begin)
    # An empty line ends the list.
    lstEntries = (Entry * 2)(Entry("", fncMain), Entry(None, typMain()))
    if not objAdvapi32.StartServiceCtrlDispatcherW(lstEntries):
        strWords = ctypes.FormatError(ctypes.get_last_error()).strip()
        logApp.error("This was not started by Windows as a service: %s", strWords)
        with contextlib.suppress(AttributeError):
            print("Use --no-window to run the app in a terminal.", file=sys.stderr)
        return 1
    return objTalk.intCode
