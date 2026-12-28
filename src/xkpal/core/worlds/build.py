"""Makes small saves from nothing: a world's settings, and its label in the game's menu.

The big files are never made here. Those are only changed in place.
"""

from __future__ import annotations

import struct
import time
from collections.abc import Iterable

from xkpal.core.worlds.tags import ID_SIZE, read_header

# The game counts time in steps of a ten millionth of a second since the year 1.
_YEAR_1970 = 621_355_968_000_000_000


def text(strText: str) -> bytes:
    """A text with its length in front."""
    if not strText:
        return bytes(4)
    if strText.isascii():
        return struct.pack("<i", len(strText) + 1) + strText.encode("ascii") + b"\0"
    bytText = strText.encode("utf-16-le", "surrogatepass") + b"\0\0"
    return struct.pack("<i", -(len(bytText) // 2)) + bytText


def _named(strName: str, strType: str, bytValue: bytes, bytNotes: bytes = b"") -> bytes:
    """One named value."""
    return text(strName) + text(strType) + struct.pack("<q", len(bytValue)) + bytNotes + b"\0" + bytValue


def flag(strName: str, blnValue: bool) -> bytes:
    """Yes or no."""
    return _named(strName, "BoolProperty", b"", bytes([blnValue]))


def whole(strName: str, intValue: int) -> bytes:
    """A whole number."""
    return _named(strName, "IntProperty", struct.pack("<i", intValue))


def decimal(strName: str, dblValue: float) -> bytes:
    """A decimal number."""
    return _named(strName, "FloatProperty", struct.pack("<f", dblValue))


def words(strName: str, strValue: str) -> bytes:
    """A text."""
    return _named(strName, "StrProperty", text(strValue))


def name(strName: str, strValue: str) -> bytes:
    """A name the game knows."""
    return _named(strName, "NameProperty", text(strValue))


def choice(strName: str, strKind: str, strValue: str) -> bytes:
    """One of the game's own choices."""
    return _named(strName, "EnumProperty", text(f"{strKind}::{strValue}"), text(strKind))


def many(strName: str, strKind: str, itrValues: Iterable[str]) -> bytes:
    """A list of names or choices."""
    lstTexts = [text(strValue) for strValue in itrValues]
    return _named(strName, "ArrayProperty", struct.pack("<i", len(lstTexts)) + b"".join(lstTexts), text(strKind))


def group(strName: str, strKind: str, itrParts: Iterable[bytes]) -> bytes:
    """Named values that belong together."""
    return _named(strName, "StructProperty", b"".join(itrParts) + text("None"), text(strKind) + bytes(ID_SIZE))


def save(bytLike: bytes | bytearray, strClass: str, intVersion: int, itrParts: Iterable[bytes]) -> bytearray:
    """A whole save. The beginning comes from another save of the same game version."""
    strOther, intEnd = read_header(bytLike)
    bytBegin = bytes(bytLike[: intEnd - len(text(strOther))])
    intNow = _YEAR_1970 + time.time_ns() // 100
    bytTime = _named("Timestamp", "StructProperty", struct.pack("<q", intNow), text("DateTime") + bytes(ID_SIZE))
    return bytearray(
        bytBegin + text(strClass) + whole("Version", intVersion) + bytTime + b"".join(itrParts) + text("None") + bytes(4)
    )
