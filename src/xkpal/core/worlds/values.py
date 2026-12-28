"""Takes a small piece of a save apart, so that it can be changed, and puts it together again.

`tags` only says where things are. Here a piece becomes ordinary Python values, which may get longer or shorter. What
this module does not understand stays as the bytes it was. `take_apart` proves for every piece that nothing gets lost:
put together again without a change, it must be the same bytes. A piece that fails is never written.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

from xkpal.core.worlds import build, tags
from xkpal.core.worlds.tags import ID_SIZE, NOBODY, TagError, number_at, solid, starts_list

type Fields = dict[str, Value]

_LONG = struct.Struct("<q")
_FORMATS = {
    "IntProperty": struct.Struct("<i"),
    "UInt32Property": struct.Struct("<I"),
    "Int64Property": struct.Struct("<q"),
    "UInt64Property": struct.Struct("<Q"),
    "FloatProperty": struct.Struct("<f"),
    "DoubleProperty": struct.Struct("<d"),
    "UInt16Property": struct.Struct("<H"),
    "Int16Property": struct.Struct("<h"),
}
_TEXTS = {"StrProperty", "NameProperty", "EnumProperty"}


class Wide(str):
    """A text the save keeps in its longer form, although it would not have to."""

    __slots__ = ()


def text_at(bytData: bytes | bytearray, intAt: int) -> tuple[str, int]:
    """Reads a text without losing anything. The game cuts long names, sometimes in the middle of a picture sign."""
    strText, intEnd = tags.text_at(bytData, intAt)
    if number_at(bytData, intAt) >= 0:
        return strText, intEnd
    strText = bytes(bytData[intAt + 4 : intEnd - 2]).decode("utf-16-le", "surrogatepass")
    return (Wide(strText) if strText.isascii() else strText), intEnd


def text(strText: str) -> bytes:
    """A text as it stands in a save."""
    if not isinstance(strText, Wide):
        return build.text(strText)
    bytText = strText.encode("utf-16-le") + b"\0\0"
    return struct.pack("<i", -(len(bytText) // 2)) + bytText


_END = text("None")


@dataclass(slots=True)
class Value:
    """One named value.

    What ``varData`` is depends on the type: a number, a text, yes or no, bytes, a dictionary of named values for a
    struct, a list for an array, and a dictionary for a map of plain values.
    """

    strType: str
    varData: Any
    # What is inside: the kind of a struct, of a list's items, or of a map's keys. ``strOther``: of a map's values.
    strKind: str = ""
    strOther: str = ""
    # The ID the engine writes for a struct or a value. Palworld leaves it empty.
    bytStructId: bytes = NOBODY
    bytOwnId: bytes = b""
    # A list of structs repeats its name and says what the structs are.
    strListName: str = ""
    strListKind: str = ""


def _read_plain(bytData: bytes | bytearray, strType: str, intAt: int) -> tuple[Any, int]:
    """One plain value, as it stands in a map, and where the next one starts."""
    if strType in _TEXTS:
        return text_at(bytData, intAt)
    if strType == "BoolProperty":
        return bool(bytData[intAt]), intAt + 1
    if strType == "ByteProperty":
        return bytData[intAt], intAt + 1
    if strType in _FORMATS:
        objFormat = _FORMATS[strType]
        return objFormat.unpack_from(bytData, intAt)[0], intAt + objFormat.size
    raise TagError(f"{strType} is not a plain value.")


def _write_plain(strType: str, varData: Any) -> bytes:
    """One plain value, as it stands in a map."""
    if strType in _TEXTS:
        return text(varData)
    if strType in {"BoolProperty", "ByteProperty"}:
        return bytes([varData])
    return _FORMATS[strType].pack(varData)


def _read_list(bytData: bytes | bytearray, objValue: Value, intAt: int, intEnd: int) -> Any:
    """The items of an array."""
    if objValue.strKind == "ByteProperty":
        return bytes(bytData[intAt + 4 : intEnd])
    intCount = number_at(bytData, intAt)
    intAt += 4
    if objValue.strKind in _TEXTS or objValue.strKind in _FORMATS or objValue.strKind == "BoolProperty":
        lstPlain = []
        for _ in range(intCount):
            varOne, intAt = _read_plain(bytData, objValue.strKind, intAt)
            lstPlain.append(varOne)
        return lstPlain
    if objValue.strKind != "StructProperty":
        raise TagError(f"A list of {objValue.strKind} is not known.")
    objValue.strListName, intAt = text_at(bytData, intAt)
    _strType, intAt = text_at(bytData, intAt)
    objValue.strListKind, intAt = text_at(bytData, intAt + 8)
    objValue.bytStructId = bytes(bytData[intAt : intAt + ID_SIZE])
    intAt += ID_SIZE + 1
    if solid(objValue.strListKind):
        if not intCount:
            return []
        intEach = (intEnd - intAt) // intCount
        return [bytes(bytData[intStart : intStart + intEach]) for intStart in range(intAt, intEnd, intEach)]
    lstFields = []
    for _ in range(intCount):
        dicFields, intAt = read_fields(bytData, intAt, intEnd)
        lstFields.append(dicFields)
    return lstFields


def _read_map(bytData: bytes | bytearray, objValue: Value, intAt: int) -> dict[Any, Any]:
    """The pairs of a map with plain keys and values."""
    if number_at(bytData, intAt):
        raise TagError("A map with removed keys is not known.")
    dicPairs = {}
    intCount, intAt = number_at(bytData, intAt + 4), intAt + 8
    for _ in range(intCount):
        varKey, intAt = _read_plain(bytData, objValue.strKind, intAt)
        dicPairs[varKey], intAt = _read_plain(bytData, objValue.strOther, intAt)
    return dicPairs


def _read_data(bytData: bytes | bytearray, objValue: Value, intAt: int, intEnd: int) -> Any:
    """What a value holds."""
    strType = objValue.strType
    if strType == "StructProperty":
        if solid(objValue.strKind) or not starts_list(bytData, intAt):
            return bytes(bytData[intAt:intEnd])
        return read_fields(bytData, intAt, intEnd)[0]
    if strType == "ArrayProperty":
        return _read_list(bytData, objValue, intAt, intEnd)
    if strType == "MapProperty":
        return _read_map(bytData, objValue, intAt)
    if strType == "ByteProperty" and objValue.strKind not in {"", "None"}:
        return text_at(bytData, intAt)[0]
    return _read_plain(bytData, strType, intAt)[0]


def read_fields(bytData: bytes | bytearray, intAt: int, intEnd: int) -> tuple[Fields, int]:
    """One list of named values, and where the next one starts."""
    dicFields: Fields = {}
    while True:
        strName, intAt = text_at(bytData, intAt)
        if strName == "None":
            return dicFields, intAt
        strType, intAt = text_at(bytData, intAt)
        intSize = _LONG.unpack_from(bytData, intAt)[0]
        intAt += 8
        objValue = Value(strType, None)
        if strType == "StructProperty":
            objValue.strKind, intAt = text_at(bytData, intAt)
            objValue.bytStructId = bytes(bytData[intAt : intAt + ID_SIZE])
            intAt += ID_SIZE
        elif strType == "BoolProperty":
            objValue.varData = bool(bytData[intAt])
            intAt += 1
        elif strType in {"ByteProperty", "EnumProperty", "ArrayProperty", "SetProperty"}:
            objValue.strKind, intAt = text_at(bytData, intAt)
        elif strType == "MapProperty":
            objValue.strKind, intAt = text_at(bytData, intAt)
            objValue.strOther, intAt = text_at(bytData, intAt)
        if bytData[intAt]:
            objValue.bytOwnId = bytes(bytData[intAt + 1 : intAt + 1 + ID_SIZE])
            intAt += ID_SIZE
        intAt += 1
        if intSize < 0 or intAt + intSize > intEnd:
            raise TagError(f"The value {strName[:40]!r} is longer than its place.")
        if strType != "BoolProperty":
            try:
                objValue.varData = _read_data(bytData, objValue, intAt, intAt + intSize)
            except (TagError, struct.error, IndexError):
                # Something this app does not know. It stays as it is.
                objValue.varData = Kept(bytes(bytData[intAt : intAt + intSize]))
        dicFields[strName] = objValue
        intAt += intSize


class Kept(bytes):
    """The bytes of a value that nobody understood. They are written back as they were."""


def _write_list(objValue: Value, strName: str) -> bytes:
    """The items of an array."""
    lstItems = objValue.varData
    if objValue.strKind == "ByteProperty":
        return struct.pack("<i", len(lstItems)) + bytes(lstItems)
    bytCount = struct.pack("<i", len(lstItems))
    if objValue.strKind != "StructProperty":
        return bytCount + b"".join(_write_plain(objValue.strKind, varOne) for varOne in lstItems)
    bytItems = b"".join(varOne if isinstance(varOne, bytes) else write_fields(varOne) for varOne in lstItems)
    return b"".join(
        (
            bytCount,
            text(objValue.strListName or strName),
            text("StructProperty"),
            _LONG.pack(len(bytItems)),
            text(objValue.strListKind),
            objValue.bytStructId,
            b"\0",
            bytItems,
        )
    )


def _write_data(objValue: Value, strName: str) -> bytes:
    """What a value holds, as bytes."""
    varData, strType = objValue.varData, objValue.strType
    if isinstance(varData, Kept):
        return varData
    if strType == "StructProperty":
        return varData if isinstance(varData, bytes) else write_fields(varData)
    if strType == "ArrayProperty":
        return _write_list(objValue, strName)
    if strType == "MapProperty":
        lstPairs = [
            _write_plain(objValue.strKind, varKey) + _write_plain(objValue.strOther, varOne)
            for varKey, varOne in varData.items()
        ]
        return struct.pack("<ii", 0, len(lstPairs)) + b"".join(lstPairs)
    if strType == "ByteProperty" and objValue.strKind not in {"", "None"}:
        return text(varData)
    return _write_plain(strType, varData)


def write_fields(dicFields: Fields) -> bytes:
    """A list of named values as bytes, with its end."""
    lstParts = []
    for strName, objValue in dicFields.items():
        strType = objValue.strType
        bytData, bytNotes = b"", b""
        if strType == "BoolProperty":
            bytNotes = bytes([objValue.varData])
        else:
            bytData = _write_data(objValue, strName)
        if strType == "StructProperty":
            bytNotes = text(objValue.strKind) + objValue.bytStructId
        elif strType in {"ByteProperty", "EnumProperty", "ArrayProperty", "SetProperty"}:
            bytNotes = text(objValue.strKind)
        elif strType == "MapProperty":
            bytNotes = text(objValue.strKind) + text(objValue.strOther)
        bytOwn = b"\1" + objValue.bytOwnId if objValue.bytOwnId else b"\0"
        lstParts += [text(strName), text(strType), _LONG.pack(len(bytData)), bytNotes, bytOwn, bytData]
    return b"".join(lstParts) + _END


def take_apart(bytData: bytes | bytearray, intAt: int, intEnd: int) -> tuple[Fields, int]:
    """One list of named values, proved to come back as the same bytes. Also says where the next one starts."""
    dicFields, intNext = read_fields(bytData, intAt, intEnd)
    if write_fields(dicFields) != bytes(bytData[intAt:intNext]):
        raise TagError("This part of the save has something in it that this app cannot write back.")
    return dicFields, intNext


# Making new values


def number(intValue: int, *, blnLong: bool = False) -> Value:
    """A whole number."""
    return Value("Int64Property" if blnLong else "IntProperty", intValue)


def small(intValue: int) -> Value:
    """A whole number up to 255."""
    return Value("ByteProperty", intValue, "None")


def decimal(dblValue: float) -> Value:
    """A decimal number."""
    return Value("FloatProperty", dblValue)


def flag(blnValue: bool) -> Value:
    """Yes or no."""
    return Value("BoolProperty", blnValue)


def words(strValue: str) -> Value:
    """A text somebody typed."""
    return Value("StrProperty", strValue)


def name(strValue: str) -> Value:
    """A name the game knows."""
    return Value("NameProperty", strValue)


def choice(strKind: str, strValue: str) -> Value:
    """One of the game's own choices."""
    return Value("EnumProperty", f"{strKind}::{strValue}", strKind)


def names(lstValues: list[str]) -> Value:
    """A list of names the game knows."""
    return Value("ArrayProperty", lstValues, "NameProperty")


def choices(lstValues: list[str]) -> Value:
    """A list of the game's own choices."""
    return Value("ArrayProperty", lstValues, "EnumProperty")


def group(strKind: str, dicFields: Fields) -> Value:
    """Values that belong together."""
    return Value("StructProperty", dicFields, strKind)


def groups(strName: str, strKind: str, lstFields: list[Any]) -> Value:
    """A list of such groups."""
    return Value("ArrayProperty", lstFields, "StructProperty", strListName=strName, strListKind=strKind)


def an_id(bytId: bytes) -> Value:
    """An ID."""
    return Value("StructProperty", bytId, "Guid")


def fixed(dblValue: float) -> Value:
    """A number the game keeps in thousandths, such as health."""
    return group("FixedPoint64", {"Value": number(round(dblValue * 1000), blnLong=True)})
