"""Moves the world of a server to another one, also on another computer, with one short stop.

What takes long and disturbs nobody comes first: the settings, the speed and the mods. Then the first server closes, and
its world is backed up, carried over and put into its new place. The first one keeps everything and stays closed. When
something goes wrong on the way, it opens again as if nothing had happened.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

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


def quiet(_strNote: str) -> None:
    """For work that nobody is waiting for."""


async def do(objLine: Line, strJob: str, fncNote: Callable[[str], None] = quiet, intMinutes: int = 0) -> None:
    """Has one of them do a job, and waits for its end."""
    await work(objLine, Round(BY_ID[strJob], [Turn("", "")], {"minutes": intMinutes} if strJob == "stop" else {}), fncNote)


async def copies(objLine: Line) -> list[dict[str, Any]]:
    """The backups there that are files, the newest first. Palworld's own are folders."""
    return [dicOne for dicOne in await objLine.call("GET", BACKUPS) if not dicOne["game"]]


async def bring(objFrom: Line, objTo: Line, strId: str, pthFolder: Path) -> None:
    """Carries one backup over, when it is not there yet."""
    if any(dicOne["id"] == strId for dicOne in await copies(objTo)):
        return
    pthFile = pthFolder / "world.zip"
    await objFrom.take(f"{BACKUPS}/file", {"id": strId}, pthFile)
    await objTo.give(f"{BACKUPS}/upload", {"name": strId}, pthFile)


async def put(objTo: Line, strId: str, fncNote: Callable[[str], None] = quiet) -> None:
    """Puts a backup that is there into its place. The world that is there now is backed up first."""
    intBefore = finished(objTo)
    await objTo.call("POST", f"{BACKUPS}/restore", {"id": strId})
    await wait_for_job(objTo, intBefore, fncNote)


async def _carry(objFrom: Line, objTo: Line, pthFolder: Path, fncNote: Callable[[str], None]) -> None:
    """Brings the world over, as a backup that is made now."""
    fncNote("Backing up")
    setBefore = {dicOne["id"] for dicOne in await copies(objFrom)}
    await do(objFrom, "backup", fncNote)
    lstNew = [dicOne for dicOne in await copies(objFrom) if dicOne["id"] not in setBefore]
    if not lstNew:
        raise LinkError("There is no backup of the world.")
    strId = str(lstNew[0]["id"])
    fncNote("Carrying the world over")
    await bring(objFrom, objTo, strId, pthFolder)
    fncNote("Putting the world in its place")
    await put(objTo, strId, fncNote)


async def move(objFrom: Line, objTo: Line, intMinutes: int, pthFolder: Path, fncNote: Callable[[str], None]) -> str:
    """Does all of it, and says how it ended. Players are warned for so many minutes before the first one closes."""
    if strWhy := problem(objFrom, objTo):
        raise LinkError(strWhy)
    if allowed(objFrom, objTo, set(Part)):
        fncNote("Copying settings and mods")
        await copy(objFrom, objTo, set(Part), pthFolder)
    blnRan = bool(objFrom.dicState.get("running"))
    if blnRan:
        await do(objFrom, "stop", fncNote, intMinutes)
    try:
        await _carry(objFrom, objTo, pthFolder, fncNote)
        await do(objTo, "start", fncNote)
    except LinkError as excError:
        if not blnRan:
            raise
        # Players get their server back. What is on the other one is only a copy.
        await do(objTo, "stop", fncNote)
        await do(objFrom, "start", fncNote)
        raise LinkError(f"{excError} The server runs where it was.") from excError
    return "The world runs in its new place. Players need the new address, and the old server stays closed."
