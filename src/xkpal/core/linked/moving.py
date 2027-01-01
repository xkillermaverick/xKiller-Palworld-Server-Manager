"""Moves the world of a server to another one, also on another computer, with one short stop.

What takes long and disturbs nobody comes first: the settings, the speed and the mods. Then the first server closes, and
its world is backed up, carried over and put into its new place. The first one keeps everything and stays closed. When
something goes wrong on the way, it opens again as if nothing had happened.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from .code import LinkError
from .copying import Part, allowed, copy
from .line import Line, Reach
from .turns import BY_ID, Job, Round, Turn, finished, wait_for_job, work

MOVE = Job("move", "Move the world", "Moving", "world")
# The rights it takes: to close and open both, to read the world of one, and to change the one of the other.
RIGHTS = frozenset({"power", "world", "save"})
BACKUPS = "/api/backups"


def problem(objFrom: Line, objTo: Line) -> str:
    """Why it cannot begin, or nothing."""
    for objLine in (objFrom, objTo):
        if objLine.enmReach is not Reach.HERE:
            return objLine.strProblem or "There is no connection to this server."
        if not all(objLine.may(strRight) for strRight in RIGHTS):
            return "This manager was not given the right to do that there."
    return ""


async def _do(objLine: Line, strJob: str, fncNote: Callable[[str], None], intMinutes: int = 0) -> None:
    """Has one of them do a job, and waits for its end."""
    await work(objLine, Round(BY_ID[strJob], [Turn("", "")], {"minutes": intMinutes} if strJob == "stop" else {}), fncNote)


async def _carry(objFrom: Line, objTo: Line, pthFolder: Path, fncNote: Callable[[str], None]) -> None:
    """Brings the world over, as the backup that was just made."""
    fncNote("Backing up")
    setBefore = {dicOne["id"] for dicOne in await objFrom.call("GET", BACKUPS)}
    await _do(objFrom, "backup", fncNote)
    lstNew = [
        dicOne for dicOne in await objFrom.call("GET", BACKUPS) if dicOne["id"] not in setBefore and not dicOne["game"]
    ]
    if not lstNew:
        raise LinkError("There is no backup of the world.")
    strId = str(lstNew[0]["id"])
    fncNote("Carrying the world over")
    pthFile = pthFolder / "world.zip"
    await objFrom.take(f"{BACKUPS}/file", {"id": strId}, pthFile)
    await objTo.give(f"{BACKUPS}/upload", {"name": strId}, pthFile)
    fncNote("Putting the world in its place")
    intBefore = finished(objTo)
    await objTo.call("POST", f"{BACKUPS}/restore", {"id": strId})
    await wait_for_job(objTo, intBefore, fncNote)


async def move(objFrom: Line, objTo: Line, intMinutes: int, pthFolder: Path, fncNote: Callable[[str], None]) -> str:
    """Does all of it, and says how it ended. Players are warned for so many minutes before the first one closes."""
    if strWhy := problem(objFrom, objTo):
        raise LinkError(strWhy)
    if allowed(objFrom, objTo, set(Part)):
        fncNote("Copying settings and mods")
        await copy(objFrom, objTo, set(Part), pthFolder)
    blnRan = bool(objFrom.dicState.get("running"))
    if blnRan:
        await _do(objFrom, "stop", fncNote, intMinutes)
    try:
        await _carry(objFrom, objTo, pthFolder, fncNote)
        await _do(objTo, "start", fncNote)
    except LinkError as excError:
        if not blnRan:
            raise
        # Players get their server back. What is on the other one is only a copy.
        await _do(objTo, "stop", fncNote)
        await _do(objFrom, "start", fncNote)
        raise LinkError(f"{excError} The server runs where it was.") from excError
    return "The world runs in its new place. Players need the new address, and the old server stays closed."
