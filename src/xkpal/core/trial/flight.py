"""The test run itself: what is tried, in which order, and what it means.

First everything together, the way the real server would have it. When that does not work, once more without the mods.
If the server runs then, the mods are halved until the one to blame is left, which takes few starts even with many mods.
"""

from __future__ import annotations

import hashlib
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import mods, text
from ..process import LaunchError
from ..worlds.check import Health, check_world
from ..worlds.people import WorldInfo
from .double import TrialError
from .verdict import Verdict

if TYPE_CHECKING:
    from pathlib import Path

    from ..backup import Backup
    from ..layout import ServerLayout
    from ..mods import Mod
    from ..tasks import Task
    from .double import Double

# How long the copy may take to answer, and how long it is watched after that. A large world on a slow disk needs minutes.
PATIENCE = 420.0
WATCHED = 25.0


@dataclass(slots=True)
class _Run:
    """One start of the copy."""

    strProblem: str = ""
    strVersion: str = ""
    dblSeconds: float = 0.0
    intFps: int = 0


def fingerprint(objLayout: ServerLayout) -> str:
    """Which mods are on, as one short text. Another mod or another version of one gives another text."""
    lstOn = sorted(
        f"{objMod.strKind}|{objMod.strName}|{objMod.strVersion}" for objMod in _switched_on(objLayout, blnAll=True)
    )
    return hashlib.sha256("\n".join(lstOn).encode()).hexdigest()[:16]


def _switched_on(objLayout: ServerLayout, *, blnAll: bool = False) -> list[Mod]:
    """The mods that are on. Usually only the ones that can be turned off."""
    return [objMod for objMod in mods.list_mods(objLayout) if objMod.blnEnabled and (blnAll or objMod.can_switch)]


def _lost(strMany: str) -> str:
    """What is not in the world any more."""
    return f"{strMany} missing in the world after the update."


def _compare(objBefore: WorldInfo | None, pthAfter: Path) -> str:
    """What is missing in the world after the new version saved it."""
    objResult = check_world(pthAfter, blnServer=True)
    lstBad = [objOne.strFile for objOne in objResult.lstFindings if objOne.enmHealth is Health.BAD]
    objAfter = objResult.objWorld
    if objBefore is None or objAfter is None:
        # A new version may save in a way this app cannot read yet. The server read it, and that is what counts.
        return ""
    if len(objAfter.lstPeople) < len(objBefore.lstPeople):
        return _lost(text.count(len(objBefore.lstPeople) - len(objAfter.lstPeople), "player"))
    if len(objAfter.lstGuilds) < len(objBefore.lstGuilds):
        return _lost(text.count(len(objBefore.lstGuilds) - len(objAfter.lstGuilds), "guild"))
    if objAfter.intPals < objBefore.intPals * 0.98:
        return _lost(text.count(objBefore.intPals - objAfter.intPals, "Pal"))
    return f"The world has damaged files: {', '.join(lstBad[:3])}." if lstBad else ""


