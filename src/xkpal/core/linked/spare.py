"""A spare server: it always has a fresh copy of another one's world, and can open it when that computer goes silent.

Two living copies of one world drift apart, and nobody can put them together again. So the spare one only opens when that
was wanted, when the other one was open when it was last seen, and when this computer itself still reaches the internet:
otherwise it may well be this one that is cut off. As soon as the first one is back, it is closed. Its world is moved
back by hand, with everything that was built meanwhile.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from .code import LinkError
from .line import Line, Reach
from .moving import bring, copies, do, put

HOUR = 3600


@dataclass(slots=True)
class Spare:
    """Which server keeps a copy of which one."""

    strFrom: str = ""
    strTo: str = ""
    intHours: int = 6
    # It opens there after so many minutes without an answer. 0 means never.
    intSilent: int = 0
    # The newest copy that is there, and when that was looked at.
    strCopy: str = ""
    dblLooked: float = 0.0
    # The first one was open when it was last seen.
    blnRan: bool = False
    # The world runs on the spare one now.
    blnTook: bool = False


async def refresh(objSpare: Spare, objFrom: Line, objTo: Line, dblNow: float) -> bool:
    """Brings the newest copy over when it is time. One is made when the last one is too old. Says if one came."""
    if objSpare.blnTook or dblNow < objSpare.dblLooked + objSpare.intHours * HOUR:
        return False
    if objFrom.enmReach is not Reach.HERE or objTo.enmReach is not Reach.HERE:
        return False
    objSpare.dblLooked = dblNow
    lstAll = await copies(objFrom)
    if objFrom.dicState.get("running") and (not lstAll or lstAll[0]["at"] < dblNow - objSpare.intHours * HOUR):
        await do(objFrom, "backup")
        lstAll = await copies(objFrom)
    if not lstAll or lstAll[0]["id"] == objSpare.strCopy:
        return False
    with tempfile.TemporaryDirectory(prefix="xkpal-") as strFolder:
        await bring(objFrom, objTo, str(lstAll[0]["id"]), Path(strFolder))
    objSpare.strCopy = str(lstAll[0]["id"])
    return True


async def take_over(objSpare: Spare, objTo: Line) -> None:
    """Opens the world on the spare one."""
    if objTo.dicState.get("running"):
        raise LinkError("The spare server is open with another world.")
    if not any(dicOne["id"] == objSpare.strCopy for dicOne in await copies(objTo)):
        raise LinkError("There is no copy of the world on the spare server.")
    await put(objTo, objSpare.strCopy)
    await do(objTo, "start")
