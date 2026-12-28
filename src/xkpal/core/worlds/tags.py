"""Finds its way through an opened save.

Unreal Engine writes a save as a list of named values. A value may hold a list of its own, and Palworld also hides
lists inside plain bytes ("RawData"). This module says where each value is, and changes nothing. IDs always take 16
bytes, so a job can write a new one over the old one without moving anything else.

The layout of one value: name, type, size, some notes that depend on the type, one byte, and the value itself.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from typing import Any, NamedTuple

ID_SIZE = 16
NOBODY = bytes(ID_SIZE)
# In a co-op world the host always has this ID. Every Pal has it in its label as well, where it means "a Pal".
HOST = bytes(12) + b"\1\0\0\0"

_INT = struct.Struct("<i")
_LONG = struct.Struct("<q")
_NUMBERS = {
    "IntProperty": struct.Struct("<i"),
    "UInt32Property": struct.Struct("<I"),
    "Int64Property": struct.Struct("<q"),
    "UInt64Property": struct.Struct("<Q"),
    "FloatProperty": struct.Struct("<f"),
    "DoubleProperty": struct.Struct("<d"),
    "UInt16Property": struct.Struct("<H"),
    "Int16Property": struct.Struct("<h"),
}
# These hold their numbers directly. Every other kind holds a list of named values.
_SOLID = {
    *("Guid", "DateTime", "Timespan", "Vector", "Vector2D", "Vector4", "Quat", "Rotator", "LinearColor", "Color"),
    *("IntPoint", "IntVector", "Box", "SoftObjectPath", "FloatRange", "FloatRangeBound"),
}


class TagError(Exception):
    """The save does not follow the layout, so nothing after this place can be trusted."""


class Tag(NamedTuple):
    """One named value, and where it is."""

    strName: str
    strType: str
    # What is inside: the kind of a struct, of a list's items, or of a map's keys.
    strKind: str
    # What a map's values are.
    strOther: str
    intAt: int
    intSize: int
    # Yes or no is written in the notes, not in the value.
    blnValue: bool = False
    # Where the size itself is written, for whoever makes the value longer or shorter.
    intSizeAt: int = 0


def text_at(bytData: bytes | bytearray, intAt: int) -> tuple[str, int]:
    """Reads a text and says where it ends."""
    try:
        (intLength,) = _INT.unpack_from(bytData, intAt)
    except struct.error as excWhy:
        raise TagError("The save ends in the middle of a text.") from excWhy
    intAt += 4
    if intLength == 0:
        return "", intAt
    intEnd = intAt + (intLength if intLength > 0 else -2 * intLength)
    if intEnd > len(bytData) or intEnd - intAt > 1 << 24:
        raise TagError("A text is longer than the save.")
    if intLength > 0:
        return bytData[intAt : intEnd - 1].decode("utf-8", "replace"), intEnd
    return bytData[intAt : intEnd - 2].decode("utf-16-le", "replace"), intEnd


def number_at(bytData: bytes | bytearray, intAt: int) -> int:
    """A whole number of four bytes."""
    try:
        return _INT.unpack_from(bytData, intAt)[0]
    except struct.error as excWhy:
        raise TagError("The save ends in the middle of a number.") from excWhy


def id_at(bytData: bytes | bytearray, intAt: int) -> bytes:
    """An ID as it is written in the save."""
    bytId = bytes(bytData[intAt : intAt + ID_SIZE])
    if len(bytId) != ID_SIZE:
        raise TagError("The save ends in the middle of an ID.")
    return bytId


def id_text(bytId: bytes) -> str:
    """The way Palworld writes an ID in file names and player lists."""
    return "".join(f"{intPart:08X}" for intPart in struct.unpack("<4I", bytId))


def id_bytes(strId: str) -> bytes:
    """An ID as it stands in the save, from the way people write it."""
    strPlain = strId.replace("-", "").strip()
    if len(strPlain) != 32:
        raise ValueError("An ID has 32 letters and digits.")
    return struct.pack("<4I", *(int(strPlain[intAt : intAt + 8], 16) for intAt in range(0, 32, 8)))


def read_header(bytData: bytes | bytearray) -> tuple[str, int]:
    """Skips the beginning. Returns what kind of save it is, and where the values start."""
    if bytData[:4] != b"GVAS":
        raise TagError("This is not a save.")
    _strBranch, intAt = text_at(bytData, 4 + 12 + 10)
    intCount = number_at(bytData, intAt + 4)
    if not 0 <= intCount < 10_000:
        raise TagError("The beginning of the save is damaged.")
    return text_at(bytData, intAt + 8 + 20 * intCount)


def tags(bytData: bytes | bytearray, intAt: int, intEnd: int) -> Iterator[Tag]:
    """Goes through one list of named values. Ends at its "None"."""
    while True:
        strName, intAt = text_at(bytData, intAt)
        if strName == "None":
            return
        strType, intAt = text_at(bytData, intAt)
        if not strType.endswith("Property"):
            raise TagError(f"After {strName[:40]!r} there is no type.")
        try:
            (intSize,) = _LONG.unpack_from(bytData, intAt)
        except struct.error as excWhy:
            raise TagError("The save ends in the middle of a value.") from excWhy
        intSizeAt = intAt
        intAt += 8
        strKind = strOther = ""
        blnValue = False
        if strType == "StructProperty":
            strKind, intAt = text_at(bytData, intAt)
            intAt += ID_SIZE
        elif strType == "BoolProperty":
            blnValue = bool(bytData[intAt])
            intAt += 1
        elif strType in {"ByteProperty", "EnumProperty", "ArrayProperty", "SetProperty"}:
            strKind, intAt = text_at(bytData, intAt)
        elif strType == "MapProperty":
            strKind, intAt = text_at(bytData, intAt)
            strOther, intAt = text_at(bytData, intAt)
        if intAt >= len(bytData):
            raise TagError("The save ends in the middle of a value.")
        # One byte says if the value has an ID of its own. Palworld never writes one, but the engine may.
        intAt += 1 + (ID_SIZE if bytData[intAt] else 0)
        if intSize < 0 or intAt + intSize > intEnd:
            raise TagError(f"The value {strName[:40]!r} is longer than the save.")
        yield Tag(strName, strType, strKind, strOther, intAt, intSize, blnValue, intSizeAt)
        intAt += intSize


def tag_map(bytData: bytes | bytearray, intAt: int, intEnd: int) -> dict[str, Tag]:
    """One list of named values, to look things up by name."""
    return {objTag.strName: objTag for objTag in tags(bytData, intAt, intEnd)}


def inside(bytData: bytes | bytearray, objTag: Tag) -> dict[str, Tag]:
    """The named values in a struct."""
    if objTag.strType != "StructProperty" or objTag.strKind in _SOLID:
        raise TagError(f"{objTag.strName!r} holds no list.")
    return tag_map(bytData, objTag.intAt, objTag.intAt + objTag.intSize)


def list_end(bytData: bytes | bytearray, intAt: int, intEnd: int) -> tuple[dict[str, Tag], int]:
    """One list of named values, and where the next one starts."""
    dicTags = {}
    intLast = intAt
    for objTag in tags(bytData, intAt, intEnd):
        dicTags[objTag.strName] = objTag
        intLast = objTag.intAt + objTag.intSize
    # "None" is written with its length and a zero.
    return dicTags, intLast + 9


def items(bytData: bytes | bytearray, objTag: Tag) -> tuple[str, int, int, int]:
    """A list of structs: what they are, how many, and where the first starts and the last ends."""
    intEnd = objTag.intAt + objTag.intSize
    intCount = number_at(bytData, objTag.intAt)
    _strName, intAt = text_at(bytData, objTag.intAt + 4)
    _strType, intAt = text_at(bytData, intAt)
    strKind, intAt = text_at(bytData, intAt + 8)
    return strKind, intCount, intAt + ID_SIZE + 1, intEnd


def struct_items(bytData: bytes | bytearray, objTag: Tag) -> Iterator[dict[str, Tag]]:
    """Goes through a list of structs that hold named values."""
    _strKind, intCount, intAt, intEnd = items(bytData, objTag)
    for _ in range(intCount):
        dicTags, intAt = list_end(bytData, intAt, intEnd)
        yield dicTags
    if intAt != intEnd:
        raise TagError(f"The list {objTag.strName!r} does not end where it should.")


def map_start(bytData: bytes | bytearray, objTag: Tag) -> tuple[int, int, int]:
    """How many pairs a map has, and where they start and end."""
    return number_at(bytData, objTag.intAt + 4), objTag.intAt + 8, objTag.intAt + objTag.intSize


def raw_bytes(objTag: Tag) -> tuple[int, int]:
    """Where hidden bytes start and end."""
    if objTag.strType != "ArrayProperty" or objTag.strKind != "ByteProperty":
        raise TagError(f"{objTag.strName!r} holds no bytes.")
    return objTag.intAt + 4, objTag.intAt + objTag.intSize


def value(bytData: bytes | bytearray, objTag: Tag) -> Any:
    """A plain value: a number, a text, yes or no, an ID, or a list of texts."""
    strType = objTag.strType
    if strType == "BoolProperty":
        return objTag.blnValue
    if strType in _NUMBERS:
        return _NUMBERS[strType].unpack_from(bytData, objTag.intAt)[0]
    if strType in {"StrProperty", "NameProperty", "EnumProperty"}:
        return text_at(bytData, objTag.intAt)[0]
    if strType == "ByteProperty":
        return bytData[objTag.intAt] if objTag.strKind in {"None", ""} else text_at(bytData, objTag.intAt)[0]
    if strType == "StructProperty" and objTag.strKind == "Guid":
        return id_at(bytData, objTag.intAt)
    if strType == "StructProperty" and objTag.strKind in {"DateTime", "Timespan"}:
        return _LONG.unpack_from(bytData, objTag.intAt)[0]
    if strType == "ArrayProperty" and objTag.strKind in {"StrProperty", "NameProperty", "EnumProperty"}:
        intCount, intAt = number_at(bytData, objTag.intAt), objTag.intAt + 4
        lstTexts = []
        for _ in range(intCount):
            strOne, intAt = text_at(bytData, intAt)
            lstTexts.append(strOne)
        return lstTexts
    raise TagError(f"{objTag.strName!r} is not a plain value.")


def solid(strKind: str) -> bool:
    """Says if a struct holds its numbers directly."""
    return strKind in _SOLID


def starts_list(bytData: bytes | bytearray, intAt: int) -> bool:
    """Says if a list of named values starts here. An ID or other bytes can stand here instead."""
    if intAt + 8 > len(bytData):
        return False
    intLength = number_at(bytData, intAt)
    intType = intAt + 4 + intLength
    if not 1 < intLength < 128 or intType > len(bytData) or bytData[intType - 1]:
        return False
    if bytData[intAt + 4 : intType] == b"None\0":
        return True
    intEnd = intType + 4 + int.from_bytes(bytData[intType : intType + 4], "little")
    return intEnd < intType + 64 and bytData[intType + 4 : intEnd].endswith(b"Property\0")