class Flight:
    """One test run."""

    def __init__(self, objDouble: Double, objWorld: Backup, objTask: Task, fncLook: Callable[[], None]) -> None:
        """The copy, the world to try it with, and where to show how far it is.

        ``fncLook`` is asked again and again, and raises TrialError when the test has to end early.
        """
        self._objDouble, self._objWorld, self._objTask, self._fncLook = objDouble, objWorld, objTask, fncLook

    def run(
        self, fncUpdate: Callable[[Double], None], fncGood: Callable[[Double], None], *, blnBlame: bool = True
    ) -> Verdict:
        """Everything. ``fncUpdate`` puts the new version into the copy, ``fncGood`` can take something out of a good one.

        ``blnBlame`` off goes without the search for the mod to blame, for when it is known already.

        Raises TrialError when the test itself was not possible.
        """
        objDouble, objTask = self._objDouble, self._objTask
        objTask.update("Copying the server", 0.0)
        try:
            objDouble.make(objTask)
            fncUpdate(objDouble)
            objRun = self._once("Trying it")
            objVerdict = Verdict(
                time.time(),
                objDouble.objLayout.installed_build(),
                fingerprint(objDouble.objReal),
                not objRun.strProblem,
                objRun.strVersion,
                round(objRun.dblSeconds, 1),
                objRun.intFps,
                objRun.strProblem,
            )
            if objRun.strProblem:
                objVerdict.strCulprit = self._culprit() if blnBlame else ""
            else:
                fncGood(objDouble)
            return objVerdict
        except (OSError, LaunchError, ValueError) as excError:
            raise TrialError(f"The test was not possible: {excError}") from excError
        finally:
            objTask.update("Deleting the copy", blnCanCancel=False)
            objDouble.remove()
            objTask.update(blnCanCancel=True)

    def _once(self, strWhat: str) -> _Run:
        """One start with a fresh copy of the world, from the first second to the last."""
        objDouble, objTask = self._objDouble, self._objTask
        objDouble.put_world(self._objWorld, objTask)
        pthWorld = next(iter(objDouble.objLayout.worlds.glob("*/Level.sav"))).parent
        objBefore = check_world(pthWorld, blnServer=True).objWorld
        objTask.update(strWhat, blnCanCancel=True)
        dblStart = time.monotonic()
        objDouble.start(objTask)
        try:
            objRun = self._watch(strWhat, dblStart, pthWorld.name)
        finally:
            blnClosed = objDouble.stop(objTask)
        if not objRun.strProblem and not blnClosed:
            objRun.strProblem = "It does not close by itself."
        if not objRun.strProblem:
            objRun.strProblem = _compare(objBefore, pthWorld)
        return objRun

    def _watch(self, strWhat: str, dblStart: float, strWorldId: str) -> _Run:
        """Waits until it answers, and then looks at it for a while."""
        objDouble, objTask, objRun = self._objDouble, self._objTask, _Run()
        objProcess, lstFps, dblReady, blnSeen = objDouble.objProcess, [], 0.0, False
        while True:
            objTask.sleep(0.5)
            self._fncLook()
            dblNow = time.monotonic()
            if objProcess.running():
                if not blnSeen:
                    objDouble.step_back()
                blnSeen = True
            elif blnSeen or objProcess.exit_code() is not None or dblNow - dblStart > 60:
                objRun.strProblem = "It closes right after starting." if not dblReady else "It closes after a moment."
                return objRun
            tupSaid = objDouble.answer()
            if tupSaid is None or not tupSaid[1].intFps:
                if dblNow - dblStart > PATIENCE:
                    objRun.strProblem = "It runs, but does not answer."
                    return objRun
                continue
            objInfo, objMetrics = tupSaid
            if not dblReady:
                dblReady, objRun.dblSeconds, objRun.strVersion = dblNow, dblNow - dblStart, objInfo.strVersion
                if objInfo.strWorld and objInfo.strWorld.upper() != strWorldId.upper():
                    objRun.strProblem = "It opens a new world instead of yours."
                    return objRun
            lstFps.append(objMetrics.intFps)
            objTask.update(strWhat, min(100.0, (dblNow - dblReady) * 100 / WATCHED))
            if dblNow - dblReady >= WATCHED:
                objRun.intFps = round(statistics.median(lstFps))
                return objRun

    def _culprit(self) -> str:
        """The mod that is to blame. Empty when the server does not run without mods either, or when it takes several."""
        objLayout = self._objDouble.objLayout
        lstAll = lstSuspects = _switched_on(objLayout)
        if not lstSuspects:
            return ""
        self._only(lstAll, [])
        if self._once("Trying it without mods").strProblem:
            return ""
        while len(lstSuspects) > 1:
            lstHalf = lstSuspects[: len(lstSuspects) // 2]
            self._only(lstAll, lstHalf)
            blnBad = bool(self._once(f"Looking for the mod: {len(lstSuspects)} left").strProblem)
            lstSuspects = lstHalf if blnBad else lstSuspects[len(lstHalf) :]
        # The last one has to fail alone. Otherwise it is two of them together, and nobody should get the blame for that.
        self._only(lstAll, lstSuspects)
        return lstSuspects[0].strName if self._once(f"Checking {lstSuspects[0].strName}").strProblem else ""

    def _only(self, lstOff: list[Mod], lstOn: list[Mod]) -> None:
        """Leaves only some of these mods on. The files may have moved, so each one is looked up again."""
        objLayout = self._objDouble.objLayout
        setOff = {(objMod.strKind, objMod.strName) for objMod in lstOff}
        setOn = {(objMod.strKind, objMod.strName) for objMod in lstOn}
        for objMod in mods.list_mods(objLayout):
            tupMod = (objMod.strKind, objMod.strName)
            if tupMod in setOff and objMod.blnEnabled != (tupMod in setOn):
                mods.switch(objLayout, objMod, tupMod in setOn)
