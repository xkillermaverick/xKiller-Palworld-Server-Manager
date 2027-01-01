"""Does things at set times: updates, restarts, starts, stops, saves, backups, messages, commands and events.

What happened last is kept in a file, so that nothing is done twice after the app was closed, and nothing is lost.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .. import presets, schedule
from ..engine import PROBLEMS, Busy, Engine, Held, Link
from ..events import Kind
from ..features import BaseRuntime
from ..files import from_row, read_json, to_row, write_json
from ..games.talking import TalkError
from ..process import LaunchError
from ..programs import ProgramError, own_command, run_long
from ..schedule import CLOSING, TITLES, title_for
from ..settings import PlanSettings
from ..steamcmd import SteamError
from ..tasks import Cancelled, Task
from ..whom import asked_by

if TYPE_CHECKING:
    from ..games.server import GameServer

NAME = "Timetable"
MISSED = 300  # So many seconds late counts as missed, for example because the app was closed.
PATIENCE = 2 * 3600  # So long it is tried while something else is being done.
AGAIN = 600  # So long until Steam is asked again when it did not answer.


@dataclass(slots=True)
class Mark:
    """What is known about one entry of the timetable."""

    # The next time is counted from here. It is the last time it was due, or when the entry was made.
    dblFrom: float = 0.0
    # The times it was made with. When they change, it counts from then on.
    strTimes: str = ""
    dblDone: float = 0.0
    # Why it was not done the last time, or nothing.
    strNote: str = ""
    # When an event ends. 0 while there is none.
    dblUntil: float = 0.0


class Timetable(BaseRuntime):
    """Looks every few seconds if something is due."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what was done before."""
        super().__init__(objEngine)
        self._pthFile = objEngine.objPaths.pthRoot / "timetable.json"
        self.dicMarks: dict[str, Mark] = {}
        varSaved = read_json(self._pthFile)
        for strId, varRow in (varSaved if isinstance(varSaved, dict) else {}).items():
            try:
                self.dicMarks[str(strId)] = from_row(Mark, varRow)
            except TypeError:
                continue
        # When each entry is due next, and since when the ones that are due now have been waiting.
        self.dicDue: dict[str, float] = {}
        self._dicWaiting: dict[str, float] = {}
        # What Steam said for an entry, and which ones are being asked for or have to wait before asking again.
        self._dicNewest: dict[str, str] = {}
        self._dicAsking: dict[str, float] = {}
        # What comes next, for the dashboard: when, what it does and its words.
        self.tupNext: tuple[tuple[float, str, str], ...] = ()
        self._objTask: Task | None = None
        # Entries whose own program is still running.
        self._setBusy: set[str] = set()
        # A restart that new world settings still need: how long to warn, and why.
        self._tupOwed: tuple[int, str] | None = None

    # What the page and the dashboard show

    def _upcoming(self) -> tuple[tuple[float, str, str], ...]:
        """What comes next: when, what it does and its words. An event that is on ends at some time too."""
        dicPlans = {objPlan.strId: objPlan for objPlan in self._plans()}
        lstNext = [
            # What another game does is nothing that closes the server of Palworld.
            (
                dblDue,
                f"{'game.' if dicPlans[strId].strServer else ''}{dicPlans[strId].strDo}",
                title_for(self.objEngine.settings, dicPlans[strId]),
            )
            for strId, dblDue in self.dicDue.items()
            if strId in dicPlans
        ]
        lstNext += [
            (objMark.dblUntil, "over", f"{dicPlans[strId].strText} ends")
            for strId, objMark in self.dicMarks.items()
            if objMark.dblUntil and strId in dicPlans
        ]
        return tuple(sorted(lstNext))

    def _plans(self) -> list[PlanSettings]:
        """The entries that are turned on."""
        return [objPlan for objPlan in self.objEngine.settings.objTimetable.lstPlans if objPlan.blnOn and objPlan.strId]

    def _game(self, objPlan: PlanSettings) -> GameServer | None:
        """The server of another game that an entry is for."""
        objGames = self.objEngine.objFeatures.get("games") if objPlan.strServer else None
        return objGames.dicServers.get(objPlan.strServer) if objGames is not None else None

    def _online_for(self, objPlan: PlanSettings) -> int:
        """How many people are playing where an entry does something."""
        if objPlan.strServer:
            objServer = self._game(objPlan)
            return objServer.players if objServer is not None and objServer.objRunner.running else 0
        return self._online

    @property
    def _online(self) -> int:
        """How many people are playing."""
        objMetrics = self.objEngine.objSnapshot.objMetrics
        return objMetrics.intPlayers if objMetrics else 0

    # What is due

    def tick(self, dblNow: float) -> None:
        """Does what is due. Only one thing can be done at a time, so the others wait for their turn."""
        blnWorld = self.objEngine.objWorld is not None
        lstPlans = [objPlan for objPlan in self._plans() if blnWorld or objPlan.strServer]
        with asked_by(NAME):
            if blnWorld:
                self._restart_owed()
                self._end_events(dblNow, {objPlan.strId: objPlan for objPlan in lstPlans})
            for objPlan in lstPlans:
                self._look(objPlan, dblNow)
        setKnown = {objPlan.strId for objPlan in lstPlans}
        for dicAny in (self.dicDue, self._dicWaiting, self._dicNewest, self._dicAsking):
            for strId in dicAny.keys() - setKnown:
                del dicAny[strId]
        if setGone := {strId for strId, objMark in self.dicMarks.items() if strId not in setKnown and not objMark.dblUntil}:
            for strId in setGone:
                del self.dicMarks[strId]
            self._save()
        self.tupNext = self._upcoming()

    def _mark(self, objPlan: PlanSettings, dblNow: float) -> Mark:
        """What is known about an entry. A new or a changed one counts from now."""
        strTimes = "|".join(
            (objPlan.strWhen, objPlan.strTime, ",".join(objPlan.lstDays), str(objPlan.intEveryMinutes), objPlan.strDate)
        )
        objMark = self.dicMarks.get(objPlan.strId)
        # A clock that was wrong and is right again must not leave an entry waiting for years.
        blnAhead = objMark is not None and objMark.dblFrom > dblNow + PATIENCE
        if objMark is None or objMark.strTimes != strTimes or blnAhead:
            objMark = Mark(dblNow, strTimes, dblUntil=objMark.dblUntil if objMark else 0.0)
            self.dicMarks[objPlan.strId] = objMark
            self._dicWaiting.pop(objPlan.strId, None)
            self._save()
        return objMark

    def _look(self, objPlan: PlanSettings, dblNow: float) -> None:
        """Sees if an entry is due and if it may be done now."""
        strId, objMark = objPlan.strId, self._mark(objPlan, dblNow)
        dblDue = schedule.next_plan(objPlan, objMark.dblFrom)
        if dblDue is None:
            self.dicDue.pop(strId, None)
            return
        self.dicDue[strId] = dblDue
        intOnline = self._online_for(objPlan)
        blnWarn = bool(intOnline) and objPlan.strDo in CLOSING and objPlan.strWho in ("always", "players")
        intWarn = objPlan.intWarnMinutes * 60 if blnWarn else 0
        if dblNow < dblDue - intWarn:
            return
        if strId not in self._dicWaiting:
            if dblNow - dblDue > MISSED and not objPlan.blnLate:
                self._finish(objPlan, dblDue, "The app was closed at that time.", blnFromNow=objPlan.strWhen == "every")
                return
            self._dicWaiting[strId] = dblNow
        if (objPlan.strWho == "empty" and intOnline) or (objPlan.strWho == "players" and not intOnline):
            self._finish(objPlan, dblDue, "Somebody was playing." if intOnline else "Nobody was playing.")
            return
        if objPlan.strWho == "wait" and intOnline:
            self._dicWaiting[strId] = dblNow  # Waiting for the players is not a failure.
            dblAfter = schedule.next_plan(objPlan, dblDue)
            if dblAfter is not None and dblNow >= dblAfter:
                self._finish(objPlan, dblDue, "Somebody was playing.")
            return
        if dblNow - self._dicWaiting[strId] > PATIENCE:
            strWhy = "Steam did not answer." if strId in self._dicAsking else "Something else was being done for two hours."
            self._finish(objPlan, dblDue, strWhy, blnTell=True)
            return
        # Whoever is online when it is already late still gets the whole warning.
        intSeconds = intWarn if dblNow > dblDue + 60 else max(0, round(dblDue - dblNow)) if intWarn else 0
        try:
            strNote = (
                self._do_for_game(objPlan, dblNow, intSeconds)
                if objPlan.strServer
                else self._do(objPlan, intSeconds, max(dblNow, dblDue))
            )
        except Held as excError:
            strNote = str(excError)
        except Busy:
            return
        except PROBLEMS as excError:
            self._finish(objPlan, dblDue, str(excError), blnTell=True)
            return
        if strNote is not None:
            self._finish(objPlan, dblDue, strNote)

    def _finish(
        self, objPlan: PlanSettings, dblDue: float, strNote: str = "", *, blnTell: bool = False, blnFromNow: bool = False
    ) -> None:
        """Remembers that an entry was done, or why it was not."""
        objMark, dblNow = self.dicMarks[objPlan.strId], time.time()
        if blnFromNow:
            objMark.dblFrom = dblNow
        else:
            # Times that passed in the meantime are not made up for one by one.
            dblNext = schedule.next_plan(objPlan, dblDue)
            objMark.dblFrom = dblNow if dblNext is not None and dblNext < dblNow else dblDue
        objMark.dblDone, objMark.strNote = max(dblDue, dblNow), strNote
        dblAfter = schedule.next_plan(objPlan, objMark.dblFrom)
        self.dicDue.pop(objPlan.strId, None)
        if dblAfter is not None:
            self.dicDue[objPlan.strId] = dblAfter
        self._dicWaiting.pop(objPlan.strId, None)
        self._dicNewest.pop(objPlan.strId, None)
        self._dicAsking.pop(objPlan.strId, None)
        self._save()
        if strNote and blnTell:
            self.objEngine.report_problem(f"{NAME}: {TITLES[objPlan.strDo]} was not done", strNote)
        elif strNote:
            self.objEngine.announce_event(Kind.NOTE, f"{NAME}: {TITLES[objPlan.strDo]} was left out", strNote)

    def _save(self) -> None:
        """Writes down what was done."""
        write_json(self._pthFile, {strId: to_row(objMark) for strId, objMark in self.dicMarks.items()})

    # What it does

    def _do(self, objPlan: PlanSettings, intSeconds: int, dblStart: float) -> str | None:
        """Does it. Returns nothing when it was done, why it was left out, or None to try again soon."""
        objEngine, blnRunning = self.objEngine, self.objEngine.objSnapshot.running
        match objPlan.strDo:
            case "restart" | "stop" | "save" | "say" | "command" if not blnRunning:
                return "The server was off."
            case "restart":
                objEngine.restart_server(intSeconds, strReason=NAME)
            case "stop":
                objEngine.stop_server(intSeconds)
            case "start":
                if not blnRunning:
                    objEngine.start_server()
            case "backup":
                objEngine.back_up("auto")
            case "program":
                if objPlan.strId in self._setBusy:
                    return "The last one is still running."
                self._setBusy.add(objPlan.strId)
                objEngine.background(lambda: self._run_program(objPlan.strId, Path(objPlan.strText)), "timetable")
            case "save" | "say" | "command":
                if objEngine.objSnapshot.enmLink is not Link.READY:
                    return None
                objEngine.background(lambda: self._tell_server(objPlan), "timetable")
            case "update":
                return self._update(objPlan, intSeconds)
            case "files":
                objEngine.install_server(intSeconds=intSeconds)
            case "season":
                objEngine.next_season(intSeconds=intSeconds)
            case "reset":
                objEngine.start_over(intSeconds)
            case "preset":
                self._start_event(objPlan, intSeconds, dblStart)
        return ""

    def _do_for_game(self, objPlan: PlanSettings, dblNow: float, intSeconds: int) -> str | None:
        """The same for a server of another game."""
        objServer = self._game(objPlan)
        if objServer is None:
            return "The server is not in the list any more, or other games are turned off."
        if objServer.objTask is not None:
            return None
        blnRunning = objServer.objRunner.running
        match objPlan.strDo:
            case "restart" | "stop" | "say" | "command" if not blnRunning:
                return "The server was off."
            case "restart" | "stop" | "update" if blnRunning:
                objServer.close_at(dblNow + intSeconds, objPlan.strDo)
            case "update":
                objServer.update()
            case "start":
                if not blnRunning:
                    objServer.want(True)
            case "backup":
                objServer.begin("Backing up", lambda objTask: objServer.copy_now(objTask, ""))
            case "say" | "command":
                self.objEngine.background(lambda: self._tell_game(objPlan, objServer), "timetable")
        return ""

    def _tell_game(self, objPlan: PlanSettings, objServer: GameServer) -> None:
        """What only takes a word to the running server."""
        try:
            (objServer.say if objPlan.strDo == "say" else objServer.tell)(objPlan.strText)
        except TalkError as excError:
            strName = objServer.objOwn.strName
            self.objEngine.report_problem(f"{strName}: {TITLES[objPlan.strDo]} was not done", str(excError))

    def _tell_server(self, objPlan: PlanSettings) -> None:
        """What only takes a word to the running server."""
        try:
            match objPlan.strDo:
                case "save":
                    self.objEngine.save_world()
                case "say":
                    self.objEngine.say(objPlan.strText)
                case "command":
                    self.objEngine.run_command(objPlan.strText)
        except PROBLEMS as excError:
            self.objEngine.report_problem(f"{NAME}: {TITLES[objPlan.strDo]} was not done", str(excError))

    def _run_program(self, strId: str, pthFile: Path) -> None:
        """Runs a program of the user in its own folder, out of the way of the game. It has an hour."""
        try:
            intCode, strOutput = run_long(own_command(pthFile), Task(NAME), pthFolder=pthFile.parent)
            if intCode:
                strLast = next((strLine.strip() for strLine in reversed(strOutput.splitlines()) if strLine.strip()), "")
                self.objEngine.report_problem(f"{NAME}: {pthFile.name} ended with code {intCode}", strLast[:300])
        except ProgramError as excError:
            self.objEngine.report_problem(f"{NAME}: {pthFile.name} was not run", str(excError))
        finally:
            self._setBusy.discard(strId)

    def _update(self, objPlan: PlanSettings, intSeconds: int) -> str | None:
        """Installs a newer Palworld. Nobody is disturbed when there is none."""
        objEngine, strId = self.objEngine, objPlan.strId
        if objEngine.settings.objServerUpdate.blnStay:
            return "The server stays on the version it has."
        if strId in self._dicNewest:
            strNewest, objLayout = self._dicNewest[strId], objEngine.objLayout
            if objLayout is not None and strNewest not in ("", objLayout.installed_build()):
                if objEngine.refused(strNewest):
                    return "The new version failed its test."
                objEngine.install_server(intSeconds=intSeconds)
            return ""
        if time.time() >= self._dicAsking.get(strId, 0.0):
            self._dicAsking[strId] = time.time() + AGAIN
            objEngine.background(lambda: self._ask_steam(strId), "timetable-update")
        return None

    def _ask_steam(self, strId: str) -> None:
        """Asks for the newest version. Without an answer it is asked again later."""
        objEngine = self.objEngine
        if not objEngine.lckSteamLock.acquire(timeout=60):
            return
        self._objTask = Task("Checking for updates")
        try:
            self._dicNewest[strId] = objEngine.steamcmd.latest_build(self._objTask)
        except (SteamError, Cancelled):
            return
        finally:
            self._objTask = None
            objEngine.lckSteamLock.release()
        self._dicAsking.pop(strId, None)
        objEngine.wake()

    # Events: other world settings for a while

    def _start_event(self, objPlan: PlanSettings, intSeconds: int, dblStart: float) -> None:
        """Changes the world settings, for good or for some hours, and restarts the server when it runs."""
        objEngine = self.objEngine
        if objEngine.busy:
            raise Busy("Something else is being done.")
        objPreset = presets.named(objEngine.objPaths.presets, objPlan.strText)
        if objPreset is None:
            raise LaunchError(f"There is no preset called {objPlan.strText}.")
        if objPlan.intHours:
            blnNow = objEngine.objLayers.put(_layer(objPlan.strId), objPlan.strText, objPreset.dicValues)
            self.dicMarks[objPlan.strId].dblUntil = dblStart + objPlan.intHours * 3600
        else:
            blnNow = objEngine.change_world_settings(objPreset.dicValues)
        objEngine.announce_event(Kind.NOTE, f"World settings changed: {objPlan.strText}", NAME)
        if not blnNow:
            self._tupOwed = intSeconds, objPlan.strText
            self._restart_owed()

    def _end_events(self, dblNow: float, dicPlans: dict[str, PlanSettings]) -> None:
        """Puts the normal settings back when an event is over. A deleted one ends too, but restarts nothing."""
        for strId, objMark in self.dicMarks.items():
            if not objMark.dblUntil or self.objEngine.busy:
                continue
            objPlan = dicPlans.get(strId)
            intWarn = objPlan.intWarnMinutes * 60 if objPlan and self._online else 0
            if objPlan is not None and dblNow < objMark.dblUntil - intWarn:
                continue
            strName = self.objEngine.objLayers.name(_layer(strId))
            try:
                blnNow = self.objEngine.objLayers.take(_layer(strId))
            except (Busy, *PROBLEMS):
                continue
            dblEnd, objMark.dblUntil = objMark.dblUntil, 0.0
            self._save()
            blnLater = not blnNow and objPlan is None
            strDetail = "The settings change at the next restart." if blnLater else ""
            self.objEngine.announce_event(Kind.NOTE, f"World settings are back to normal: {strName}", strDetail)
            if not blnNow and objPlan is not None:
                self._tupOwed = (intWarn if dblNow > dblEnd else min(intWarn, round(dblEnd - dblNow))), strName
                self._restart_owed()

    def _restart_owed(self) -> None:
        """New world settings only count after a restart. It waits here while something else is being done."""
        if self._tupOwed is None:
            return
        if self.objEngine.objSnapshot.running:
            try:
                self.objEngine.restart_server(self._tupOwed[0] if self._online else 0, strReason=self._tupOwed[1])
            except Held:
                pass  # It is paused. The next start brings the new settings anyway.
            except Busy:
                return
            except PROBLEMS:
                pass
        self._tupOwed = None

    def stop(self) -> None:
        """Ends every event when the feature is switched off, not when the app closes."""
        if (objTask := self._objTask) is not None:
            objTask.cancel()
        if not self.objEngine.objFeatures.is_on("timetable") and self.objEngine.objWorld is not None:
            self._end_events(time.time(), {})


def _layer(strId: str) -> str:
    """The name of an event among the borrowed settings."""
    return f"plan.{strId}"


def create(objEngine: Engine) -> Timetable:
    """Makes this feature for the engine."""
    return Timetable(objEngine)
