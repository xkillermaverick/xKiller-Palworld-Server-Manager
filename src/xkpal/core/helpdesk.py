"""The help desk. It looks at the server first and repairs what it knows, and only the rest becomes a question for the owner."""

from __future__ import annotations

import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil

from . import actions
from .engine.states import Link
from .files import from_row, read_json, to_row, write_json
from .tasks import Task
from .text import size

if TYPE_CHECKING:
    from .access import Person
    from .engine import Engine

PATIENCE = 180.0  # Seconds without an answer after which a server counts as stuck.
SLOW = 20  # Frames a second. Palworld tries for 60, and below this everybody feels it.
LOOK_BACK = 600.0
FULL_MEMORY = 92.0
LITTLE_DISK = 2 * 1024**3
DAY = 86400.0
SETTING = "setting "  # Stands before the ID of a mistake in the settings.

MOST_OPEN = 5  # Questions one person can have open at once.
MOST_KEPT = 500
MOST_SAID = 100
LONGEST = 4000


class HelpError(actions.ActionError):
    """Something about a question that does not work, in words for whoever asked."""


@dataclass(frozen=True, slots=True)
class Found:
    """One thing that is not as it should be."""

    strId: str
    strTitle: str
    strText: str = ""
    # What the button does and says. Without one, only somebody at the computer can do something about it.
    strAction: str = ""
    strButton: str = ""
    strRight: str = ""
    strAsk: str = ""  # What to ask before, when something could be lost.
    lstSteps: list[str] = field(default_factory=list)


def _state(objEngine: Engine) -> list[Found]:
    """Whether the server runs and answers."""
    objNow = objEngine.objSnapshot
    if objNow.objTask is not None:
        return [Found("busy", "The server is busy", objNow.objTask.strName)]
    if strHeld := objEngine.settings.objServer.strHeld:
        return [Found("paused", "The server is paused", strHeld)]
    if objNow.blnAsleep:
        return [Found("asleep", "The server sleeps", "It starts by itself when somebody joins.")]
    if not objNow.running:
        if objNow.enmState == "no_server":
            return [Found("none", "No server is installed yet")]
        return [Found("off", "The server is not running", "Nobody can join now.", "start", "Start", "power")]
    if objNow.enmLink is Link.READY:
        return []
    dblSilent = time.time() - (objNow.dblSilentSince or time.time())
    if dblSilent < PATIENCE:
        return [Found("starting", "The server is still starting", "Give it a few minutes.")]
    return [
        Found(
            "stuck",
            "The server does not answer",
            "End it, then start it again.",
            "kill",
            "Force stop",
            "force",
            "Everything since its last save is lost.",
        )
    ]


def _joining(objEngine: Engine) -> list[Found]:
    """What keeps somebody out of a server that runs."""
    objNow, lstFound = objEngine.objSnapshot, []
    if getattr(objEngine.objFeatures.get("server_updates"), "available", ""):
        strWhy = "Players who have it already cannot join."
        lstFound.append(Found("old", "A new version of Palworld is out", strWhy, "update", "Update", "update"))
    if (objMetrics := objNow.objMetrics) and 0 < objMetrics.intMaxPlayers <= objMetrics.intPlayers:
        lstFound.append(Found("full", "The server is full", "Wait until somebody leaves."))
    if objEngine.objFeatures.is_on("guests"):
        lstFound.append(Found("invited", "Only invited players can join", "Whoever is missing can be added under Players."))
    return lstFound


