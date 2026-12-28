"""Reads a product key, which is a commercial license: for whom it is, and until when.

A key carries everything in itself and is signed by its maker, so the app can read it without the internet and tells
nobody about it. ``docs/product-keys.md`` has the format, and ``tools/product_keys.py`` makes keys. The secret half that
signs them is only with the maker.
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .. import services
from .signature import signed_by

BEGINNING = "XKPAL-"
FORMAT = 1
LONGEST = 400  # Characters. A name of 60 letters in any language fits.
NAME = 60
_FIRST_DAY = date(2020, 1, 1)
_HEAD = struct.Struct(">BIH")  # The format, the number of the key, and its last day.


class KeyProblem(RuntimeError):
    """A key that does not count, in words for the person who typed it."""


@dataclass(frozen=True, slots=True)
class ProductKey:
    """What a key says."""

    intNumber: int
    strOwner: str
    # The last day it counts. None means for good.
    dtmLast: date | None = None

    @property
    def dblUntil(self) -> float:
        """The moment it ends: the last second of its last day, by the clock of this computer. 0 means never."""
        return datetime.combine(self.dtmLast, time(23, 59, 59)).timestamp() if self.dtmLast is not None else 0.0


def tidy(strTyped: str) -> str:
    """Takes out the spaces and line breaks that an email puts into a long key."""
    return re.sub(r"\s+", "", strTyped)


def signed_kind(strTyped: str) -> bool:
    """Says if this is a key that is read here. Every other one is asked about at the website."""
    return tidy(strTyped).upper().startswith(BEGINNING)


def pack(objKey: ProductKey) -> bytes:
    """What gets signed."""
    intLast = (objKey.dtmLast - _FIRST_DAY).days if objKey.dtmLast is not None else 0
    return _HEAD.pack(FORMAT, objKey.intNumber, intLast) + objKey.strOwner.encode("utf-8")


def write(bytText: bytes, bytSignature: bytes) -> str:
    """The key the way it is handed out."""
    return BEGINNING + base64.urlsafe_b64encode(bytSignature + bytText).decode("ascii").rstrip("=")


def read(strTyped: str) -> ProductKey:
    """Reads a key and checks who made it. It can still be over: whether it counts today is asked elsewhere."""
    strKey = tidy(strTyped)
    if len(strKey) > LONGEST:
        raise KeyProblem("That product key is not right.")
    strBody = strKey[len(BEGINNING) :]
    try:
        bytAll = base64.b64decode(strBody + "=" * (-len(strBody) % 4), altchars=b"-_", validate=True)
        bytSignature, bytText = bytAll[:64], bytAll[64:]
        intFormat, intNumber, intLast = _HEAD.unpack_from(bytText)
        strOwner = bytText[_HEAD.size :].decode("utf-8")
    except (binascii.Error, struct.error, ValueError) as excError:
        raise KeyProblem("Part of the product key is missing. Copy all of it.") from excError
    if not any(signed_by(bytes.fromhex(strMaker), bytText, bytSignature) for strMaker in services.KEY_MAKERS):
        raise KeyProblem("That product key is not right. Copy all of it.")
    if intFormat != FORMAT:
        raise KeyProblem("This product key is newer than the app. Update the app first.")
    if intNumber in services.KEYS_TAKEN_BACK:
        raise KeyProblem("This product key was taken back.")
    return ProductKey(intNumber, strOwner, _FIRST_DAY + timedelta(days=intLast) if intLast else None)
