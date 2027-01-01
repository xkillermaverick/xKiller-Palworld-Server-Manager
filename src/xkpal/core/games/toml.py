"""Values in a TOML file, as text that a person can type. Python reads TOML by itself, but does not write it."""

from __future__ import annotations

import re
from collections.abc import Sequence

_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\'')
_ESCAPED = re.compile(r"\\(?:u([0-9A-Fa-f]{4})|(.))")
_SIGNS = {"n": "\n", "t": "\t", "r": "\r"}


def bare(strIs: str) -> str:
    """A value without the note behind it. A # between quotes is none."""
    strInside, intAt = "", 0
    while intAt < len(strIs):
        strOne = strIs[intAt]
        if strInside == '"' and strOne == "\\":
            intAt += 1
        elif strInside:
            strInside = "" if strOne == strInside else strInside
        elif strOne in "\"'":
            strInside = strOne
        elif strOne == "#":
            return strIs[:intAt].rstrip()
        intAt += 1
    return strIs.rstrip()


def whole(lstLines: Sequence[str], intAt: int) -> tuple[str, int]:
    """What stands behind the key of a line, and the line where it ends. A list may go over several."""
    strIs, intLast = lstLines[intAt].partition("=")[2].strip(), intAt
    while strIs.startswith("[") and not bare(strIs).endswith("]") and intLast + 1 < len(lstLines):
        intLast += 1
        strIs = f"{bare(strIs)} {lstLines[intLast].strip()}"
    return strIs, intLast


def _word(mchOne: re.Match[str]) -> str:
    """The text between quotes."""
    if mchOne[2] is not None:
        return mchOne[2]
    return _ESCAPED.sub(
        lambda mchSign: chr(int(mchSign[1], 16)) if mchSign[1] else _SIGNS.get(mchSign[2], mchSign[2]), mchOne[1]
    )


def read(strRaw: str) -> str:
    """A value as a person writes it. A list has commas between."""
    strIs = bare(strRaw)
    if strIs.startswith("["):
        return ", ".join(_word(mchOne) for mchOne in _QUOTED.finditer(strIs))
    mchOne = _QUOTED.match(strIs)
    return _word(mchOne) if mchOne else strIs


def _quote(strOne: str) -> str:
    """A text with quotes around it."""
    strSafe = strOne.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return '"' + "".join(strSign for strSign in strSafe if ord(strSign) >= 32) + '"'


def write(strIs: str, *, blnPlain: bool = False, blnList: bool = False) -> str:
    """And back. ``blnPlain`` is a number or a yes, which stand without quotes."""
    if blnList:
        return f"[{', '.join(_quote(strOne.strip()) for strOne in re.split(r'[,\n]', strIs) if strOne.strip())}]"
    return strIs if blnPlain and strIs else _quote(strIs)