def _strength(objEngine: Engine) -> list[Found]:
    """Whether the server and its computer are strong enough. Nothing is known about a computer somewhere else."""
    lstFound = []
    dblOld = time.time() - LOOK_BACK
    lstFrames = [objOne.intFps for objOne in objEngine.objMetrics.samples() if objOne.dblAt > dblOld and objOne.intFps > 0]
    if objEngine.objSnapshot.running and len(lstFrames) > 2 and sum(lstFrames) / len(lstFrames) < SLOW:
        strWhy = "A restart often helps. Fewer bases and Pals help for longer."
        lstFound.append(Found("slow", "The server is slow", strWhy, "restart", "Restart", "power"))
    if objEngine.distant or objEngine.objLayout is None:
        return lstFound
    if psutil.virtual_memory().percent >= FULL_MEMORY:
        strWhy = "After a restart the server needs less."
        lstFound.append(Found("memory", "The computer is short of memory", strWhy, "restart", "Restart", "power"))
    try:
        intFree = shutil.disk_usage(objEngine.objLayout.pthRoot).free
    except OSError:
        return lstFound
    if intFree < LITTLE_DISK:
        lstFound.append(
            Found("disk", "The disk is almost full", f"Only {size(intFree)} are free. The world may stop saving.")
        )
    return lstFound


def _settings(objEngine: Engine) -> list[Found]:
    """Mistakes in the settings files. Advice is left out, because that is a matter of taste."""
    if objEngine.distant or objEngine.objLayout is None or objEngine.objWorld is None:
        return []
    return [
        Found(SETTING + objOne.strId, objOne.strTitle, objOne.strText, "settings", "Fix", "settings")
        for objOne in objEngine.check_settings()
        if not objOne.blnAdvice
    ]


def _crash(objEngine: Engine) -> list[Found]:
    """The last crash, when it is not long ago."""
    objDetective = objEngine.objFeatures.get("crash_detective")
    lstCases = objDetective.objBook.all() if objDetective is not None else []
    if not lstCases or time.time() - lstCases[0].dblAt > DAY:
        return []
    objCase = lstCases[0]
    return [
        Found("crash", objCase.strTitle, objCase.strWhy, lstSteps=[lstStep[0] for lstStep in objCase.lstSteps if lstStep])
    ]


def look(objEngine: Engine) -> list[Found]:
    """Everything that is wrong now, the most important first."""
    lstFound = _state(objEngine)
    if not lstFound:
        lstFound = _joining(objEngine)
    return [*lstFound, *_crash(objEngine), *_strength(objEngine), *_settings(objEngine)]


def for_person(lstFound: list[Found], objPerson: Person) -> list[Found]:
    """The same for one person: only the buttons they may press. Why it crashed is for people who may see the events."""
    lstSeen = [
        replace(objOne, strTitle="The server crashed", strText="", lstSteps=[])
        if objOne.strId == "crash" and not objPerson.may("events")
        else objOne
        for objOne in lstFound
    ]
    return [
        objOne if not objOne.strAction or objPerson.may(objOne.strRight) else replace(objOne, strAction="", strButton="")
        for objOne in lstSeen
    ]


def repair(objEngine: Engine, objPerson: Person, strId: str) -> str:
    """Presses the button of one finding, and gives what to say about it."""
    objFound = next((objOne for objOne in look(objEngine) if objOne.strId == strId), None)
    if objFound is None or not objFound.strAction:
        raise HelpError("This is not wrong any more.")
    objPerson.need(objFound.strRight)
    if objFound.strAction == "settings":
        lstWrong = [objOne for objOne in objEngine.check_settings() if SETTING + objOne.strId == strId]
        return "Put right." if objEngine.fix_settings(lstWrong) else "Put right from the next start on."
    dicWith: dict[str, Any] = {}
    if objFound.strAction in ("restart", "update"):
        objMetrics = objEngine.objSnapshot.objMetrics
        dicWith["minutes"] = 5 if objMetrics and objMetrics.intPlayers else 0
    varResult = actions.perform(objEngine, objPerson, objFound.strAction, dicWith)
    return (
        f"{varResult.strName}."
        if isinstance(varResult, Task)
        else actions.answer(actions.BY_ID[objFound.strAction], varResult)
    )


def facts(objEngine: Engine) -> dict[str, Any]:
    """How the server was when somebody asked, in numbers."""
    objNow = objEngine.objSnapshot
    objMetrics = objNow.objMetrics
    return {
        "version": objNow.objInfo.strVersion if objNow.objInfo else "",
        "since": objNow.dblStartedAt or 0,
        "players": objMetrics.intPlayers if objMetrics else 0,
        "most": objMetrics.intMaxPlayers if objMetrics else 0,
        "frames": objMetrics.intFps if objMetrics else 0,
        "memory": objNow.intMemory,
    }


