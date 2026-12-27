"""The other servers on this computer. Each has a window of this app of its own, which opens a door when asked."""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
import time

from ..door import ASK, KEY, LOCK
from ..files import read_json
from ..paths import AppPaths, clean_profile, profiles
from .line import Place, Shut

ANSWERS_WITHIN = 20.0


def here() -> list[str]:
    """Every server on this computer. The first one has no name."""
    return ["", *profiles()]


def add(strName: str) -> str:
    """Makes a place for one more server, and gives the name it got. Empty when the name cannot be used."""
    strClean = clean_profile(strName)
    if strClean:
        AppPaths.default(strClean).ensure()
    return strClean


def open_window(strProfile: str, *, blnQuiet: bool = False) -> None:
    """Opens the window of a server, or brings it forward when it is open."""
    from .. import pieces

    lstWords = [*(["--profile", strProfile] if strProfile else []), *(["--minimized"] if blnQuiet else [])]
    subprocess.Popen(pieces.start_command(*lstWords), close_fds=True)


def is_open(strProfile: str) -> bool:
    """Says if the app is open for a server. After a crash this can be wrong until it is asked."""
    return (AppPaths.default(strProfile).pthRoot / LOCK).exists()


def _key(strProfile: str) -> Place | None:
    """The key that lies beside the door."""
    varKey = read_json(AppPaths.default(strProfile).pthRoot / KEY)
    try:
        return Place(f"http://127.0.0.1:{int(varKey['port'])}", str(varKey["id"]), str(varKey["key"]))
    except (TypeError, KeyError, ValueError):
        return None


async def _answers(objPlace: Place) -> bool:
    """Says if somebody is behind a door."""
    with contextlib.suppress(OSError, TimeoutError):
        async with asyncio.timeout(3):
            _objReader, objWriter = await asyncio.open_connection("127.0.0.1", int(objPlace.strAddress.rsplit(":", 1)[1]))
            objWriter.close()
            return True
    return False


async def knock(strProfile: str) -> Place:
    """Comes in through the door of a server, and waits for it to open. Raises Shut when the app is not open for it."""
    objPlace = _key(strProfile)
    if objPlace is not None and await _answers(objPlace):
        return objPlace
    if not is_open(strProfile):
        raise Shut("The app is not open for this server.")
    pthRoot = AppPaths.default(strProfile).pthRoot
    objOld = objPlace
    await asyncio.to_thread((pthRoot / ASK).touch)
    dblEnds = time.monotonic() + ANSWERS_WITHIN
    while time.monotonic() < dblEnds:
        await asyncio.sleep(0.25)
        objPlace = _key(strProfile)
        if objPlace is not None and objPlace != objOld and await _answers(objPlace):
            return objPlace
    with contextlib.suppress(OSError):
        (pthRoot / ASK).unlink(missing_ok=True)
    raise Shut("The app does not answer for this server. Open its window.")
