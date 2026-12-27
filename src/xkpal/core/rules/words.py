"""Finds words from a list in names and messages, also when somebody writes them a little differently."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence

# Signs that are used in place of letters.
_ALIKE = str.maketrans("0134578@$!|€", "oieastbasiie")
_PART = re.compile(r"[^\W_]+")


def plain(strText: str) -> str:
    """A text in small letters and without accents."""
    strFlat = unicodedata.normalize("NFKD", strText.casefold())
    return "".join(strSign for strSign in strFlat if not unicodedata.combining(strSign))


def alike(strText: str) -> str:
    """The same, with signs such as 3 and @ read as the letters they stand for."""
    return plain(strText).translate(_ALIKE)


# Everything is read both ways. "Bad!" is only found the first way, and "b@d" only the second.
_WAYS: tuple[Callable[[str], str], ...] = (plain, alike)


def _squeezed(strText: str) -> str:
    """The same with every letter only once in a row, so that "baaad" is read as "bad"."""
    return re.sub(r"(.)\1+", r"\1", strText)


def in_name(strName: str, itrBlocked: Iterable[str]) -> str:
    """The entry of the list that a name contains, or nothing. Spaces and signs between the letters do not hide it."""
    for strEntry in itrBlocked:
        for fncRead in _WAYS:
            strWanted = "".join(_PART.findall(fncRead(strEntry)))
            if strWanted and strWanted in "".join(_PART.findall(fncRead(strName))):
                return strEntry
        # An entry of signs only has no letters to compare.
        if strEntry.strip() and strEntry.strip() in strName:
            return strEntry
    return ""


def _tokens(lstWords: list[str]) -> set[str]:
    """The words of a message. Letters that stand alone, as in "b a d", are also read as one word."""
    lstAll, strSingle = list(lstWords), ""
    for strWord in (*lstWords, "end"):
        if len(strWord) == 1:
            strSingle += strWord
        else:
            if len(strSingle) > 2:
                lstAll.append(strSingle)
            strSingle = ""
    return {*lstAll, *map(_squeezed, lstAll)}


def in_message(strText: str, lstBlocked: Sequence[str]) -> str:
    """The entry of the list that a message contains, or nothing.

    Only whole words count, because short ones are inside many harmless ones. A star at the end of an entry stands
    for any ending, and an entry of several words is looked for as they follow each other.
    """
    for fncRead in _WAYS:
        lstWords = _PART.findall(fncRead(strText))
        setTokens, strWhole = _tokens(lstWords), f" {' '.join(lstWords)} "
        for strEntry in lstBlocked:
            strWanted = " ".join(_PART.findall(fncRead(strEntry)))
            if not strWanted:
                continue
            if strEntry.rstrip().endswith("*"):
                blnFound = any(strToken.startswith(strWanted) for strToken in setTokens) or f" {strWanted}" in strWhole
            else:
                blnFound = strWanted in setTokens or f" {strWanted} " in strWhole
            if blnFound:
                return strEntry
    return ""