@dataclass(slots=True)
class Question:
    """What somebody could not solve alone, with the answers."""

    strWho: str  # The account.
    strName: str
    strId: str = field(default_factory=lambda: secrets.token_hex(6))
    dblAt: float = field(default_factory=time.time)
    # What the look had found: a title and a text each.
    lstFound: list[list[str]] = field(default_factory=list)
    dicFacts: dict[str, Any] = field(default_factory=dict)
    # Each {by, ours, text, at}.
    lstSaid: list[dict[str, Any]] = field(default_factory=list)
    blnClosed: bool = False

    @property
    def waiting(self) -> bool:
        """Says if the owner's side has to answer."""
        return not self.blnClosed and bool(self.lstSaid) and not self.lstSaid[-1]["ours"]


class HelpBook:
    """The questions of one server."""

    def __init__(self, pthFile: Path) -> None:
        """Reads what was kept."""
        self._pthFile = pthFile
        self._lckGuard = threading.Lock()
        self._lstAll: list[Question] = []
        varStored = read_json(pthFile)
        for dicRow in varStored if isinstance(varStored, list) else []:
            try:
                self._lstAll.append(from_row(Question, dicRow))
            except TypeError:
                continue

    def of(self, strWho: str = "") -> list[Question]:
        """The questions of one account, or all: what waits for an answer first, then the newest."""
        with self._lckGuard:
            lstSeen = [objOne for objOne in self._lstAll if not strWho or objOne.strWho == strWho]
        return sorted(lstSeen, key=lambda objOne: (objOne.blnClosed, not objOne.waiting, -objOne.dblAt))

    def ask(self, strWho: str, strName: str, strText: str, lstFound: list[Found], dicFacts: dict[str, Any]) -> Question:
        """Keeps a new question."""
        strText = _words(strText)
        with self._lckGuard:
            if sum(objOne.strWho == strWho and not objOne.blnClosed for objOne in self._lstAll) >= MOST_OPEN:
                raise HelpError("Too many of your questions are open. Close one first.")
            objNew = Question(strWho, strName, dicFacts=dicFacts)
            objNew.lstFound = [[objOne.strTitle, objOne.strText] for objOne in lstFound]
            objNew.lstSaid.append({"by": strName, "ours": False, "text": strText, "at": time.time()})
            self._lstAll.append(objNew)
            # The oldest closed ones go first.
            while len(self._lstAll) > MOST_KEPT:
                self._lstAll.remove(min(self._lstAll, key=lambda objOne: (not objOne.blnClosed, objOne.dblAt)))
            self._save()
        return objNew

    def _mine(self, strId: str, strWho: str) -> Question:
        """One question. For ``strWho`` only their own. Empty means the owner's side, which has all."""
        for objOne in self._lstAll:
            if objOne.strId == strId and (not strWho or objOne.strWho == strWho):
                return objOne
        raise HelpError("This question is gone.")

    def say(self, strId: str, strWho: str, strName: str, strText: str) -> Question:
        """Adds an answer. One to a closed question opens it again."""
        strText = _words(strText)
        with self._lckGuard:
            objOne = self._mine(strId, strWho)
            if len(objOne.lstSaid) >= MOST_SAID:
                raise HelpError("This question is long enough. Ask a new one.")
            objOne.lstSaid.append({"by": strName, "ours": not strWho, "text": strText, "at": time.time()})
            objOne.blnClosed = False
            self._save()
        return objOne

    def close(self, strId: str, strWho: str) -> Question:
        """Ends a question. It can still be read."""
        with self._lckGuard:
            objOne = self._mine(strId, strWho)
            objOne.blnClosed = True
            self._save()
        return objOne

    def _save(self) -> None:
        """Writes all of it."""
        write_json(self._pthFile, [to_row(objOne) for objOne in self._lstAll])


def _words(strText: str) -> str:
    """What somebody typed, when it is something."""
    strText = strText.strip()[:LONGEST]
    if not strText:
        raise HelpError("Write a few words first.")
    return strText
