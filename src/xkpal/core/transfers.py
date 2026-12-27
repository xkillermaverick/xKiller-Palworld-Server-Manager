"""One list of everything that is downloaded or uploaded: the queue, the speed, pausing, and what came before."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from .download import Arrival, DownloadError, HeldBack, Meter, download, forget_part
from .files import from_row, read_json, to_row, write_json
from .tasks import Cancelled, Task

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

KEPT = 100  # Finished transfers in the history.
NEWS = 0.25  # Seconds between two messages about progress.


class Stage(StrEnum):
    """How far a transfer is."""

    WAITING = "waiting"
    MOVING = "moving"
    PAUSED = "paused"
    CHECKING = "checking"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


OVER = (Stage.DONE, Stage.FAILED, Stage.CANCELLED)


@dataclass(frozen=True, slots=True)
class TransfersChanged:
    """Sent when something in the list changed."""


@dataclass(slots=True)
class Order:
    """What to download, in a form that can be saved, so it can carry on after the app was closed."""

    strName: str
    strUrl: str
    strTarget: str
    strSha256: str = ""
    intSize: int = 0
    # What to do with the file: a name from Transfers.dicThen, or nothing to only keep it.
    strThen: str = ""
    # The address holds a personal key, so it is never written to disk.
    blnSecret: bool = False
    strBy: str = ""


@dataclass(slots=True)
class Record:
    """One line of the list and of the history."""

    strId: str
    strName: str
    strPlace: str
    blnUp: bool = False
    strStage: str = Stage.WAITING
    intDone: int = 0
    intTotal: int = 0
    strProblem: str = ""
    strSha256: str = ""
    strFile: str = ""
    strBy: str = ""
    dblStarted: float = 0.0
    dblEnded: float = 0.0


class Transfer(Meter):
    """One transfer. It counts the bytes, and holds them back while it is paused or too fast."""

    def __init__(self, objList: Transfers, objRecord: Record, objTask: Task, objOrder: Order | None = None) -> None:
        """Starts a line in the list. Only an order can be tried again."""
        super().__init__()
        self.blnRunning = False  # Has a thread of its own.
        self._objList, self.objRecord, self.objTask, self.objOrder = objList, objRecord, objTask, objOrder
        self._tupSpeed = (0.0, 0)  # When the measuring began, and how much was there then.
        self.dblSpeed = 0.0

    @property
    def over(self) -> bool:
        """Says if it has ended, well or not."""
        return self.objRecord.strStage in OVER

    @property
    def seconds_left(self) -> float | None:
        """How long it still takes at this speed, if that can be said."""
        intLeft = self.objRecord.intTotal - self.objRecord.intDone
        return intLeft / self.dblSpeed if self.objRecord.intTotal and self.dblSpeed > 1 and intLeft >= 0 else None

    def set_stage(self, enmStage: Stage) -> None:
        """Moves on to the next stage."""
        self.objRecord.strStage = enmStage
        if enmStage in OVER:
            self.objRecord.dblEnded = time.time()
        if enmStage is not Stage.MOVING:
            self.dblSpeed, self._tupSpeed = 0.0, (0.0, 0)
        self._objList.changed(blnNow=True)

    # Called while the bytes move

    def begin(self, intDone: int, intTotal: int) -> None:
        """The other side answered: this much is here already, and this much there is."""
        self.objRecord.intDone, self.objRecord.intTotal = intDone, intTotal
        self._tupSpeed = (time.monotonic(), intDone)
        if self.objRecord.strStage != Stage.PAUSED:
            self.set_stage(Stage.MOVING)

    def moved(self, intBytes: int) -> None:
        """Counts bytes, measures the speed, and waits when the limit is reached."""
        self.objRecord.intDone += intBytes
        dblNow = time.monotonic()
        dblSince, intThen = self._tupSpeed
        if dblNow - dblSince >= 1:
            dblFresh = (self.objRecord.intDone - intThen) / (dblNow - dblSince)
            # Smoothed, so that the time left does not jump about.
            self.dblSpeed = dblFresh if not self.dblSpeed else self.dblSpeed * 0.6 + dblFresh * 0.4
            self._tupSpeed = (dblNow, self.objRecord.intDone)
        self._objList.hold_back(intBytes, self.objTask)
        self._objList.changed()

    def checking(self) -> None:
        """All bytes are here. What follows is the check of the file."""
        self.set_stage(Stage.CHECKING)

    # What people do with it

    def pause(self) -> None:
        """Stops moving bytes until carry_on."""
        if not self.over and self.objRecord.strStage != Stage.CHECKING:
            self.objGo.clear()
            self.set_stage(Stage.PAUSED)

    def carry_on(self) -> None:
        """Goes on where it stopped."""
        if self.objRecord.strStage == Stage.PAUSED:
            self.set_stage(Stage.WAITING)
            if self.objOrder is None:
                self.objGo.set()
            # An order waits until there is room for it again.
            self._objList.pump()

    def cancel(self) -> None:
        """Ends it for good."""
        self.objTask.cancel()
        self.objGo.set()
        if not self.blnRunning and self.objOrder is not None:
            self._objList.drop(self)


class Transfers:
    """The list. Downloads people ask for wait their turn; those of a running job go first."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what was left unfinished, and the history."""
        self._objEngine = objEngine
        self._pthFile = objEngine.objPaths.pthRoot / "transfers.json"
        self._lckGuard = threading.RLock()
        self._dblToldAt = 0.0
        self._dblFreeAt = 0.0
        self._blnClosing = False
        self.lstItems: list[Transfer] = []
        self.lstPast: list[Record] = []
        # What can happen with a finished file. Features add theirs here.
        self.dicThen: dict[str, Callable[[Path], None]] = {}
        # Looks at every file before it is used, and raises DownloadError to refuse it.
        self.fncInspect: Callable[[Arrival], None] | None = None
        self._load()

    @property
    def folder(self) -> Path:
        """Where downloads are kept."""
        strFolder = self._objEngine.settings.objTransfers.strFolder.strip()
        return Path(strFolder) if strFolder else self._objEngine.objPaths.downloads

    def inspect(self, objArrival: Arrival) -> None:
        """Has a file looked at before it is used, when a virus scanner is chosen."""
        if self.fncInspect is not None:
            self.fncInspect(objArrival)

    # Saving

    def _load(self) -> None:
        """Reads the file. Unfinished downloads wait until someone lets them carry on."""
        varRaw = read_json(self._pthFile)
        dicRaw = varRaw if isinstance(varRaw, dict) else {}
        for varRow in dicRaw.get("past") or []:
            try:
                self.lstPast.append(from_row(Record, varRow))
            except TypeError:
                continue
        for varRow in dicRaw.get("open") or []:
            try:
                objOrder, objRecord = from_row(Order, varRow["order"]), from_row(Record, varRow["record"])
            except (KeyError, TypeError):
                continue
            objItem = self._new(objRecord, objOrder)
            objItem.objGo.clear()
            objRecord.strStage = Stage.PAUSED
            self.lstItems.append(objItem)

    def save(self) -> None:
        """Writes the list down."""
        with self._lckGuard:
            lstOpen = [
                {"order": to_row(objItem.objOrder), "record": to_row(objItem.objRecord)}
                for objItem in self.lstItems
                if objItem.objOrder is not None and not objItem.objOrder.blnSecret
            ]
            dicAll = {"open": lstOpen, "past": [to_row(objRecord) for objRecord in self.lstPast]}
        try:
            write_json(self._pthFile, dicAll)
        except OSError:
            logApp.warning("Could not save the list of transfers", exc_info=True)

    # News

    def changed(self, *, blnNow: bool = False) -> None:
        """Tells the window, but not at every byte."""
        dblNow = time.monotonic()
        if blnNow or dblNow - self._dblToldAt >= NEWS:
            self._dblToldAt = dblNow
            self._objEngine.objBus.publish(TransfersChanged())

    def hold_back(self, intBytes: int, objTask: Task) -> None:
        """Waits as long as the speed limit asks for. All transfers share the one limit."""
        intLimit = self._objEngine.settings.objTransfers.intKbPerSecond * 1024
        if not intLimit:
            return
        with self._lckGuard:
            dblNow = time.monotonic()
            self._dblFreeAt = max(self._dblFreeAt, dblNow) + intBytes / intLimit
            dblWait = self._dblFreeAt - dblNow
        if dblWait > 0.02:
            objTask.sleep(dblWait)

    # Adding

    def _new(self, objRecord: Record, objOrder: Order | None, objTask: Task | None = None) -> Transfer:
        """A line for the list."""
        return Transfer(self, objRecord, objTask or Task(objRecord.strName), objOrder)

    def watch(self, strName: str, strPlace: str, objTask: Task, *, blnUp: bool = False, strBy: str = "") -> Transfer:
        """Puts something in the list that somebody else moves. It does not wait for its turn."""
        objRecord = Record(uuid.uuid4().hex, strName, strPlace, blnUp, strBy=strBy, dblStarted=time.time())
        objItem = self._new(objRecord, None, objTask)
        with self._lckGuard:
            self.lstItems.append(objItem)
        self.changed(blnNow=True)
        return objItem

    def end(self, objItem: Transfer, excProblem: BaseException | None = None, pthFile: Path | None = None) -> None:
        """Moves a transfer to the history, with how it ended."""
        objRecord = objItem.objRecord
        if isinstance(excProblem, Cancelled):
            enmStage = Stage.CANCELLED
        elif excProblem is not None:
            enmStage, objRecord.strProblem = Stage.FAILED, str(excProblem) or "It did not finish."
        else:
            enmStage = Stage.DONE
        # A file that was only needed for a moment is gone by now, so there is nothing to show.
        objRecord.strFile = str(pthFile) if pthFile is not None else ""
        with self._lckGuard:
            # A failed order stays in the list, because it can be tried again. One that was held back did arrive.
            blnOver = objItem.objOrder is None or enmStage is not Stage.FAILED or isinstance(excProblem, HeldBack)
            if objItem in self.lstItems and blnOver:
                self.lstItems.remove(objItem)
                self.lstPast = [*self.lstPast, objRecord][-KEPT:]
        objItem.set_stage(enmStage)
        self.save()

    def add(self, objOrder: Order) -> Transfer:
        """Puts a download in the queue."""
        if not objOrder.strUrl.lower().startswith("https://"):
            raise DownloadError("Downloads must use a secure https address.")
        objRecord = Record(
            uuid.uuid4().hex,
            objOrder.strName,
            urlsplit(objOrder.strUrl).hostname or "",
            intTotal=objOrder.intSize,
            strBy=objOrder.strBy,
            dblStarted=time.time(),
        )
        objItem = self._new(objRecord, objOrder)
        with self._lckGuard:
            self.lstItems.append(objItem)
        self.save()
        self.pump()
        return objItem

    def again(self, objItem: Transfer) -> None:
        """Tries a failed download once more. What was already here is used."""
        if objItem.objOrder is None or objItem.objRecord.strStage != Stage.FAILED:
            return
        objItem.objTask = Task(objItem.objRecord.strName)
        objItem.objRecord.strProblem = ""
        objItem.set_stage(Stage.WAITING)
        self.pump()

    def drop(self, objItem: Transfer) -> None:
        """Takes a download out of the list, with the piece of it that was here."""
        if objItem.objOrder is not None:
            forget_part(Path(objItem.objOrder.strTarget))
        if objItem.over:
            with self._lckGuard:
                if objItem in self.lstItems:
                    self.lstItems.remove(objItem)
            self.save()
            self.changed(blnNow=True)
        else:
            self.end(objItem, Cancelled())
        self.pump()

    def forget(self) -> None:
        """Empties the history. The files stay."""
        with self._lckGuard:
            self.lstPast = []
        self.save()
        self.changed(blnNow=True)

    # Moving

    def pump(self) -> None:
        """Starts the next downloads, up to the number that may run at once."""
        with self._lckGuard:
            intMoving = sum(
                objItem.objOrder is not None and objItem.objRecord.strStage in (Stage.MOVING, Stage.CHECKING)
                for objItem in self.lstItems
            )
            for objItem in self.lstItems:
                if intMoving >= self._objEngine.settings.objTransfers.intAtOnce:
                    break
                # One that was paused halfway still has its own thread, which goes on by itself.
                if objItem.objOrder is not None and objItem.objRecord.strStage == Stage.WAITING:
                    intMoving += 1
                    objItem.objRecord.strStage = Stage.MOVING
                    objItem.objGo.set()
                    if not objItem.blnRunning:
                        objItem.blnRunning = True
                        self._objEngine.background(lambda objItem=objItem: self._run(objItem), "download")
        self.changed(blnNow=True)

    def _run(self, objItem: Transfer) -> None:
        """Downloads one file and does with it what was asked."""
        objOrder = objItem.objOrder
        assert objOrder is not None
        pthTarget = Path(objOrder.strTarget)
        try:
            download(
                objOrder.strUrl,
                pthTarget,
                objItem.objTask,
                strSha256=objOrder.strSha256,
                intSize=objOrder.intSize,
                intLimit=20 * 1024**3,
                objMeter=objItem,
                blnKeepPart=True,
                fncInspect=lambda pthFile, _pthTarget: self.inspect(
                    Arrival(
                        pthFile,
                        objOrder.strName,
                        objItem.objRecord.strPlace,
                        objOrder.strTarget,
                        objOrder.strThen,
                        objOrder.strBy,
                    )
                ),
            )
            fncThen = self.dicThen.get(objOrder.strThen)
            if fncThen is not None:
                fncThen(pthTarget)
        except Exception as excError:  # The list shows it; nothing here may end the app.
            if not isinstance(excError, (Cancelled, DownloadError, OSError, ValueError)):
                logApp.exception("A download failed unexpectedly")
            objItem.blnRunning = False
            if self._blnClosing:
                return
            if isinstance(excError, Cancelled):
                forget_part(pthTarget)
            self.end(objItem, excError)
        else:
            objItem.blnRunning = False
            self.end(objItem, None, pthTarget)
        self.pump()

    def close(self) -> None:
        """The app closes: downloads stop where they are and can carry on later."""
        self._blnClosing = True
        self.save()
        for objItem in list(self.lstItems):
            objItem.objTask.cancel()


def free_name(pthFolder: Path, strName: str) -> Path:
    """A file name that is not taken yet, made only of harmless letters."""
    strPlain = "".join(strLetter if strLetter.isalnum() or strLetter in " ._-()+" else "_" for strLetter in strName)
    strPlain = strPlain.strip(" .")[-120:] or "download"
    pthTarget, intNumber = pthFolder / strPlain, 1
    while pthTarget.exists() or pthTarget.with_name(pthTarget.name + ".part").exists():
        intNumber += 1
        pthTarget = pthFolder / f"{Path(strPlain).stem} ({intNumber}){Path(strPlain).suffix}"
    return pthTarget
