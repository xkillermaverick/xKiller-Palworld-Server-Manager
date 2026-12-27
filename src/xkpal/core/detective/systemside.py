"""Asks the computer what it noticed around the time of a crash.

Windows has its event log, Linux its journal and a Mac a folder with reports. None of them needs
administrator rights for the parts that are read here, and what cannot be read is left out.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from ..layout import MAC, WINDOWS
from ..text import size
from . import Facts, Note
from .gameside import modules_of

logApp = logging.getLogger(__name__)

# The names of the parts of Windows that write about the things below.
_FAULT, _HANG = "Application Error", "Application Hang"
_SHORT = "Microsoft-Windows-Resource-Exhaustion-Detector"
_POWER, _RESTART = "Microsoft-Windows-Kernel-Power", "User32"
_HARDWARE = "Microsoft-Windows-WHEA-Logger"
_DISKS = {"disk": (7, 11, 51, 153, 154), "Ntfs": (55, 98), "Microsoft-Windows-Ntfs": (55, 98)}
_SERVER = re.compile(r"palserver", re.IGNORECASE)


def ask(lstCommand: Sequence[str], dblTimeout: float = 20.0) -> str:
    """Runs a program of the system and returns what it said, or nothing."""
    try:
        objDone = subprocess.run(
            list(lstCommand),
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=dblTimeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as excError:
        logApp.info("%s could not be asked: %s", lstCommand[0], excError)
        return ""
    return objDone.stdout.decode("utf-8", errors="replace")


# Windows


def _events(strLog: str, strWanted: str, intSeconds: int, fncAsk: Callable[..., str]) -> list[tuple[str, int, list[str]]]:
    """The newest events of a log: who wrote it, its number and its values. The values are the same in every language."""
    strQuery = f"*[System[({strWanted}) and TimeCreated[timediff(@SystemTime) <= {intSeconds * 1000}]]]"
    strText = fncAsk(["wevtutil", "qe", strLog, f"/q:{strQuery}", "/f:xml", "/rd:true", "/c:20", "/uni:false"])
    lstFound = []
    for strEvent in re.findall(r"<Event\b.*?</Event>", strText, re.DOTALL):
        mchWho = re.search(r"<Provider Name=['\"]([^'\"]+)", strEvent)
        mchNumber = re.search(r"<EventID[^>]*>(\d+)", strEvent)
        if mchWho and mchNumber:
            # Most events keep their values in "Data". The one about memory names programs with "Name".
            lstValues = re.findall(r"<Data[^>/]*>([^<]*)</Data>|<Data[^>]*/>", strEvent)
            lstValues += re.findall(r"<Name>([^<]*)</Name>", strEvent)
            lstFound.append((mchWho[1], int(mchNumber[1]), lstValues))
    return lstFound


def _windows(objFacts: Facts, intSeconds: int, fncAsk: Callable[..., str]) -> None:
    """The Windows event log."""
    strFaults = f"Provider[@Name='{_FAULT}'] or Provider[@Name='{_HANG}']"
    for strWho, _, lstValues in _events("Application", strFaults, intSeconds, fncAsk):
        if not lstValues or not _SERVER.search(lstValues[0]):
            continue
        if strWho == _HANG:
            objFacts.lstNotes.append(Note("Windows event log", "The server stopped reacting and was closed.", "hang"))
        elif len(lstValues) > 6:
            strModule = Path(lstValues[3].replace("\\", "/")).stem
            objFacts.lstNotes.append(
                Note("Windows event log", f"It failed in {lstValues[3]} with code 0x{lstValues[6].removeprefix('0x')}.")
            )
            objFacts.lstModules = [
                *modules_of(f"{strModule} 0x0 + 0"),
                *(strName for strName in objFacts.lstModules if strName != strModule),
            ]
            with contextlib.suppress(ValueError):
                objFacts.intCode = objFacts.intCode or int(lstValues[6], 16)
    lstNames = [_SHORT, _HARDWARE, *_DISKS]
    strWanted = " or ".join(f"Provider[@Name='{strName}']" for strName in lstNames)
    setSaid: set[str] = set()
    for strWho, intNumber, lstValues in _events("System", strWanted, intSeconds, fncAsk):
        strMark = strText = ""
        if strWho == _SHORT and intNumber == 2004:
            strMark, strText = "memory", "Windows was running out of memory."
            lstBig = [strValue for strValue in lstValues if strValue.lower().endswith(".exe")]
            if lstBig:
                strText += f" The largest programs were {', '.join(lstBig[:3])}."
        elif strWho == _HARDWARE:
            strMark, strText = "hardware", "The processor, memory or a card reported an error of its own."
        elif intNumber in _DISKS.get(strWho, ()):
            strMark, strText = "disk", "A disk had trouble reading or writing."
        if strText and strMark not in setSaid:
            setSaid.add(strMark)
            objFacts.lstNotes.append(Note("Windows event log", strText, strMark))


# Linux

_KILLED = re.compile(
    r"(?:Out of memory|Memory cgroup out of memory|oom-kill).*?(?:Killed process \d+ \(([^)]*)\)|task=([^,]*))"
)
_USED = re.compile(r"anon-rss:(\d+)kB")
_SEGFAULT = re.compile(r"segfault at|general protection|trap invalid opcode|traps:")
_DISK_ERROR = re.compile(
    r"I/O error|EXT4-fs error|BTRFS.*error|XFS.*(?:error|corrupt)|remounting filesystem read-only", re.I
)
_HARD_ERROR = re.compile(r"Hardware Error|Machine check events logged", re.I)


def _linux(objFacts: Facts, dblSince: float, fncAsk: Callable[..., str]) -> None:
    """The messages of the Linux kernel, from the journal or directly."""
    strText = fncAsk(["journalctl", "-k", f"--since=@{int(dblSince)}", "--no-pager", "-o", "short-iso", "-n", "2000", "-q"])
    if not strText.strip():
        strSince = datetime.fromtimestamp(dblSince).strftime("%Y-%m-%d %H:%M:%S")
        strText = fncAsk(["dmesg", "--time-format", "iso", "--since", strSince])
    setSaid: set[str] = set()

    def tell(strMark: str, strWords: str) -> None:
        """Says something once."""
        if strMark not in setSaid:
            setSaid.add(strMark)
            objFacts.lstNotes.append(Note("Linux journal", strWords, strMark))

    for strLine in reversed(strText.splitlines()):
        if mchKilled := _KILLED.search(strLine):
            strName = (mchKilled[1] or mchKilled[2] or "").strip()
            if _SERVER.search(strName) or strName.lower() in ("gamethread", "palserver-linux"):
                mchUsed = _USED.search(strLine)
                strUsed = f" It was using {size(int(mchUsed[1]) * 1024)}." if mchUsed else ""
                tell("memory", f"Linux ended the server because memory ran out.{strUsed}")
                if mchUsed:
                    objFacts.intMemory = max(objFacts.intMemory, int(mchUsed[1]) * 1024)
            else:
                tell("tight", f"Memory was so short that Linux ended {strName or 'another program'}.")
        elif _SEGFAULT.search(strLine) and _SERVER.search(strLine):
            mchWhere = re.search(r" in ([\w.+-]+)\[", strLine)
            tell("fault", f"The server failed in {mchWhere[1]}." if mchWhere else "The server used memory it may not use.")
            if mchWhere:
                objFacts.lstModules = [*modules_of(f"/{mchWhere[1]} "), *objFacts.lstModules]
        elif _DISK_ERROR.search(strLine):
            tell("disk", "A disk had trouble reading or writing.")
        elif _HARD_ERROR.search(strLine):
            tell("hardware", "The processor or the memory reported an error of its own.")


# Mac


def _mac(objFacts: Facts, dblSince: float, tupFolders: Sequence[Path]) -> None:
    """The reports a Mac writes when a program fails. A server here runs in a container or with Wine."""
    for pthFolder in tupFolders:
        for pthReport in pthFolder.glob("*.ips") if pthFolder.is_dir() else ():
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
                if pthReport.stat().st_mtime < dblSince:
                    continue
                if pthReport.name.startswith("JetsamEvent"):
                    objFacts.lstNotes.append(Note("Mac reports", "The Mac was running out of memory.", "tight"))
                    continue
                if not re.match(r"palserver|wine|com\.docker|vfkit|krunkit", pthReport.name, re.IGNORECASE):
                    continue
                _, _, strBody = pthReport.read_text(encoding="utf-8", errors="replace").partition("\n")
                dicBody = json.loads(strBody)
                strKind = str((dicBody.get("exception") or {}).get("type") or "no reason given")
                strEnded = str((dicBody.get("termination") or {}).get("indicator") or "").rstrip(".")
                strWords = f"{dicBody.get('procName') or pthReport.stem} failed: {strKind}"
                objFacts.lstNotes.append(Note("Mac reports", f"{strWords}, {strEnded}." if strEnded else f"{strWords}."))


# Why the whole computer went down

# These restart Windows for its updates.
_UPDATER = re.compile(r"TrustedInstaller|MoUsoCoreWorker|UsoClient|UpdateOrchestrator|wuauclt", re.IGNORECASE)
_SHUT_DOWN = re.compile(r"Journal stopped|systemd-shutdown|Reached target.*(?:Reboot|Power|Shutdown|Halt)", re.IGNORECASE)


def why_down(intSeconds: int, fncAsk: Callable[..., str] = ask) -> str:
    """Why the computer started anew within these seconds: "power", "updates", or empty when people did it or nobody knows."""
    if WINDOWS:
        strWanted = f"(Provider[@Name='{_POWER}'] and EventID=41) or (Provider[@Name='{_RESTART}'] and EventID=1074)"
        lstFound = _events("System", strWanted, intSeconds, fncAsk)
        if any(strWho == _POWER for strWho, _, _ in lstFound):
            return "power"
        return "updates" if lstFound and _UPDATER.search(" ".join(lstFound[0][2])) else ""
    if not MAC:
        # The end of the time before. A computer that lost its power had no chance to write that it shuts down.
        strText = fncAsk(["journalctl", "-b", "-1", "-n", "40", "--no-pager", "-o", "cat", "-q"])
        return "power" if strText.strip() and not _SHUT_DOWN.search(strText) else ""
    return ""


def read_system(objFacts: Facts, dblSince: float, fncAsk: Callable[..., str] = ask) -> None:
    """Asks this computer, whichever it is."""
    if WINDOWS:
        _windows(objFacts, max(60, int(objFacts.dblAt - dblSince) + 60), fncAsk)
    elif MAC:
        pthHome = Path.home() / "Library" / "Logs" / "DiagnosticReports"
        _mac(objFacts, dblSince, (pthHome, Path("/Library/Logs/DiagnosticReports")))
    else:
        _linux(objFacts, dblSince, fncAsk)
