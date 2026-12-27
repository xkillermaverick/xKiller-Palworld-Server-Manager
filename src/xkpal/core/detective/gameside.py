"""Reads what the server itself left behind: its own crash report and the last lines it printed."""

from __future__ import annotations

import html
import re
from pathlib import Path

from ..layout import ServerLayout
from . import Facts, Note

REPORT = "CrashContext.runtime-xml"
_LIMIT = 4 * 1024 * 1024
_LOG_END = 64 * 1024
# Files of the system and of the server itself, which are in every report and say nothing.
_ALWAYS = re.compile(
    r"^(?:kernel32|kernelbase|ntdll|ucrtbase|vcruntime\w*|msvcp\w*|user32|win32u|combase|ws2_32|unknown"
    r"|palserver[\w-]*|libc|libpthread|libstdc\+\+|libm|ld-linux[\w-]*|linux-vdso|libgcc_s)$",
    re.IGNORECASE,
)
_FRAME = re.compile(r"^\s*([\w.+-]+?)(?:\.dll|\.exe)?\s+0x[0-9a-f]+\s+\+\s+[0-9a-f]+", re.IGNORECASE | re.MULTILINE)
_SHARED = re.compile(r"/([\w.+-]+?\.so)(?:\.\d+)*[(+! ]")
# Lines worth showing. The rest of the last lines are only kept to be read in full.
_TELLING = re.compile(
    r"fatal error|lowlevelfatal|assertion failed|unhandled exception|out of memory|ran out of memory|signal \d+ caught"
    r"|failed (?:save|to save|to load|to bind)|no space left|not enough space|address already in use"
    r"|error while loading shared libraries|corrupt|permission denied|access is denied",
    re.IGNORECASE,
)
_STAMP = re.compile(r"^(?:\[[^\]]*\]\s*)+")


def _tag(strText: str, strName: str) -> str:
    """The words in one field of the report. It is read this way because a crash can leave half a file."""
    mchFound = re.search(rf"<{re.escape(strName)}>(.*?)</{re.escape(strName)}>", strText, re.DOTALL)
    return html.unescape(mchFound[1]).replace("&nl;", "\n").strip() if mchFound else ""


def _number(strText: str) -> int:
    """A number of the report, or zero."""
    return int(strText) if strText.isdecimal() else 0


def reports(objLayout: ServerLayout, dblSince: float = 0.0) -> list[tuple[float, Path]]:
    """The crash reports that were written after a moment, the oldest first."""
    lstFound: list[tuple[float, Path]] = []
    try:
        for pthFolder in (objLayout.saved / "Crashes").iterdir():
            pthReport = pthFolder / REPORT
            if pthReport.is_file() and (dblAt := pthReport.stat().st_mtime) >= dblSince:
                lstFound.append((dblAt, pthReport))
    except OSError:
        pass
    return sorted(lstFound)


def modules_of(strText: str) -> list[str]:
    """The program files in a list of calls, without the ones that are always there."""
    lstNames = [*_FRAME.findall(strText), *_SHARED.findall(strText)]
    return list(dict.fromkeys(strName for strName in lstNames if not _ALWAYS.match(strName.removesuffix(".so"))))


def read_report(objFacts: Facts, pthReport: Path) -> None:
    """Takes what matters out of Palworld's own crash report."""
    try:
        with pthReport.open("rb") as filStream:
            strText = filStream.read(_LIMIT).decode("utf-8", errors="replace")
    except OSError:
        return
    objFacts.strFolder = str(pthReport.parent)
    strMessage = _tag(strText, "ErrorMessage")
    # The first lines say what went wrong. What follows is the list of calls.
    objFacts.strMessage = " ".join(re.split(r"\n\s*\n|Stack: |0x[0-9a-f]{12,}\s", strMessage)[0].split())[:400]
    objFacts.lstModules = modules_of("\n".join((_tag(strText, "CallStack"), _tag(strText, "PCallStack"), strMessage)))[:12]
    blnMemory = _tag(strText, "MemoryStats.bIsOOM") == "1" or "out of memory" in strMessage.lower()
    objFacts.blnOutOfMemory = objFacts.blnOutOfMemory or blnMemory
    objFacts.intMemory = max(objFacts.intMemory, _number(_tag(strText, "MemoryStats.PeakUsedPhysical")))
    if not objFacts.dblStarted and (intSeconds := _number(_tag(strText, "SecondsSinceStart"))):
        objFacts.dblStarted = objFacts.dblAt - intSeconds
    if objFacts.strMessage:
        objFacts.lstNotes.append(Note("Palworld's crash report", objFacts.strMessage))
    else:
        objFacts.lstNotes.append(Note("Palworld's crash report", "It gives no reason."))


def read_log(objFacts: Facts, pthLog: Path | None) -> None:
    """Keeps the last lines the server printed, and points out the ones that tell something."""
    if pthLog is None:
        return
    try:
        with pthLog.open("rb") as filStream:
            filStream.seek(max(0, pthLog.stat().st_size - _LOG_END))
            strText = filStream.read(_LOG_END).decode("utf-8", errors="replace")
    except OSError:
        return
    lstLines = [strLine.rstrip() for strLine in strText.splitlines() if strLine.strip()]
    objFacts.lstLog = [strLine[:400] for strLine in lstLines[-60:]]
    if not objFacts.lstModules:
        objFacts.lstModules = modules_of("\n".join(lstLines[-80:]))[:12]
    lstTelling = [_STAMP.sub("", strLine)[:300] for strLine in lstLines[-80:] if _TELLING.search(strLine)]
    for strLine in list(dict.fromkeys(lstTelling))[:3]:
        if strLine not in objFacts.strMessage:
            objFacts.lstNotes.append(Note("The server's last words", strLine))


_LOADER_LOGS = ("ue4ss/UE4SS.log", "UE4SS.log")
_MOD_ERROR = re.compile(r"\berror\b", re.IGNORECASE)
_WHOSE = re.compile(r"Mods[\\/]+([^\\/:*?\"<>|]+)[\\/]")


def read_loader(objFacts: Facts, objLayout: ServerLayout) -> None:
    """Looks for mods that complained. UE4SS starts this log anew every time, so it has to be read at once."""
    for strName in _LOADER_LOGS:
        try:
            strText = (objLayout.binaries / strName).read_text(encoding="utf-8", errors="replace")[-_LOG_END:]
        except OSError:
            continue
        dicSaid: dict[str, str] = {}
        for strLine in strText.splitlines():
            if _MOD_ERROR.search(strLine) and (mchWhose := _WHOSE.search(strLine)):
                dicSaid[mchWhose[1]] = _STAMP.sub("", strLine).strip()[-200:]
        for strMod, strLine in list(dicSaid.items())[-3:]:
            objFacts.lstComplained.append(strMod)
            objFacts.lstNotes.append(Note("UE4SS's log", f"The mod {strMod} had an error: {strLine}"))
        return
