"""The service without a window: turning it on and off in a terminal, and taking it away before the app itself goes."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..layout import WINDOWS
from ..paths import AppPaths, profiles
from ..settings import SettingsStore
from . import plan
from .deputy import FOLDER, Deputy, alive
from .plan import PLAN, ServiceError, Status
from .turn import Turn

if TYPE_CHECKING:
    from ..engine import Engine

Say = Callable[[str], None]

# How long a server may take to save its world and close.
_CLOSING = 240.0


def from_terminal(objPaths: AppPaths, strWanted: str, fncSay: Say = print) -> int:
    """Does it without a window. Gives the code to end the program with."""
    objPaths.ensure()
    if strWanted == "show":
        # The settings are only read here, so whoever looks after the server is not disturbed.
        fncSay(_in_words(objPaths, plan.status(objPaths, SettingsStore(objPaths.settings).objValue)))
        return 0
    return _change(objPaths, plan.turn_on if strWanted == "on" else plan.turn_off, fncSay)


def forget(fncSay: Say = print) -> int:
    """Takes away the service of every server on this computer. The uninstaller asks for it, because the app goes too."""
    intCode = 0
    for strProfile in ("", *profiles()):
        objPaths = AppPaths.default(strProfile)
        if (objPaths.pthRoot / FOLDER / PLAN).is_file():
            intCode |= _change(objPaths, _end_and_turn_off, fncSay)
    return intCode


def _change(objPaths: AppPaths, fncWork: Callable[[Engine], None], fncSay: Say) -> int:
    """Waits until the service makes room, does the work, and says how it is then."""
    from ..engine import Engine

    objTurn = Turn(objPaths.pthRoot)
    if not objTurn.take():
        if not alive(objPaths.pthRoot).fresh:
            fncSay("The app is open. Close it first, or use the switch in its settings.")
            return 1
        fncSay("The service finishes what it is doing.")

    def ask_again() -> bool:
        """Renews the wish, so that the service sees that somebody still waits."""
        objTurn.wish()
        return True

    try:
        if not objTurn.take(60, ask_again):
            fncSay("The service is still busy. Try again in a few minutes.")
            return 1
        objEngine = Engine(objPaths)
        try:
            fncWork(objEngine)
            fncSay(_in_words(objPaths, plan.status(objPaths, objEngine.settings)))
        finally:
            objEngine.close()
    except (ServiceError, RuntimeError, OSError) as excError:
        fncSay(str(excError))
        return 1
    finally:
        objTurn.end_wish()
        objTurn.give_back()
    return 0


def _end_and_turn_off(objEngine: Engine) -> None:
    """Closes the server first where nobody else could do that later, and saves its world."""
    objProcess = objEngine.objProcess
    if WINDOWS and not objEngine.distant and objProcess is not None and objProcess.running():
        objDeputy = Deputy(objEngine.objPaths.pthRoot)
        objEngine.use_deputy(objDeputy)
        _wait(lambda: objDeputy.ready, 15, "The service does not answer.")
        objEngine.start(blnFirst=False)
        # The first look finds the server. Without it, the app would not know that there is something to save.
        _wait(lambda: objEngine.objSnapshot.running, 30, "The server could not be reached.")
        objEngine.stop_server()
        _wait(lambda: not objEngine.busy and not objProcess.running(), _CLOSING, "The server does not close.")
    plan.turn_off(objEngine)


def _wait(fncReady: Callable[[], bool], dblSeconds: float, strProblem: str) -> None:
    """Waits for something, and gives up after a while."""
    dblEnd = time.monotonic() + dblSeconds
    while not fncReady():
        if time.monotonic() > dblEnd:
            raise ServiceError(strProblem)
        time.sleep(0.2)


def _in_words(objPaths: AppPaths, objStatus: Status) -> str:
    """The state of the service in one or two sentences."""
    if not objStatus.blnSetUp:
        return "Nothing looks after the server when the computer starts." + (
            f" {objStatus.strProblem}" if objStatus.strProblem else ""
        )
    strWords = f"The service {plan.name_of(objPaths)} looks after the server from the moment the computer starts"
    strWords += "." if objStatus.blnRunning else ", but it does not run now."
    return strWords + (" Folders or ports have changed since then, so turn it on once more." if objStatus.blnOld else "")
