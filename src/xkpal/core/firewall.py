"""Lets players through the computer's own firewall, with the user's permission.

Windows has one. Fedora, Red Hat and openSUSE use firewalld, and Ubuntu has ufw, which is off until somebody turns it on.
"""

from __future__ import annotations

import contextlib
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .layout import LINUX, WINDOWS, of_windows

RULE = "Palworld server (xKiller)"
_UFW = Path("/etc/ufw/ufw.conf")
_ROUTES = Path("/proc/net/route")


class FirewallError(RuntimeError):
    """The firewall was not changed, in words the user can read."""


@dataclass(frozen=True, slots=True)
class Wall:
    """The firewall of this computer, and whether it lets a port through. None means that it does not say."""

    strName: str
    blnOpen: bool | None = None


def look(intPort: int, strKind: str = "udp") -> Wall | None:
    """The firewall that is on, or None when there is none this app knows."""
    if WINDOWS:
        intCode, strSaid = _ask([of_windows("netsh.exe"), "advfirewall", "firewall", "show", "rule", f"name={RULE}"])
        return Wall("Windows Firewall", not intCode and str(intPort) in strSaid.split()) if intCode >= 0 else None
    if not LINUX:
        return None
    if shutil.which("firewall-cmd") and not _ask(["firewall-cmd", "--state"])[0]:
        intCode, strSaid = _ask(["firewall-cmd", f"--zone={_zone()}", "--list-all"])
        return Wall("firewalld", None if intCode else _lets_in(strSaid, intPort, strKind))
    with contextlib.suppress(OSError):
        if re.search(r"^ENABLED=yes", _UFW.read_text(encoding="utf-8", errors="replace"), re.MULTILINE):
            # Only an administrator can read its rules.
            return Wall("ufw")
    return None


def allow(intPort: int, strKind: str = "udp") -> None:
    """Lets a port through. The system asks for permission itself, and an error says what to do when it does not."""
    if WINDOWS:
        _allow_on_windows(intPort, strKind)
        return
    objWall = look(intPort, strKind)
    if objWall is None:
        return
    for lstCommand in _commands(objWall.strName, intPort, strKind):
        if _ask(lstCommand if objWall.strName == "firewalld" else _with_rights(lstCommand), dblLimit=300)[0]:
            strAll = " && ".join(f"sudo {shlex.join(lstOne)}" for lstOne in _commands(objWall.strName, intPort, strKind))
            raise FirewallError(f"The firewall was not changed. Open a terminal and run: {strAll}")


def _commands(strName: str, intPort: int, strKind: str) -> list[list[str]]:
    """What has to be run, in this order."""
    if strName == "ufw":
        return [["ufw", "allow", f"{int(intPort)}/{strKind}"]]
    lstZone = ["firewall-cmd", f"--zone={_zone()}", f"--add-port={int(intPort)}/{strKind}"]
    # The first one is for the next starts of the computer, and the second one for now.
    return [[*lstZone, "--permanent"], lstZone]


def _with_rights(lstCommand: list[str]) -> list[str]:
    """The command as an administrator, after the system asked for the password."""
    return lstCommand if not LINUX or not os.geteuid() else ["pkexec", *lstCommand]


def _ask(lstCommand: list[str], dblLimit: float = 15) -> tuple[int, str]:
    """Runs a command and says how it ended and what it said. Less than nothing means it did not run at all."""
    try:
        objDone = subprocess.run(
            lstCommand,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=dblLimit,
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""
    return abs(objDone.returncode), objDone.stdout


def _zone() -> str:
    """The part of firewalld that watches the way to the internet."""
    with contextlib.suppress(OSError):
        for strLine in _ROUTES.read_text(encoding="ascii", errors="replace").splitlines()[1:]:
            strCard, strTo = strLine.split()[:2]
            if strTo == "00000000":
                intCode, strZone = _ask(["firewall-cmd", f"--get-zone-of-interface={strCard}"])
                if not intCode and strZone.strip():
                    return strZone.strip()
    return _ask(["firewall-cmd", "--get-default-zone"])[1].strip() or "public"


def _lets_in(strSaid: str, intPort: int, strKind: str) -> bool:
    """Reads in the list of a zone if a port is open. Fedora's own zone has thousands of them in one range."""
    dicLines = {
        strName.strip(): strWords.split()
        for strName, _, strWords in (strLine.partition(":") for strLine in strSaid.splitlines())
    }
    if dicLines.get("target") == ["ACCEPT"]:
        return True
    for strRange in dicLines.get("ports", []):
        strPorts, _, strOther = strRange.partition("/")
        strFirst, _, strLast = strPorts.partition("-")
        if strOther == strKind and int(strFirst) <= intPort <= int(strLast or strFirst):
            return True
    return False


def _allow_on_windows(intPort: int, strKind: str) -> None:
    """Windows shows its own question first."""
    import ctypes

    strArguments = (
        f'/d /c netsh advfirewall firewall delete rule name="{RULE}" & '
        f'netsh advfirewall firewall add rule name="{RULE}" dir=in action=allow '
        f"protocol={strKind.upper()} localport={int(intPort)}"
    )
    intHidden = 0
    varResult = ctypes.windll.shell32.ShellExecuteW(None, "runas", of_windows("cmd.exe"), strArguments, None, intHidden)
    if varResult <= 32:
        raise FirewallError("Windows did not allow it, so nothing changed.")
