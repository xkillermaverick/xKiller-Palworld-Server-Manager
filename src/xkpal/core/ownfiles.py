"""Says if this copy of the app is as it was published.

Every release has a list with a fingerprint of each of its files, ``assets/files.json``, made by ``tools/build_app.py``. The
app compares itself with it at each start, and offers to get the original. That finds damage, a half finished update, and
changes by hand.

With activation on, the website hears of it, and blocks a copy whose program code is another one. Colors, pictures and
words are not code. Putting the original back ends the block.

The small program people open knows the fingerprint of the list, and only starts program code that fits it
(packaging/checking.h). A newer version that the app got for itself has to bring ``assets/files.sig``, the signature of its
makers for the list (``genuine``). Whoever controls the computer can change that small program as well, but then it is not
the original any more.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .. import services
from .files import read_json
from .paths import asset, is_finished
from .signature import signed_by

LIST = "files.json"
SIGN = "files.sig"  # the signature of the makers for the list. A copy that somebody built has none
_CODE = (".py", ".pyw", ".pyd", ".so", ".js", LIST)
# Made while the app runs, or by the system.
_LEFT_OUT = {"__pycache__", ".DS_Store", "Thumbs.db", "desktop.ini"}


@dataclass(frozen=True, slots=True)
class Look:
    """What came out of comparing."""

    # A copy of the source has no list, and there is nothing to compare.
    blnPublished: bool = False
    # Every file that is different, missing or new, with its place in the app.
    tupChanged: tuple[str, ...] = ()
    # One fingerprint for all files together, as they are now. Every untouched copy of a version has the same.
    strSeal: str = ""
    # The same for the program code alone.
    strCode: str = ""

    @property
    def mark(self) -> str:
        """Stands for exactly these changes, to remember that somebody wants to keep them."""
        return (self.strSeal or LIST) if self.tupChanged else ""


def fingerprint(pthFile: Path) -> str:
    """The SHA-256 of a file. Windows and git can change the ends of lines in a text, which is no difference here."""
    return hashlib.sha256(pthFile.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def fingerprints(pthApp: Path) -> dict[str, str]:
    """Every file of the app with its fingerprint, except the list itself and its signature."""
    return {
        strName: fingerprint(pthFile)
        for pthFile in sorted(pthApp.rglob("*"))
        if pthFile.is_file()
        and not _LEFT_OUT & set(pthFile.relative_to(pthApp).parts)
        and (strName := pthFile.relative_to(pthApp).as_posix()) not in (f"assets/{LIST}", f"assets/{SIGN}")
    }


def seal(dicFiles: dict[str, str]) -> str:
    """One fingerprint for a whole list."""
    return hashlib.sha256(json.dumps(sorted(dicFiles.items()), separators=(",", ":")).encode()).hexdigest()


def code(dicFiles: dict[str, str]) -> str:
    """One fingerprint for the program code in a list."""
    return seal({strName: strPrint for strName, strPrint in dicFiles.items() if strName.endswith(_CODE)})


def look(pthList: Path | None = None, *, strPublished: str = "") -> Look:
    """Compares this app with its list, which takes less than a second.

    With the seal that GitHub has for this version, the list itself is checked too.
    """
    pthList = pthList or asset(LIST)
    varListed = read_json(pthList)
    if not isinstance(varListed, dict):
        # A finished program always has its list. Whoever took it away changed something.
        return Look(blnPublished=True, tupChanged=(f"assets/{LIST}",)) if is_finished() else Look()
    try:
        dicNow = fingerprints(pthList.parent.parent)
    except OSError:
        # A file that cannot be read now, for example during an update, says nothing about a change.
        return Look()
    strSeal, lstChanged = seal(dicNow), sorted(different(varListed, dicNow))
    if not lstChanged and strPublished not in ("", strSeal):
        lstChanged = [f"assets/{LIST}"]
    return Look(True, tuple(lstChanged), strSeal, code(dicNow))


def sign_words(bytList: bytes) -> bytes:
    """What is signed about a list."""
    return b"outpost-files\n" + bytList.replace(b"\r\n", b"\n")


def genuine(pthApp: Path, tupKeys: tuple[str, ...] = services.UPDATE_KEYS) -> bool:
    """Says if the makers of the app signed the list in this folder, and its program code is what the list says."""
    pthCode = pthApp / "src" / "xkpal"
    try:
        bytList = (pthCode / "assets" / LIST).read_bytes()
        bytSign = base64.b64decode((pthCode / "assets" / SIGN).read_bytes().strip(), validate=True)
        if not any(signed_by(bytes.fromhex(strKey), sign_words(bytList), bytSign) for strKey in tupKeys):
            return False
        dicListed = json.loads(bytList)
        return not any(strName.endswith(_CODE) for strName in different(dicListed, fingerprints(pthCode)))
    except (OSError, ValueError):
        return False


def different(dicListed: dict[str, str], dicNow: dict[str, str]) -> Iterable[str]:
    """The names that are not the same in both."""
    return (strName for strName in dicListed.keys() | dicNow.keys() if dicListed.get(strName) != dicNow.get(strName))
