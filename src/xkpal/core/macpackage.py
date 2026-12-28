"""Installs a maker's own package on a Mac, for tools the Mac's usual store of programs does not have ready."""

from __future__ import annotations

import os
from pathlib import Path

from .programs import ProgramError, run_long
from .tasks import Task

_INSTALLER = "/usr/sbin/installer"
# The path goes in as an argument and is quoted by the Mac itself, so no name of a folder can become a command.
_ASK = (
    "on run argv",
    f'do shell script "{_INSTALLER} -pkg " & quoted form of (item 1 of argv) & " -target /"'
    " with prompt (item 2 of argv) with administrator privileges",
    "end run",
)


def commands(pthPackage: Path, strName: str) -> list[list[str]]:
    """The ways to install it, in the order they are tried: with rights that are there already, then with a question."""
    lstPlain = [_INSTALLER, "-pkg", str(pthPackage), "-target", "/"]
    if not os.geteuid():
        return [lstPlain]
    lstAsk = ["/usr/bin/osascript"]
    for strLine in _ASK:
        lstAsk += ["-e", strLine]
    return [["/usr/bin/sudo", "-n", *lstPlain], [*lstAsk, str(pthPackage), f"xKiller Palworld Server Manager: {strName}"]]


def install(pthPackage: Path, strName: str, objTask: Task) -> None:
    """Installs the package. The Mac asks for the password in a window of its own."""
    objTask.update(f"Installing {strName}")
    strOutput = ""
    for lstCommand in commands(pthPackage, strName):
        intCode, strOutput = run_long(lstCommand, objTask, dblLimit=1800)
        if not intCode:
            return
    # Number -128 says that somebody closed the window, which needs no explanation.
    lstSaid = [] if "-128" in strOutput else strOutput.splitlines()
    strLast = next((strLine for strLine in reversed(lstSaid) if strLine.strip()), "")
    raise ProgramError(f"{strName} was not installed. {strLast.strip()[:200]}".strip())
