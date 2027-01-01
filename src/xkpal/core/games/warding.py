"""Has somebody got in through a game? What a server starts tells it, whatever the hole was.

Whoever gets in through a hole is inside of the game's own program, and nearly always starts something next: a command
line, a script, a download. A game server never does that. So this looks at what a server starts, and not for one
certain attack. It counts for every game, and for holes that nobody knows yet.

Honest limits: what stays inside of the game and starts nothing is not seen, and neither is what lives less than half a
second. It ends an attack that has begun. It does not close the hole, which only the maker of the game can do.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

import psutil

BAD, ODD = "bad", "odd"
# What somebody who got in reaches for: a command line, a script, a download, a task.
_TOOLS = frozenset(
    [
        "cmd",
        "powershell",
        "pwsh",
        "powershell_ise",
        "wscript",
        "cscript",
        "mshta",
        "rundll32",
        "regsvr32",
        "msiexec",
        "certutil",
        "bitsadmin",
        "curl",
        "wget",
        "schtasks",
        "at",
        "sc",
        "reg",
        "regedit",
        "net",
        "net1",
        "netsh",
        "wmic",
        "vssadmin",
        "bcdedit",
        "whoami",
        "nltest",
        "installutil",
        "msbuild",
        "forfiles",
        "ftp",
        "tftp",
        "ssh",
        "scp",
        "hh",
        "explorer",
        "control",
        "sh",
        "bash",
        "dash",
        "zsh",
        "fish",
        "ksh",
        "ash",
        "busybox",
        "python",
        "python2",
        "python3",
        "perl",
        "ruby",
        "php",
        "node",
        "nc",
        "ncat",
        "netcat",
        "socat",
        "crontab",
        "base64",
        "xxd",
        "chmod",
        "systemctl",
        "gcc",
        "cc",
        "osascript",
        "launchctl",
    ]
)
# Windows' own helpers, and those who report crashes.
_HELPERS = frozenset(
    [
        "conhost",
        "openconsole",
        "werfault",
        "werfaultsecure",
        "wermgr",
        "crashreportclient",
        "crashreportclient-win64-shipping",
        "crashpad_handler",
        "crash_handler",
        "unitycrashhandler64",
        "unitycrashhandler32",
        "coredumpctl",
    ]
)
# A server that is a script itself, or runs in one of these, starts others now and then.
_LOOSE = frozenset(
    [
        "java",
        "javaw",
        "node",
        "dotnet",
        "mono",
        "mono-sgen",
        "wine",
        "wine64",
        "box64",
        "box86",
        "python",
        "python3",
        "php",
        "ruby",
        "sh",
        "bash",
    ]
)
_SCRIPTS = frozenset((".sh", ".bat", ".cmd", ".jar", ".py"))
# A question to the system and nothing behind it. The Unreal Engine on Linux asks for the folder of the documents.
_ASKS = re.compile(
    r"""(?:\S*sh )?(?:-c )?["']?(?:/(?:usr/)?s?bin/)?(?:xdg-user-dir|lsb_release|uname|ldconfig|lscpu|nproc|getconf|hostname"""
    r"""|df|locale|which|arch|free|uptime)(?: [\w./=-]+| 2>/dev/null| 2>&1)*["']?"""
)
# Places that every program may write to, where such downloads lie.
_THROWN = re.compile(
    r"/(?:tmp|var/tmp|dev/shm|run/user|temp|downloads|users/public|programdata|appdata|\$recycle\.bin)/|\(deleted\)"
)
# Nobody can play yet.
_EARLY = 20


@dataclass(frozen=True, slots=True)
class Child:
    """A program that a server started."""

    strName: str
    strPath: str
    strLine: str
    dblStarted: float


@dataclass(frozen=True, slots=True)
class Alarm:
    """What is strange about it: no server does that ("bad"), or nobody knows it ("odd")."""

    strHow: str
    objChild: Child


def named(strPath: str) -> str:
    """The name of a program, the same on every system."""
    return strPath.replace("\\", "/").rpartition("/")[2].casefold().removesuffix(".exe")


def loose(strProgram: str) -> bool:
    """Says if this kind of server starts others in its ordinary life."""
    return named(strProgram) in _LOOSE or Path(strProgram).suffix.casefold() in _SCRIPTS


def judge(objChild: Child, strProgram: str, pthRoot: Path, dblSince: float, lstUsual: Collection[str] = ()) -> str:
    """Nothing when it belongs there, or how bad it is. ``lstUsual`` are names somebody said belong to the server."""
    strName, blnEarly = objChild.strName, objChild.dblStarted < dblSince + _EARLY
    if not strName or strName in _HELPERS or strName in lstUsual:
        return ""
    if strName in _TOOLS:
        if _ASKS.fullmatch(objChild.strLine):
            return ""
        return ODD if blnEarly or loose(strProgram) else BAD
    if _ASKS.fullmatch(strName):
        return ""
    if not objChild.strPath:
        return ODD
    pthFile = Path(objChild.strPath)
    if pthFile.is_relative_to(pthRoot):
        # Its own second program. One that came while the server ran was brought by somebody.
        with contextlib.suppress(OSError):
            objFacts = pthFile.stat()
            return "" if max(objFacts.st_mtime, objFacts.st_ctime) <= dblSince else ODD if blnEarly else BAD
        return ODD
    return BAD if _THROWN.search(f"/{objChild.strPath}".replace("\\", "/").casefold()) else ODD


class Watch:
    """Looks at what one server starts."""

    def __init__(self) -> None:
        """Nothing is known yet."""
        self._intServer = 0
        self._setSeen: set[int] = set()
        self._setTold: set[str] = set()

    def look(self, prcServer: psutil.Process, strProgram: str, pthRoot: Path, lstUsual: Collection[str]) -> list[Alarm]:
        """What is new and strange. Something odd is told once."""
        if prcServer.pid != self._intServer:
            self._intServer, self._setSeen, self._setTold = prcServer.pid, set(), set()
        lstAlarms = []
        with contextlib.suppress(psutil.Error):
            dblSince = prcServer.create_time()
            for prcOne in prcServer.children(recursive=True):
                if prcOne.pid in self._setSeen:
                    continue
                objChild = _about(prcOne, prcServer)
                if objChild is None:
                    # It is the server itself for a moment, before it becomes another program. So look again.
                    continue
                self._setSeen.add(prcOne.pid)
                strHow = judge(objChild, strProgram, pthRoot, dblSince, lstUsual)
                if strHow == BAD or (strHow and objChild.strName not in self._setTold):
                    self._setTold.add(objChild.strName)
                    lstAlarms.append(Alarm(strHow, objChild))
        return lstAlarms


def _about(prcOne: psutil.Process, prcServer: psutil.Process) -> Child | None:
    """What a program is. Nothing when it has just been split off and is still the same as the server."""
    strPath, strLine = "", ""
    with contextlib.suppress(psutil.Error):
        dblStarted = prcOne.create_time()
        with contextlib.suppress(psutil.AccessDenied):
            strPath = prcOne.exe()
        with contextlib.suppress(psutil.AccessDenied):
            strLine = " ".join(prcOne.cmdline())[:1000]
            if strLine and prcOne.cmdline() == prcServer.cmdline():
                return None
        return Child(named(strPath or prcOne.name()), strPath, strLine, dblStarted)
    return Child("", "", "", 0.0)
