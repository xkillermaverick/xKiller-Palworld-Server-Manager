"""What the system remembers about programs. Whoever ever started a server on this computer left something here."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import psutil

from ..layout import LINUX, MAC, WINDOWS, for_powershell, of_windows

Trace = tuple[Path, str]

_WORDS = re.compile(r"palserver|palworld|steamcmd|2394010", re.IGNORECASE)
_PROGRAMS = ("palserver", "steamcmd")
# Paths as they stand in settings, scripts and lists: in quotes, up to a program's name, or up to the next space.
_QUOTED = re.compile(r"[\"']((?:[A-Za-z]:[\\/]|/)[^\"'\r\n\x00]{2,400})[\"']")
_NAMED = re.compile(
    r"((?:[A-Za-z]:[\\/]|/)[^\"<>|?*:\r\n\x00]{0,300}?(?:palserver[\w-]*\.(?:exe|sh)|palserver-linux-shipping|steamcmd\.(?:exe|sh)))",
    re.IGNORECASE,
)
_PLAIN = re.compile(r"((?:[A-Za-z]:[\\/]|/)[^\s\"'<>|?*:;,\x00]{2,400})")
_TARGET = re.compile(r"force_install_dir\s+(?:\"([^\"\r\n]+)\"|(\S+))", re.IGNORECASE)
_LARGEST, _MOST = 64 * 1024, 3000
_NAMES = ("PalServer.exe", "PalServer.sh", "steamcmd.exe", "steamcmd.sh")
# Asks the index of the Windows search, which PowerShell can reach on every Windows.
_INDEX_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$objIndex=New-Object -ComObject ADODB.Connection;"
    "$objIndex.Open(\"Provider=Search.CollatorDSO;Extended Properties='Application=Windows';\");"
    '$objRows=$objIndex.Execute("SELECT System.ItemPathDisplay FROM SYSTEMINDEX WHERE WANTED");'
    "while(-not $objRows.EOF){$objRows.Fields.Item(0).Value;$objRows.MoveNext()}"
)


def paths_in(strText: str) -> Iterator[Path]:
    """The paths in a text that may lead to a server or to SteamCMD."""
    if not _WORDS.search(strText):
        return
    setGiven: set[str] = set()
    for mchFound in _TARGET.finditer(strText):
        setGiven.add(mchFound[1] or mchFound[2])
    for rgxPath in (_QUOTED, _NAMED, _PLAIN):
        setGiven.update(strPath for strPath in rgxPath.findall(strText) if _WORDS.search(strPath))
    for strPath in sorted(setGiven):
        yield Path(strPath.strip().replace("\\\\", "\\").rstrip("\\/ "))


def running() -> Iterator[Trace]:
    """Programs that run at this moment."""
    for prcOne in psutil.process_iter(["name", "exe", "cwd", "cmdline"]):
        dicKnown = prcOne.info
        if not (dicKnown["name"] or "").lower().startswith(_PROGRAMS):
            continue
        for strPath in (dicKnown["exe"], dicKnown["cwd"], *(dicKnown["cmdline"] or ())[:1]):
            if strPath:
                yield Path(strPath), "Running now" if "palserver" in dicKnown["name"].lower() else ""


def _files(lstFolders: Iterable[Path], tupKinds: tuple[str, ...], *, blnDeep: bool = True) -> Iterator[Trace]:
    """Small files that start programs: what they name, and the folder they are in when they name a server at all."""
    intSeen = 0
    for pthFolder in lstFolders:
        for pthFile in pthFolder.rglob("*") if blnDeep else pthFolder.glob("*"):
            intSeen += 1
            if intSeen > _MOST:
                return
            if pthFile.suffix.lower() not in tupKinds:
                continue
            with contextlib.suppress(OSError):
                if pthFile.stat().st_size > _LARGEST:
                    continue
                bytWords = pthFile.read_bytes()
                # A shortcut keeps its path in two ways of writing, and the second can begin at an odd place.
                for strText in (bytWords.decode("utf-8", "replace"), *_wide(bytWords)):
                    lstFound = list(paths_in(strText))
                    yield from ((pthFound, "") for pthFound in lstFound)
                    if _WORDS.search(strText):
                        yield pthFile.parent, ""


def _wide(bytWords: bytes) -> tuple[str, ...]:
    """A text with two bytes for each letter, read from both possible beginnings."""
    return tuple(bytWords[intStart:].decode("utf-16-le", "replace") for intStart in (0, 1)) if b"\x00" in bytWords else ()


def _ask(lstCommand: list[str], *, dblLimit: float = 20) -> str:
    """What another program says, or nothing when it cannot be asked."""
    try:
        objDone = subprocess.run(
            lstCommand,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=dblLimit,
            env=for_powershell(),
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    bytSaid = objDone.stdout
    return bytSaid.decode("utf-16-le" if bytSaid[1:2] == b"\x00" else "utf-8", "replace")


# Windows


def _values(strPlace: str, *, blnUser: bool = False) -> Iterator[tuple[str, str]]:
    """The names and contents in one place of the registry."""
    import winreg

    intHive = winreg.HKEY_CURRENT_USER if blnUser else winreg.HKEY_LOCAL_MACHINE  # type: ignore[attr-defined]
    with contextlib.suppress(OSError), winreg.OpenKey(intHive, strPlace) as objKey:  # type: ignore[attr-defined]
        for intNumber in range(winreg.QueryInfoKey(objKey)[1]):  # type: ignore[attr-defined]
            strName, varValue, _ = winreg.EnumValue(objKey, intNumber)  # type: ignore[attr-defined]
            yield strName, str(varValue)


def _below(strPlace: str, *, blnUser: bool = False) -> Iterator[str]:
    """The places below one in the registry."""
    import winreg

    intHive = winreg.HKEY_CURRENT_USER if blnUser else winreg.HKEY_LOCAL_MACHINE  # type: ignore[attr-defined]
    with contextlib.suppress(OSError), winreg.OpenKey(intHive, strPlace) as objKey:  # type: ignore[attr-defined]
        for intNumber in range(winreg.QueryInfoKey(objKey)[0]):  # type: ignore[attr-defined]
            yield rf"{strPlace}\{winreg.EnumKey(objKey, intNumber)}"  # type: ignore[attr-defined]


def _firewall_rules() -> Iterator[Trace]:
    """Windows asks once if a server may be reached, and writes down which program that was."""
    strPlace = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
    for _, strRule in _values(strPlace):
        for strPart in strRule.split("|"):
            if strPart.startswith("App=") and _WORDS.search(strPart):
                yield Path(os.path.expandvars(strPart[4:])), ""


def _used_programs() -> Iterator[Trace]:
    """Programs this user started once."""
    for strPlace in (
        r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache",
        r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store",
    ):
        for strName, _ in _values(strPlace, blnUser=True):
            yield from ((pthFound, "") for pthFound in paths_in(strName))


def _installed_programs() -> Iterator[Trace]:
    """The list of installed programs, where Steam and others write down their folders."""
    strTail = r"Microsoft\Windows\CurrentVersion\Uninstall"
    for strPlace, blnUser in (
        (rf"SOFTWARE\{strTail}", False),
        (rf"SOFTWARE\WOW6432Node\{strTail}", False),
        (rf"Software\{strTail}", True),
    ):
        for strProgram in _below(strPlace, blnUser=blnUser):
            dicWords = dict(_values(strProgram, blnUser=blnUser))
            if _WORDS.search(f"{strProgram} {dicWords.get('DisplayName', '')} {dicWords.get('InstallLocation', '')}"):
                for strName in ("InstallLocation", "DisplayIcon"):
                    if strFolder := dicWords.get(strName, "").strip('" '):
                        yield Path(strFolder), ""


def _windows_services() -> Iterator[Trace]:
    """Services, also those made with a helper that keeps the real program somewhere else."""
    for strService in _below(r"SYSTEM\CurrentControlSet\Services"):
        strImage = dict(_values(strService)).get("ImagePath", "")
        if not strImage or "system32" in strImage.lower():
            continue
        dicMore = dict(_values(rf"{strService}\Parameters"))
        lstWords = [strImage, *(dicMore.get(strName, "") for strName in ("Application", "AppDirectory", "AppParameters"))]
        with contextlib.suppress(OSError, ValueError):
            pthNotes = Path(strImage.strip().strip('"')).with_suffix(".xml")
            lstWords.append(pthNotes.read_text(encoding="utf-8", errors="replace"))
        for strWords in lstWords:
            yield from ((pthFound, "") for pthFound in paths_in(strWords))
        if _WORDS.search(" ".join(lstWords)) and dicMore.get("AppDirectory"):
            yield Path(dicMore["AppDirectory"]), ""


def _planned_tasks() -> Iterator[Trace]:
    """What Windows starts by itself at certain times."""
    strTasks = _ask([of_windows("schtasks.exe"), "/query", "/xml"])
    for strLine in strTasks.splitlines():
        yield from ((pthFound, "") for pthFound in paths_in(re.sub(r"</?\w+>", "\n", strLine)))


def _shortcuts() -> Iterator[Trace]:
    """Shortcuts and small scripts on the desktop, in the start menu, and in the list of what was opened last."""
    pthHome = Path.home()
    lstDeep = [pthHome / "Desktop", pthHome / "OneDrive" / "Desktop"]
    for strBase, strTail in (
        ("PUBLIC", "Desktop"),
        ("APPDATA", r"Microsoft\Windows\Start Menu"),
        ("ProgramData", r"Microsoft\Windows\Start Menu"),
        ("APPDATA", r"Microsoft\Windows\Recent"),
        ("APPDATA", r"Microsoft\Internet Explorer\Quick Launch"),
    ):
        if strFolder := os.environ.get(strBase):
            lstDeep.append(Path(strFolder) / strTail)
    tupKinds = (".lnk", ".url", ".bat", ".cmd", ".ps1")
    yield from _files(lstDeep, tupKinds)
    yield from _files([pthHome, pthHome / "Documents", pthHome / "Downloads"], tupKinds, blnDeep=False)


def _windows_index() -> Iterator[Trace]:
    """The index of the Windows search."""
    strWanted = " OR ".join(f"System.FileName='{strName}'" for strName in _NAMES)
    strShell = of_windows(r"WindowsPowerShell\v1.0\powershell.exe")
    lstCommand = [strShell, "-NoProfile", "-NonInteractive", "-Command", _INDEX_SCRIPT.replace("WANTED", strWanted)]
    for strLine in _ask(lstCommand).splitlines():
        if strLine.strip():
            yield Path(strLine.strip()), ""


# Linux and Mac


def _linux_services() -> Iterator[Trace]:
    """Services and planned jobs of Linux."""
    lstUnits = [Path("/etc/systemd/system"), Path("/usr/lib/systemd/system"), Path.home() / ".config/systemd/user"]
    yield from _files(lstUnits, (".service",), blnDeep=False)
    yield from _files([Path("/etc/cron.d")], ("",), blnDeep=False)
    if shutil.which("crontab"):
        yield from ((pthFound, "") for pthFound in paths_in(_ask(["crontab", "-l"], dblLimit=5)))


def _linux_starters() -> Iterator[Trace]:
    """Entries of the menu, and small scripts in the home folder."""
    pthHome = Path.home()
    lstMenus = [pthHome / ".local/share/applications", pthHome / ".config/autostart", Path("/usr/share/applications")]
    yield from _files([pthHome / "Desktop", *lstMenus], (".desktop", ".sh"), blnDeep=False)
    yield from _files([pthHome, pthHome / "bin", pthHome / ".local/bin"], (".sh",), blnDeep=False)


def _file_list() -> Iterator[Trace]:
    """The list of all files that many Linux systems and every Mac keep for their own search."""
    lstCommand: list[str] = []
    if MAC:
        lstCommand = ["mdfind", " || ".join(f"kMDItemFSName == '{strName}'" for strName in _NAMES)]
    elif strProgram := shutil.which("plocate") or shutil.which("locate"):
        lstCommand = [strProgram, "-b", "-l", "100", *(rf"\{strName}" for strName in _NAMES)]
    if lstCommand:
        yield from ((Path(strLine), "") for strLine in _ask(lstCommand).splitlines() if strLine.startswith("/"))


# Every source, the quick ones first.
MEMORY: tuple[Callable[[], Iterable[Trace]], ...] = (
    (
        _firewall_rules,
        _used_programs,
        _installed_programs,
        _windows_services,
        _shortcuts,
        _planned_tasks,
        _windows_index,
    )
    if WINDOWS
    else (_linux_services, _linux_starters, _file_list)
    if LINUX
    else (_file_list,)
)
