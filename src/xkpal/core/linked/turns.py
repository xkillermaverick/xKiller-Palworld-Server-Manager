"""One job for several servers: all at once, or in turns so that some of them always stay open for the players."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .code import LinkError
from .line import Line, Reach

# How long a server may take, and how long it may be gone from the network meanwhile.
LONGEST = 3 * 3600.0
GONE_FOR = 180.0
STARTS_WITHIN = 900.0
OPENS_WITHIN = 90.0


class Step(StrEnum):
    """How far one server is."""

    WAITING = "waiting"
    WORKING = "working"
    DONE = "done"
    FAILED = "failed"
    LEFT_OUT = "left out"


@dataclass(frozen=True, slots=True)
class Job:
    """Something every server of a round has to do."""

    strId: str
    strTitle: str  # On the button.
    strDoing: str
    strRight: str
    # How the server has to be afterwards: it answers, it is closed, or it does not matter.
    strAfter: str = ""
    # Not needed when the server is already like that.
    blnOnlyWhenOther: bool = False
    # The players can be warned some minutes before. Nobody is warned unless the user wants that.
    blnWarns: bool = False


JOBS: tuple[Job, ...] = (
    Job("start", "Start", "Starting", "power", "up", True),
    Job("stop", "Stop", "Stopping", "power", "down", True, blnWarns=True),
    Job("restart", "Restart", "Restarting", "power", "up", blnWarns=True),
    Job("update", "Update", "Updating", "update"),
    Job("backup", "Back up", "Backing up", "save"),
    Job("save", "Save", "Saving", "save"),
    Job("say", "Write to the players", "Writing", "talk"),
)
BY_ID = {objJob.strId: objJob for objJob in JOBS}


@dataclass(slots=True)
class Turn:
    """One server in a round."""

    strId: str
    strName: str
    enmStep: Step = Step.WAITING
    strNote: str = ""


@dataclass(slots=True)
class Round:
    """One job for some servers, and how far each of them is."""

    objJob: Job
    lstTurns: list[Turn]
    dicWith: dict[str, Any] = field(default_factory=dict)
    # How many work at the same time. 0 means all of them.
    intTogether: int = 1
    blnStopWhenWrong: bool = True
    dblBegan: float = field(default_factory=time.time)
    dblEnded: float = 0.0
    blnStopped: bool = False

    @property
    def over(self) -> bool:
        """Says if nothing more will happen."""
        return bool(self.dblEnded)

    @property
    def failed(self) -> list[Turn]:
        """The servers where it went wrong."""
        return [objTurn for objTurn in self.lstTurns if objTurn.enmStep is Step.FAILED]

    @property
    def words(self) -> str:
        """How it is going, in one line."""
        intDone = sum(objTurn.enmStep is Step.DONE for objTurn in self.lstTurns)
        strWords = f"{intDone} of {len(self.lstTurns)} done"
        if self.failed:
            strWords += f", {len(self.failed)} went wrong"
        if self.over and any(objTurn.enmStep is Step.LEFT_OUT for objTurn in self.lstTurns):
            strWords += ". The others were left alone"
        return f"{strWords}."


async def play(objRound: Round, dicLines: dict[str, Line], fncChanged: Callable[[], None]) -> None:
    """Gives every server its turn. After a mistake nobody new begins, unless the user wants that."""
    objRoom = asyncio.Semaphore(objRound.intTogether or max(1, len(objRound.lstTurns)))

    def set_step(objTurn: Turn, enmStep: Step, strNote: str = "") -> None:
        """Remembers how far a server is, and shows it."""
        objTurn.enmStep, objTurn.strNote = enmStep, strNote
        fncChanged()

    async def one(objTurn: Turn) -> None:
        """The turn of one server."""
        async with objRoom:
            if objRound.blnStopped or (objRound.blnStopWhenWrong and objRound.failed):
                set_step(objTurn, Step.LEFT_OUT)
                return
            set_step(objTurn, Step.WORKING)
            try:
                objLine = dicLines.get(objTurn.strId)
                if objLine is None:
                    raise LinkError("This server is not in the list any more.")
                strSaid = await _work(objLine, objRound, lambda strNote: set_step(objTurn, Step.WORKING, strNote))
            except LinkError as excError:
                set_step(objTurn, Step.FAILED, str(excError))
            else:
                set_step(objTurn, Step.DONE, strSaid)

    try:
        await asyncio.gather(*(one(objTurn) for objTurn in objRound.lstTurns))
    finally:
        for objTurn in objRound.lstTurns:
            if objTurn.enmStep in (Step.WAITING, Step.WORKING):
                objTurn.enmStep = Step.LEFT_OUT
        objRound.dblEnded = time.time()
        fncChanged()


def _is_up(dicState: dict[str, Any]) -> bool:
    """Says if a server runs and answers."""
    return bool(dicState.get("running")) and dicState.get("link") == "ready"


async def _work(objLine: Line, objRound: Round, fncNote: Callable[[str], None]) -> str:
    """Has the job done by one server and waits until it is over. Gives a few words about it."""
    objJob = objRound.objJob
    if objLine.enmReach is Reach.CLOSED and objLine.fncWake is not None:
        await _open_app(objLine, fncNote)
    if objLine.enmReach is not Reach.HERE:
        raise LinkError(objLine.strProblem or "There is no connection to this server.")
    if not objLine.may(objJob.strRight):
        raise LinkError("This manager was not given the right to do that there.")
    blnRuns = bool(objLine.dicState.get("running"))
    if objJob.blnOnlyWhenOther and blnRuns == (objJob.strAfter == "up"):
        return "It was already running." if blnRuns else "It was already closed."
    if objJob.strId == "say" and not _is_up(objLine.dicState):
        return "Nobody plays, because it is closed."
    intBefore = int((objLine.dicState.get("ended") or {}).get("number", 0))
    dicSaid = await objLine.act(objJob.strId, {"minutes": 0, **objRound.dicWith} if objJob.blnWarns else objRound.dicWith)
    if dicSaid.get("job"):
        await _wait_for_job(objLine, intBefore, fncNote)
    if objJob.strAfter == "up":
        fncNote("Waiting until it answers")
        await _wait_until(objLine, _is_up, STARTS_WITHIN, "It was started, but does not answer.")
    return "" if dicSaid.get("job") else str(dicSaid.get("said", ""))


async def _open_app(objLine: Line, fncNote: Callable[[str], None]) -> None:
    """Opens the app for a server that nobody looks after now."""
    assert objLine.fncWake is not None
    fncNote("Opening the app for it")
    objLine.fncWake()
    dblEnds = time.monotonic() + OPENS_WITHIN
    while time.monotonic() < dblEnds and not (objLine.enmReach is Reach.HERE and objLine.dicState):
        objLine.nudge()
        await asyncio.sleep(1.0)


async def _wait_for_job(objLine: Line, intBefore: int, fncNote: Callable[[str], None]) -> None:
    """Waits until the job there is over, and says what went wrong with it."""
    dblEnds, dblSeen, strShown = time.monotonic() + LONGEST, time.monotonic(), ""
    while time.monotonic() < dblEnds:
        if objLine.enmReach is Reach.HERE:
            dblSeen = time.monotonic()
            dicEnded = objLine.dicState.get("ended") or {}
            if int(dicEnded.get("number", 0)) != intBefore:
                if strProblem := str(dicEnded.get("problem", "")):
                    raise LinkError(strProblem)
                return
            strNow = str((objLine.dicState.get("job") or {}).get("detail", ""))
            if strNow and strNow != strShown:
                strShown = strNow
                fncNote(strNow)
        elif time.monotonic() - dblSeen > GONE_FOR:
            raise LinkError("The connection broke off, so nobody knows how it ended.")
        await asyncio.sleep(0.5)
    raise LinkError("It took longer than three hours.")


async def _wait_until(objLine: Line, fncIs: Callable[[dict[str, Any]], bool], dblMost: float, strElse: str) -> None:
    """Waits until the server is as it should be."""
    dblEnds = time.monotonic() + dblMost
    while time.monotonic() < dblEnds:
        if objLine.enmReach is Reach.HERE and fncIs(objLine.dicState):
            return
        await asyncio.sleep(0.5)
    raise LinkError(strElse)
