"""Checks that an answer comes from the xKiller website, and is the answer to this question.

A secure connection alone does not prove that: whoever owns a computer can lead xkillerclan.com to a program of their own
on it. So the website signs what it says with a secret only it has, and the app knows the public half. An answer looks
like this, and only what is in ``signed`` counts:

    {"signed": "{\"free\": {}, \"at\": 1798450000}", "signature": "…"}

The address is signed too, so an answer about one thing cannot be used for another. ``once`` is a number the app makes up
for each question, so an old answer cannot be played again. docs/website-activation.md has the website's side.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass, field
from typing import Any

from .. import services
from .signature import signed_by

NOT_OURS = "The answer was not signed by xkillerclan.com, so it was ignored."


class NotOurs(ValueError):
    """The website did not say this, or did not say it now."""

    def __init__(self) -> None:
        """Always says the same, because a person can do nothing with the details."""
        super().__init__(NOT_OURS)


@dataclass(frozen=True, slots=True)
class Signed:
    """What the website said, with the words and the signature to prove it again later."""

    dicSaid: dict[str, Any] = field(default_factory=dict, repr=False)
    strText: str = field(default="", repr=False)
    strSignature: str = field(default="", repr=False)

    @property
    def dblAt(self) -> float:
        """When the website said it, in seconds since 1970."""
        varAt = self.dicSaid.get("at")
        return float(varAt) if isinstance(varAt, int) and not isinstance(varAt, bool) and 0 < varAt < 2**40 else 0.0


def place(strUrl: str) -> str:
    """The part of an address that is signed, such as ``apps/palworld-manager/use``."""
    return strUrl.partition("/api/")[2]


def prove(strUrl: str, strText: Any, strSignature: Any) -> Signed:
    """Reads words that the website said at this address, or refuses them."""
    if not isinstance(strText, str) or not isinstance(strSignature, str) or len(strSignature) > 100:
        raise NotOurs
    try:
        bytSignature = base64.b64decode(strSignature, validate=True)
        bytText = f"{place(strUrl)}\n{strText}".encode()
        if not any(signed_by(bytes.fromhex(strKey), bytText, bytSignature) for strKey in services.WEBSITE_KEYS):
            raise NotOurs
        varSaid = json.loads(strText)
    except (binascii.Error, ValueError):
        raise NotOurs from None
    objSigned = Signed(varSaid if isinstance(varSaid, dict) else {}, strText, strSignature)
    if not objSigned.dblAt:
        raise NotOurs
    return objSigned


def read(strUrl: str, varAnswer: Any, strOnce: str = "") -> Signed:
    """Reads a whole answer. With ``strOnce`` it also has to be the answer to that one question."""
    if not isinstance(varAnswer, dict):
        raise NotOurs
    objSigned = prove(strUrl, varAnswer.get("signed"), varAnswer.get("signature"))
    if strOnce and objSigned.dicSaid.get("once") != strOnce:
        raise NotOurs
    return objSigned


def update_words(dicAbout: dict[str, Any]) -> bytes:
    """What is signed about a new version of the app: which one it is, and exactly which file."""
    lstWords = [str(dicAbout.get(strName, "")) for strName in ("version", "file", "size", "sha256")]
    return "\n".join(("palworld-manager-update", *lstWords)).encode()


def signed_update(dicAbout: dict[str, Any]) -> bool:
    """Says if the people who build this app made this package. The website only passes it on, and cannot change it."""
    try:
        bytSignature = base64.b64decode(str(dicAbout.get("sign") or ""), validate=True)
    except (binascii.Error, ValueError):
        return False
    return any(signed_by(bytes.fromhex(strKey), update_words(dicAbout), bytSignature) for strKey in services.UPDATE_KEYS)
