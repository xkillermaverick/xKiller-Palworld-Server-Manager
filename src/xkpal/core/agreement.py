"""The user agreement: what it says, and if it was accepted on this computer.

The words are in ``assets/agreement.md``, and those about privacy in ``assets/privacy.md``. The second line of the
agreement has its number. Whoever changes what it means has to raise that number, and then everybody is asked again.

The Windows installer shows the same words and leaves a small file beside the program, so nobody is asked twice.
A server that is looked after already never waits for an answer. Only the window does.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sys
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .files import read_json, write_json
from .paths import AppPaths, asset, finished_folder

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

TERMS, PRIVACY = "agreement.md", "privacy.md"
# What the installer writes beside the program after somebody accepted the agreement there.
MARKER = "agreed.txt"
PAGE = "https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/blob/main/src/xkpal/assets"
_VERSION = re.compile(r"^Version (\d+), ", re.MULTILINE)


@cache
def read(strFile: str) -> str:
    """The words of one of the two files."""
    return asset(strFile).read_text(encoding="utf-8")


@cache
def version() -> int:
    """The number of the agreement that comes with this app."""
    varFound = _VERSION.search(read(TERMS))
    if varFound is None:
        raise ValueError("The agreement has no number")
    return int(varFound.group(1))


def plain(strText: str) -> str:
    """The words without the marks for headings and thick letters, for places that only show plain text."""
    strText = re.sub(r"^#+ ", "", strText, flags=re.MULTILINE)
    return strText.replace("**", "")


def accepted(objPaths: AppPaths) -> bool:
    """Says if this agreement, or a newer one, was accepted here: in the app or in the installer."""
    varNote = read_json(objPaths.agreement)
    if isinstance(varNote, dict) and _number(varNote.get("version")) >= version():
        return True
    if _by_installer() < version():
        return False
    accept(objPaths, "installer")
    return True


def accept(objPaths: AppPaths, strWhere: str = "app") -> None:
    """Writes down what was accepted, when and where. It stays on this computer."""
    dicNote = {
        "version": version(),
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "where": strWhere,
        "sha256": hashlib.sha256(read(TERMS).encode()).hexdigest(),
    }
    try:
        write_json(objPaths.agreement, dicNote)
    except OSError:
        # It is asked again next time, which is better than an app that cannot be used.
        logApp.warning("Could not write down that the agreement was accepted", exc_info=True)


def settled(objEngine: Engine) -> bool:
    """Says if the website may be asked about this install: it was accepted, or a server is looked after already."""
    return objEngine.objLayout is not None or objEngine.distant or accepted(objEngine.objPaths)


def ask_in_terminal(objPaths: AppPaths) -> bool:
    """Asks somebody who uses the app without a window. False when they do not accept it.

    A service has nobody to ask. It goes on, and the window asks when it is opened.
    """
    if accepted(objPaths):
        return True
    strWords = f"User agreement: {PAGE}/{TERMS}"
    if sys.stdin is None or not sys.stdin.isatty():
        logApp.info("%s", strWords)
        return True
    print(strWords)
    try:
        strAnswer = input('Type "agree" to accept it: ')
    except EOFError:
        strAnswer = ""
    if strAnswer.strip().lower() != "agree":
        return False
    accept(objPaths, "terminal")
    return True


def _number(varValue: Any) -> int:
    """A whole number, or 0 for anything else."""
    return varValue if isinstance(varValue, int) and not isinstance(varValue, bool) else 0


def _by_installer() -> int:
    """The number of the agreement that this user accepted in the installer, or 0.

    One computer can have several users. Whoever did not install the app was not asked yet.
    """
    pthTop = finished_folder()
    if pthTop is None:
        return 0
    try:
        strText = Path(pthTop / MARKER).read_text(encoding="utf-8-sig").strip()
    except (OSError, ValueError):
        return 0
    strNumber, _, strWho = strText.partition(" ")
    if not strNumber.isdecimal() or len(strNumber) > 5 or strWho.casefold() != os.environ.get("USERNAME", "").casefold():
        return 0
    return int(strNumber)
