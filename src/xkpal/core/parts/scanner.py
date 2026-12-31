"""Has files looked at by the virus scanners the user chose: what arrives, and the server folder from time to time."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .. import text
from ..download import Arrival, DownloadError, HeldBack
from ..events import Kind, Level
from ..features import BaseRuntime
from ..files import fingerprint, from_row, read_json, to_row, write_json
from ..heldback import Held, ScanChanged
from ..scanners import Answer, ClamAv, Defender, OtherAntivirus, Said, Scanner, ScannerError, Threat, VirusTotal
from ..tasks import Cancelled, Task

if TYPE_CHECKING:
    from ..engine import Engine

logApp = logging.getLogger(__name__)

DAY = 86400
KEPT = 30  # Files in the list of what was looked at.
RENEW_AFTER = DAY  # How old ClamAV's list of viruses may get before a new one is fetched.
SECRET = "virustotal_key"  # noqa: S105 (The name it is kept under, not the key.)


@dataclass(slots=True)
class Looked:
    """One file that was looked at, for the list on the page."""

    strName: str
    lstSaid: list[list[str]]
    blnHeld: bool = False
    dblAt: float = field(default_factory=time.time)


@dataclass(slots=True)
class Finding:
    """A file in the server folder that a scanner warns about."""

    strPath: str
    strThreat: str
    strScanner: str
    strSha256: str = ""
    strMore: str = ""


def held_back(lstSaid: Sequence[Said], blnHoldUnsure: bool) -> bool:
    """One warning is enough. With no clear answer at all, the user's choice counts."""
    if any(objSaid.strAnswer == Answer.FOUND for objSaid in lstSaid):
        return True
    return blnHoldUnsure and all(objSaid.strAnswer == Answer.UNSURE for objSaid in lstSaid)


def in_words(lstSaid: Sequence[Said]) -> str:
    """What the scanners said, in one line."""
    dicPlain = {Answer.CLEAN: "found nothing", Answer.FOUND: "warns", Answer.UNSURE: "is not sure"}
    return " ".join(
        f"{objSaid.strScanner} {dicPlain[Answer(objSaid.strAnswer)]}{f': {objSaid.strWords}' if objSaid.strWords else ''}"
        + ("" if objSaid.strWords.endswith(".") else ".")
        for objSaid in lstSaid
    )


