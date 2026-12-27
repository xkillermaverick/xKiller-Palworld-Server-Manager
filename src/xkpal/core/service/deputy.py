"""Lets an open window ask the service to start and end the server.

While a window is open, the service rests. It then only does what a window should not do itself: a server that a window
starts ends when its user signs out, and a server that the service started belongs to another account. Both sides leave
small files in a folder that only they can open.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ... import __version__
from ..files import from_row, read_json, to_row, write_json
from ..settings import LaunchSettings

logApp = logging.getLogger(__name__)

FOLDER, STATE, ORDER, ANSWER = "service", "state.json", "order.json", "answer.json"
WORKING, RESTING = "working", "resting"
START, CLOSE, END, LIMIT = "start", "close", "end", "limit"
# A sign of life is written this often while a window is open, and believed for a while longer.
SIGN, TRUST = 3.0, 12.0
_PATIENCE = 40.0


class DeputyError(RuntimeError):
    """The service could not do what it was asked."""


@dataclass(slots=True)
class Alive:
    """What the service says about itself."""

    strState: str = ""
    intPid: int = 0
    strVersion: str = ""
    dblAt: float = 0.0

    @property
    def fresh(self) -> bool:
        """Says if it is recent enough to believe that the service is there."""
        return abs(time.time() - self.dblAt) < TRUST


@dataclass(slots=True)
class Order:
    """Something a window wants done."""

    strId: str = ""
    strWhat: str = ""
    blnMapData: bool = False
    dicLaunch: dict[str, Any] | None = None
    dicEnvironment: dict[str, str] | None = None


def alive(pthRoot: Path) -> Alive:
    """The last sign of life of the service for this settings folder."""
    varRow = read_json(pthRoot / FOLDER / STATE)
    with contextlib.suppress(TypeError, ValueError, KeyError):
        if isinstance(varRow, dict):
            return from_row(Alive, varRow)
    return Alive()


class Deputy:
    """The window's side: asks, and waits for the answer."""

    def __init__(self, pthRoot: Path) -> None:
        """Knows the folder where the two meet."""
        self._pthRoot = pthRoot

    @property
    def ready(self) -> bool:
        """Says if a service rests now, and can be asked."""
        objAlive = alive(self._pthRoot)
        return objAlive.strState == RESTING and objAlive.fresh

    def start(self, objLaunch: LaunchSettings, blnMapData: bool, dicEnvironment: Mapping[str, str] | None) -> Path | None:
        """Lets the service start the server. Gives the file with what the server says."""
        strLog = self._ask(
            Order(
                strWhat=START, blnMapData=blnMapData, dicLaunch=to_row(objLaunch), dicEnvironment=dict(dicEnvironment or {})
            )
        )
        return Path(strLog) if strLog else None

    def close(self) -> None:
        """Lets the service ask the server to close."""
        self._ask(Order(strWhat=CLOSE))

    def end(self) -> None:
        """Lets the service end the server at once."""
        self._ask(Order(strWhat=END))

    def limit(self, objLaunch: LaunchSettings) -> None:
        """Lets the service set how many cores the server gets."""
        self._ask(Order(strWhat=LIMIT, dicLaunch=to_row(objLaunch)))

    def _ask(self, objOrder: Order) -> str:
        """Leaves the order and waits until it is done."""
        objOrder.strId = secrets.token_hex(8)
        pthFolder = self._pthRoot / FOLDER
        write_json(pthFolder / ORDER, to_row(objOrder), blnPrivate=False)
        dblEnd = time.monotonic() + _PATIENCE
        while time.monotonic() < dblEnd:
            varAnswer = read_json(pthFolder / ANSWER)
            if isinstance(varAnswer, dict) and varAnswer.get("id") == objOrder.strId:
                if strProblem := str(varAnswer.get("problem") or ""):
                    raise DeputyError(strProblem)
                return str(varAnswer.get("log") or "")
            time.sleep(0.1)
        with contextlib.suppress(OSError):
            (pthFolder / ORDER).unlink()
        raise DeputyError("The service did not answer. Close this window for a moment, then try again.")


class Post:
    """The service's side: tells how it is, and does what a window asks."""

    def __init__(self, pthRoot: Path) -> None:
        """Knows the folder where the two meet."""
        self._pthFolder = pthRoot / FOLDER
        self._dblSaid = 0.0

    def say(self, strState: str) -> None:
        """Writes down what the service does now."""
        self._dblSaid = time.monotonic()
        with contextlib.suppress(OSError):
            write_json(self._pthFolder / STATE, to_row(Alive(strState, os.getpid(), __version__, time.time())))

    def keep_saying(self, strState: str) -> None:
        """Gives a sign of life when the last one is getting old."""
        if time.monotonic() - self._dblSaid > SIGN:
            self.say(strState)

    def gone(self) -> None:
        """The service ends."""
        for strName in (STATE, ORDER):
            with contextlib.suppress(OSError):
                (self._pthFolder / strName).unlink()

    def answer(self, fncDo: Callable[[Order], str]) -> bool:
        """Does what was asked, if something was. Says if there was anything."""
        varRow = read_json(self._pthFolder / ORDER)
        if not isinstance(varRow, dict):
            return False
        with contextlib.suppress(OSError):
            (self._pthFolder / ORDER).unlink()
        dicAnswer = {"id": str(varRow.get("id") or ""), "problem": "", "log": ""}
        try:
            dicAnswer["log"] = fncDo(from_row(Order, varRow))
        except Exception as excError:
            logApp.exception("What the window asked could not be done")
            dicAnswer["problem"] = str(excError) or "The service could not do that."
        write_json(self._pthFolder / ANSWER, dicAnswer)
        return True
