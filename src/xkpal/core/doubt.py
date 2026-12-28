"""Reads what the website says the way a careful person would: could somebody else have written this?

Whoever breaks into the website can sign what they like there, so a signature alone proves too little. What the website
sends is only ever shown as plain words and never opened or run, and this looks at the words as well. The signs are in
``assets/doubt.json``, so that the website can check a message with the very same list before it is sent.
"""

from __future__ import annotations

import contextlib
import re
import time
import unicodedata
from collections.abc import Iterable, Iterator
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import services
from . import proof
from .files import read_json
from .paths import asset

if TYPE_CHECKING:
    from .settings import RemoteSettings

_PROOF = 30 * 86400  # How long signed words prove that the website is in the wrong hands.
_LONGEST = 4000  # Letters that are looked at. No honest message comes near it.
SAYS = {
    "secret": "It asks for a password, a code or a card.",
    "money": "It asks for money.",
    "link": "It leads to another website.",
    "command": "It wants a command or a program to be run.",
    "threat": "It says that something was hacked or locked.",
    "code": "It contains code.",
    "hidden": "It contains hidden or misleading letters.",
    "file": "Its picture has a program in it.",
}
# What programs, packed files and scripts look like. A picture has none of it between its dots.
_rgxProgram = re.compile(
    rb"MZ.{58,1022}PE\x00\x00|\x7fELF|PK\x03\x04|Rar!\x1a|7z\xbc\xaf\x27|\xca\xfe\xba\xbe|%PDF-|#!\s*/|<\?php|<script|powershell|eval\(",
    re.DOTALL | re.IGNORECASE,
)


@cache
def _signs() -> tuple[tuple[str, re.Pattern[str]], ...]:
    """The list, ready to use."""
    lstRead = read_json(asset("doubt.json"))["signs"]
    return tuple((dicOne["about"], re.compile("|".join(dicOne["look"]), re.IGNORECASE)) for dicOne in lstRead)


def words(varText: Any) -> str:
    """What is wrong with these words, as a sentence. Empty when nothing is."""
    if not isinstance(varText, str):
        return ""
    strText = varText[:_LONGEST]
    # Some letters only look like others. The second time they are read as what they look like.
    for strRead in dict.fromkeys((strText, unicodedata.normalize("NFKC", strText))):
        for strAbout, rgxSign in _signs():
            if rgxSign.search(strRead):
                return SAYS[strAbout]
    return ""


def _texts(dicSaid: dict[str, Any]) -> Iterator[Any]:
    """Every sentence the website wrote for people: messages in each language, and reasons."""
    varMessages, varWhy = dicSaid.get("messages"), dicSaid.get("why")
    for dicOne in varMessages if isinstance(varMessages, list) else ():
        for strPart in ("title", "text") if isinstance(dicOne, dict) else ():
            varText = dicOne.get(strPart)
            yield from varText.values() if isinstance(varText, dict) else (varText,)
    yield from varWhy.values() if isinstance(varWhy, dict) else ()


def first(itrTexts: Iterable[Any]) -> str:
    """The first thing that is wrong with one of these."""
    return next((strWrong for varText in itrTexts if (strWrong := words(varText))), "")


def answer(dicSaid: dict[str, Any]) -> str:
    """What is wrong with the website's switches and messages. Empty when nothing is."""
    return first(_texts(dicSaid))


@cache
def _signed_at(strText: str, strSignature: str) -> float:
    """When the website signed words that no honest owner would write. 0 when it did not, or when they are harmless."""
    for strUrl in (services.SETTINGS, services.ME, services.ACTIVATE_LOOK):
        with contextlib.suppress(proof.NotOurs):
            objSigned = proof.prove(strUrl, strText, strSignature)
            return objSigned.dblAt if answer(objSigned.dicSaid) or words(objSigned.dicSaid.get("warning")) else 0.0
    return 0.0


def hacked_at(objRemote: RemoteSettings) -> float:
    """When the website was in the wrong hands, as its own signed words prove. 0 when there is no such proof.

    What the settings file says about it is none, and old words prove nothing about today.
    """
    if not objRemote.strHacked or len(objRemote.lstHackProof) != 2:
        return 0.0
    dblAt = _signed_at(*map(str, objRemote.lstHackProof))
    return dblAt if 0 <= time.time() - dblAt < _PROOF else 0.0


def picture(bytData: bytes) -> str:
    """What is wrong with a PNG picture: something that is no part of a picture. Its dots are packed, and say nothing."""
    intAt, lstRest = 8, []
    while intAt + 12 <= len(bytData):
        intEnd = intAt + 12 + int.from_bytes(bytData[intAt : intAt + 4])
        bytName = bytData[intAt + 4 : intAt + 8]
        if bytName not in (b"IDAT", b"fdAT", b"iCCP"):
            lstRest.append(bytData[intAt:intEnd])
        intAt = intEnd
        if bytName == b"IEND":
            break
    lstRest.append(bytData[intAt:])
    return SAYS["file"] if any(_rgxProgram.search(bytOne) for bytOne in lstRest) else ""