class VirusScanner(BaseRuntime):
    """Stands between what arrives and the server."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what the last look at the server folder found."""
        super().__init__(objEngine)
        self.objClam = ClamAv(objEngine.objPaths.tools)
        self._objLookUp = VirusTotal()
        self._pthFile = objEngine.objPaths.pthRoot / "scan.json"
        self._lckScan = threading.Lock()  # One look at a time, because each needs a lot of memory.
        self.objTask: Task | None = None  # The look at the server folder, while it runs.
        self._dblRenewTriedAt = 0.0
        varRaw = read_json(self._pthFile)
        dicRaw = varRaw if isinstance(varRaw, dict) else {}
        self.dblLast = float(dicRaw.get("last") or 0)
        self.strLast = str(dicRaw.get("words") or "")
        self.lstFindings = self._rows(Finding, dicRaw.get("findings"))
        self.lstLooked: deque[Looked] = deque(self._rows(Looked, dicRaw.get("looked")), KEPT)

    @staticmethod
    def _rows[T](cls: type[T], varRows: object) -> list[T]:
        """Reads the rows that can still be understood."""
        lstRead = []
        for varRow in varRows if isinstance(varRows, list) else []:
            try:
                lstRead.append(from_row(cls, varRow))
            except TypeError:
                continue
        return lstRead

    # Coming and going

    def start(self) -> None:
        """Takes its place in front of everything that arrives."""
        self.objEngine.objTransfers.fncInspect = self.arrived
        self.objEngine.fncCheckOwn = self.check_own

    def stop(self) -> None:
        """Steps aside again."""
        self.objEngine.objTransfers.fncInspect = None
        self.objEngine.fncCheckOwn = None
        if self.objTask is not None:
            self.objTask.cancel()

    def tick(self, dblNow: float) -> None:
        """Keeps ClamAV's list fresh, and looks at the server folder when it is time."""
        objChoice = self.objEngine.settings.objScanner
        if self.objTask is not None or self.objEngine.busy:
            return
        blnOld = objChoice.blnClam and self.objClam.folder() is not None and not self.objClam.renews_itself
        if blnOld and dblNow - max(self.objClam.signs_from(), self._dblRenewTriedAt) > RENEW_AFTER:
            self._dblRenewTriedAt = dblNow
            self.objEngine.background(self._renew, "virus list", blnHeavy=True)
        elif objChoice.intEveryDays and dblNow - self.dblLast > objChoice.intEveryDays * DAY:
            self.scan_server()

    def _renew(self) -> None:
        """Fetches the newest list of viruses."""
        with self._lckScan:
            try:
                self.objClam.renew(Task("Virus list"))
            except ScannerError as excError:
                logApp.warning("ClamAV's list of viruses was not renewed: %s", excError)
        self._news()

    def _news(self) -> None:
        """Tells the window that there is something new."""
        self.objEngine.objBus.publish(ScanChanged())

    def _save(self) -> None:
        """Writes down what was found."""
        write_json(
            self._pthFile,
            {
                "last": self.dblLast,
                "words": self.strLast,
                "findings": [to_row(objItem) for objItem in self.lstFindings],
                "looked": [to_row(objItem) for objItem in self.lstLooked],
            },
            blnPrivate=True,
        )

    # Asking the scanners

    @property
    def _lstChosen(self) -> list[Scanner]:
        """The scanners on this computer that the user chose."""
        objChoice = self.objEngine.settings.objScanner
        lstAll = [(objChoice.blnDefender, Defender()), (objChoice.blnOther, OtherAntivirus())]
        return [objOne for blnOn, objOne in [*lstAll, (objChoice.blnClam, self.objClam)] if blnOn]

    def _ask_online(self, strSha256: str, objTask: Task) -> Said:
        """What VirusTotal knows about a file."""
        try:
            strKey = self.objEngine.objSecrets.get(SECRET)
            intEngines = self.objEngine.settings.objScanner.intEngines
            return self._objLookUp.look_up(strSha256, strKey, intEngines, objTask)
        except ScannerError as excError:
            return Said(self._objLookUp.strName, Answer.UNSURE, str(excError))

    def judge(self, pthFile: Path, strSha256: str, objTask: Task) -> list[Said]:
        """Asks every chosen scanner about one file."""
        lstSaid = []
        with self._lckScan:
            for objScanner in self._lstChosen:
                try:
                    lstFound = objScanner.scan([pthFile], objTask)
                    strNames = ", ".join(dict.fromkeys(objThreat.strName for objThreat in lstFound))
                    lstSaid.append(Said(objScanner.strName, Answer.FOUND if lstFound else Answer.CLEAN, strNames))
                except ScannerError as excError:
                    lstSaid.append(Said(objScanner.strName, Answer.UNSURE, str(excError)))
        if self.objEngine.settings.objScanner.blnLookUp:
            lstSaid.append(self._ask_online(strSha256, objTask))
        return lstSaid

    def look_into(self, pthFolder: Path) -> list[tuple[str, str, str]]:
        """Asks the scanners on this computer about files the app unpacked: the file, the scanner, and what it says.

        VirusTotal is not asked. It knows whole files that others have sent in, and an unpacked world is not one.
        """
        lstFound = []
        for objScanner in self._lstChosen:
            try:
                with self._lckScan:
                    lstThreats = objScanner.scan([pthFolder], Task("Scanning the saves"))
            except ScannerError as excError:
                logApp.info("%s could not look at the saves: %s", objScanner.strName, excError)
                continue
            lstFound += [(objThreat.pthFile.name, objScanner.strName, objThreat.strName) for objThreat in lstThreats]
        return lstFound

    def _look(self, pthFile: Path, strName: str, objTask: Task) -> list[Said]:
        """Looks at a file and writes down the answers. Raises HeldBack when it may not be used."""
        try:
            strSha256 = fingerprint(pthFile)
            if self.objEngine.objHeld.trusted(strSha256):
                return []
            lstSaid = self.judge(pthFile, strSha256, objTask)
            blnGone = not pthFile.exists()
        except OSError as excError:
            logApp.warning("Could not look at %s", strName, exc_info=True)
            raise DownloadError("The file could not be opened to look at it. An antivirus may have closed it.") from excError
        blnHeld = blnGone or held_back(lstSaid, self.objEngine.settings.objScanner.blnHoldUnsure)
        lstRows = [[objSaid.strScanner, objSaid.strAnswer, objSaid.strWords] for objSaid in lstSaid]
        self.lstLooked.append(Looked(strName, lstRows, blnHeld))
        self._save()
        self._news()
        if blnGone:
            raise DownloadError("The antivirus of this computer took the file away. Its own window says why.")
        return lstSaid

    def _warn(self, strName: str, lstSaid: Sequence[Said], strMore: str) -> str:
        """Tells the user about a suspicious file. Returns the same in one sentence."""
        strWords = in_words([objSaid for objSaid in lstSaid if objSaid.strAnswer != Answer.CLEAN])
        self.objEngine.announce_event(Kind.THREAT, f"{strName} was quarantined", f"{strWords} {strMore}", Level.WARNING)
        return f"It was quarantined. {strWords}"

    def arrived(self, objArrival: Arrival) -> None:
        """Looks at a file that was downloaded or uploaded. A suspicious one goes to the closed folder."""
        objChoice = self.objEngine.settings.objScanner
        if not objChoice.blnDownloads:
            return
        lstSaid = self._look(objArrival.pthFile, objArrival.strName, Task(objArrival.strName))
        if not held_back(lstSaid, objChoice.blnHoldUnsure):
            return
        self.objEngine.objHeld.add(
            objArrival.pthFile,
            objArrival.strName,
            objArrival.strFrom,
            [[objSaid.strScanner, objSaid.strAnswer, objSaid.strWords] for objSaid in lstSaid],
            strTarget=objArrival.strTarget,
            strThen=objArrival.strThen,
            strBy=objArrival.strBy,
        )
        self._news()
        raise HeldBack(self._warn(objArrival.strName, lstSaid, "It waits on the Protection page for your decision."))

    def check_own(self, pthFile: Path) -> None:
        """Looks at a file the user picked. It stays where it is, but is not put in the server."""
        if not self.objEngine.settings.objScanner.blnDownloads:
            return
        lstSaid = self._look(pthFile, pthFile.name, Task(pthFile.name))
        if held_back(lstSaid, self.objEngine.settings.objScanner.blnHoldUnsure):
            strWords = in_words([objSaid for objSaid in lstSaid if objSaid.strAnswer != Answer.CLEAN])
            raise HeldBack(f"{pthFile.name} was not added. {strWords}")

    def let_through(self, objHeld: Held) -> str:
        """Puts a held file where it was going, and does with it what was asked. Returns what happened, in words."""
        pthTarget = self.objEngine.objHeld.let_through(objHeld)
        self._news()
        fncThen = self.objEngine.objTransfers.dicThen.get(objHeld.strThen)
        if pthTarget is None:
            return f"{objHeld.strName} is trusted now. Start again what needed it."
        if fncThen is not None:
            fncThen(pthTarget)
        return f"{objHeld.strName} is back in its place."

    # The server folder

    def places(self) -> list[Path]:
        """What is worth looking at: programs and mods. The game's own large files are checked by Steam."""
        lstPlaces = [self.objEngine.objTransfers.folder]
        if (objLayout := self.objEngine.objLayout) is not None:
            lstPlaces += [
                objLayout.binaries,
                objLayout.pthRoot / "Engine" / "Binaries",
                objLayout.mods,
                objLayout.paks / "~mods",
                objLayout.paks / "LogicMods",
            ]
        return [pthPlace for pthPlace in lstPlaces if pthPlace.is_dir()]

    def scan_server(self) -> Task | None:
        """Looks at the server folder in the background. Nothing found there is moved without asking."""
        if self.objTask is not None or not self._lstChosen:
            return None
        self.objTask = Task("Scanning the server folder", lambda _objTask: self._news())
        self.objEngine.background(self._scan_server, "virus scan", blnHeavy=True)
        self._news()
        return self.objTask

    def _scan_server(self) -> None:
        """The look itself."""
        objTask = self.objTask
        assert objTask is not None
        dicFound: dict[Path, Finding] = {}
        lstUnsure = []
        dblStart = time.time()
        try:
            for objScanner in self._lstChosen:
                objTask.update(f"{objScanner.strName} is scanning")
                try:
                    with self._lckScan:
                        lstThreats = objScanner.scan(self.places(), objTask)
                    self._collect(dicFound, lstThreats, objScanner.strName)
                except ScannerError as excError:
                    lstUnsure.append(f"{objScanner.strName} could not scan everything. {excError}")
            if self.objEngine.settings.objScanner.blnLookUp:
                for objFinding in dicFound.values():
                    objTask.update("Asking VirusTotal for a second opinion")
                    objFinding.strMore = self._ask_online(objFinding.strSha256, objTask).strWords
            self.lstFindings = list(dicFound.values())
            self.dblLast = time.time()
            strFound = text.count(len(dicFound), "warning") if dicFound else "Nothing was found"
            self.strLast = " ".join([f"{strFound}. It took {text.duration(self.dblLast - dblStart)}.", *lstUnsure])
            self._save()
        except Cancelled:
            return
        finally:
            self.objTask = None
            objTask.objFinished.set()
            self._news()
        if dicFound:
            strNames = ", ".join(pthFile.name for pthFile in list(dicFound)[:5])
            self.objEngine.announce_event(
                Kind.THREAT,
                "A virus scanner warns about the server folder",
                f"{strNames}. Nothing was changed. The Protection page shows what you can do.",
                Level.WARNING,
            )

    def _collect(self, dicFound: dict[Path, Finding], lstThreats: Sequence[Threat], strScanner: str) -> None:
        """Adds what one scanner found, one line for each file, without those the user trusts."""
        for objThreat in lstThreats:
            if objThreat.pthFile in dicFound:
                dicFound[objThreat.pthFile].strScanner += f", {strScanner}"
                continue
            try:
                strSha256 = fingerprint(objThreat.pthFile)
            except OSError:
                strSha256 = ""
            if not self.objEngine.objHeld.trusted(strSha256):
                dicFound[objThreat.pthFile] = Finding(str(objThreat.pthFile), objThreat.strName, strScanner, strSha256)

    def hold(self, objFinding: Finding) -> None:
        """Moves a file out of the server folder into the closed folder. It can go back later."""
        pthFile = Path(objFinding.strPath)
        lstSaid = [[strName, Answer.FOUND, objFinding.strThreat] for strName in objFinding.strScanner.split(", ")]
        self.objEngine.objHeld.add(pthFile, pthFile.name, str(pthFile.parent), lstSaid, strTarget=str(pthFile))
        self._drop(objFinding)

    def leave(self, objFinding: Finding) -> None:
        """Trusts a file in the server folder from now on."""
        self.objEngine.objHeld.trust(objFinding.strSha256)
        self._drop(objFinding)

    def _drop(self, objFinding: Finding) -> None:
        """Takes a line off the list of warnings."""
        self.lstFindings = [objItem for objItem in self.lstFindings if objItem is not objFinding]
        self._save()
        self._news()


create = VirusScanner
