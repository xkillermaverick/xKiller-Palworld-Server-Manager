"""Turns a save into a text file people can read and change, and back into a save.

The text is JSON. Everything this app understands is written plainly. Whatever it does not understand is kept as bytes,
so a save that is turned into text and back is the same, byte for byte. That is checked before anything is written.
"""

from __future__ import annotations

import base64
import json
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

from xkpal.core.files import write_atomic
from xkpal.core.worlds.build import text
from xkpal.core.worlds.savefile import SaveError, SaveFile, open_file
from xkpal.core.worlds.tags import (
    ID_SIZE,
    Tag,
    TagError,
    id_at,
    id_bytes,
    id_text,
    items,
    map_start,
    raw_bytes,
    read_header,
    solid,
    starts_list,
    tags,
    text_at,
    value,
)

_FORMAT = "xkiller-palworld-save"
_VERSION = 1
_BYTES = "bytes"
_NUMBERS = {
    "IntProperty": "<i",
    "UInt32Property": "<I",
    "Int64Property": "<q",
    "UInt64Property": "<Q",
    "FloatProperty": "<f",
    "DoubleProperty": "<d",
    "UInt16Property": "<H",
    "Int16Property": "<h",
}
_TEXTS = {"StrProperty", "NameProperty", "EnumProperty"}
_NONE = text("None")
type Node = dict[str, Any]


def _raw(bytPart: bytes | bytearray | memoryview) -> str:
    """Bytes as text."""
    return base64.b64encode(bytPart).decode("ascii")


# Save to text


class _Reader:
    """Reads an opened save into plain lists and values.

    A careful reader turns every value back at once and keeps the bytes of any value that comes back different. That is
    slow, so it is only used for a save that did not come back the same as a whole.
    """

    def __init__(self, bytData: bytearray, blnCareful: bool = False) -> None:
        """Starts with nothing read."""
        self.bytData = bytData
        self.blnCareful = blnCareful

    def list_at(self, intAt: int, intEnd: int) -> tuple[list[Node], int]:
        """One list of named values, and where the next thing starts."""
        lstNodes = []
        for objTag in tags(self.bytData, intAt, intEnd):
            lstNodes.append(self.node(objTag))
            intAt = objTag.intAt + objTag.intSize
        return lstNodes, intAt + len(_NONE)

    def node(self, objTag: Tag) -> Node:
        """One named value. Its bytes are kept as they are when they cannot be read or would not come back the same."""
        dicNode: Node = {"name": objTag.strName, "type": objTag.strType}
        if objTag.strKind:
            dicNode["kind"] = objTag.strKind
        if objTag.strOther:
            dicNode["to"] = objTag.strOther
        bytWhole = memoryview(self.bytData)[objTag.intAt : objTag.intAt + objTag.intSize]
        try:
            dicFull = dicNode | self._inside(objTag)
            if not self.blnCareful or _inside_bytes(dicFull) == bytWhole:
                return dicFull
        except (TagError, struct.error, ValueError, UnicodeError):
            pass
        return dicNode | {_BYTES: _raw(bytWhole)}

    def _inside(self, objTag: Tag) -> Node:
        """What a value holds."""
        intAt, intEnd = objTag.intAt, objTag.intAt + objTag.intSize
        if objTag.strType == "StructProperty":
            if objTag.strKind == "Guid":
                return {"value": id_text(id_at(self.bytData, intAt))}
            if solid(objTag.strKind):
                raise TagError("Kept as bytes.")
            return {"values": self._closed_list(intAt, intEnd)}
        if objTag.strType == "ArrayProperty" and objTag.strKind == "ByteProperty":
            intFrom, intTo = raw_bytes(objTag)
            if intTo - intFrom > ID_SIZE and starts_list(self.bytData, intFrom):
                lstNodes, intRest = self.list_at(intFrom, intTo)
                return {"hidden": lstNodes, "rest": _raw(self.bytData[intRest:intTo])}
            return {"data": _raw(self.bytData[intFrom:intTo])}
        if objTag.strType == "ArrayProperty" and objTag.strKind == "StructProperty":
            strKind, intCount, intFrom, intTo = items(self.bytData, objTag)
            strInner, _intNext = text_at(self.bytData, intAt + 4)
            if solid(strKind):
                raise TagError("Kept as bytes.")
            lstItems = []
            for _ in range(intCount):
                lstNodes, intFrom = self.list_at(intFrom, intTo)
                lstItems.append(lstNodes)
            return {"items": lstItems, "item_name": strInner, "item_kind": strKind}
        if objTag.strType == "MapProperty":
            return self._map(objTag)
        return {"value": value(self.bytData, objTag)}

    def _closed_list(self, intAt: int, intEnd: int) -> list[Node]:
        """A list that has to end exactly where its struct ends."""
        lstNodes, intLast = self.list_at(intAt, intEnd)
        if intLast != intEnd:
            raise TagError("The list does not end where it should.")
        return lstNodes

    def _map(self, objTag: Tag) -> Node:
        """Pairs of a key and a value."""
        intCount, intAt, intEnd = map_start(self.bytData, objTag)
        lstPairs = []
        for _ in range(intCount):
            varKey, intAt = self._side(objTag.strKind, intAt, intEnd)
            varValue, intAt = self._side(objTag.strOther, intAt, intEnd)
            lstPairs.append([varKey, varValue])
        return {"pairs": lstPairs}

    def _side(self, strType: str, intAt: int, intEnd: int) -> tuple[Any, int]:
        """The key or the value of one pair."""
        if strType == "StructProperty":
            if starts_list(self.bytData, intAt):
                return self.list_at(intAt, intEnd)
            return id_text(id_at(self.bytData, intAt)), intAt + ID_SIZE
        if strType in _TEXTS:
            return text_at(self.bytData, intAt)
        if strType == "BoolProperty":
            return bool(self.bytData[intAt]), intAt + 1
        strCode = _NUMBERS.get(strType, "<B")
        return struct.unpack_from(strCode, self.bytData, intAt)[0], intAt + struct.calcsize(strCode)


# Text to save


def _list_bytes(lstNodes: list[Node]) -> bytes:
    """One list of named values, with its end."""
    return b"".join([*(_node_bytes(dicNode) for dicNode in lstNodes), _NONE])


def _node_bytes(dicNode: Node) -> bytes:
    """One named value as it stands in the save."""
    strType = dicNode["type"]
    bytInside = _inside_bytes(dicNode)
    bytNotes = b""
    if strType == "StructProperty":
        bytNotes = text(dicNode["kind"]) + bytes(ID_SIZE)
    elif strType == "BoolProperty":
        bytNotes = bytes([bool(dicNode["value"])])
    elif strType == "MapProperty":
        bytNotes = text(dicNode["kind"]) + text(dicNode["to"])
    elif "kind" in dicNode:
        bytNotes = text(dicNode["kind"])
    return text(dicNode["name"]) + text(strType) + struct.pack("<q", len(bytInside)) + bytNotes + b"\0" + bytInside


def _side_bytes(strType: str, varValue: Any) -> bytes:
    """The key or the value of one pair."""
    if strType == "StructProperty":
        return id_bytes(varValue) if isinstance(varValue, str) else _list_bytes(varValue)
    if strType in _TEXTS:
        return text(varValue)
    if strType == "BoolProperty":
        return bytes([bool(varValue)])
    return struct.pack(_NUMBERS.get(strType, "<B"), varValue)


def _inside_bytes(dicNode: Node) -> bytes:
    """What stands inside a value."""
    if _BYTES in dicNode:
        return base64.b64decode(dicNode[_BYTES], validate=True)
    strType = dicNode["type"]
    if strType == "StructProperty":
        return id_bytes(dicNode["value"]) if "value" in dicNode else _list_bytes(dicNode["values"])
    if "hidden" in dicNode or "data" in dicNode:
        bytPart = base64.b64decode(dicNode.get("data") or dicNode.get("rest") or "", validate=True)
        if "hidden" in dicNode:
            bytPart = _list_bytes(dicNode["hidden"]) + bytPart
        return struct.pack("<i", len(bytPart)) + bytPart
    if "items" in dicNode:
        bytItems = b"".join(_list_bytes(lstNodes) for lstNodes in dicNode["items"])
        return b"".join(
            (
                struct.pack("<i", len(dicNode["items"])),
                text(dicNode["item_name"]) + text("StructProperty") + struct.pack("<q", len(bytItems)),
                text(dicNode["item_kind"]) + bytes(ID_SIZE) + b"\0",
                bytItems,
            )
        )
    if "pairs" in dicNode:
        lstPairs = [
            _side_bytes(dicNode["kind"], varKey) + _side_bytes(dicNode["to"], varValue)
            for varKey, varValue in dicNode["pairs"]
        ]
        return struct.pack("<ii", 0, len(lstPairs)) + b"".join(lstPairs)
    varValue = dicNode["value"]
    if strType == "BoolProperty":
        return b""
    if strType in _NUMBERS:
        return struct.pack(_NUMBERS[strType], varValue)
    if isinstance(varValue, list):
        return struct.pack("<i", len(varValue)) + b"".join(text(strOne) for strOne in varValue)
    return text(varValue) if isinstance(varValue, str) else bytes([varValue])


# The two directions


def to_text(objSave: SaveFile) -> str:
    """An opened save as JSON."""
    strClass, intAt = read_header(objSave.bytData)
    for blnCareful in (False, True):
        lstNodes, intRest = _Reader(objSave.bytData, blnCareful).list_at(intAt, len(objSave.bytData))
        dicWhole = {
            "format": _FORMAT,
            "version": _VERSION,
            "what": strClass,
            "beginning": _raw(objSave.bytData[: intAt - len(text(strClass))]),
            "values": lstNodes,
            "end": _raw(objSave.bytData[intRest:]),
        }
        strText = json.dumps(dicWhole, ensure_ascii=False, indent=1)
        try:
            if _whole_bytes(json.loads(strText)) == objSave.bytData:
                return strText
        except (TypeError, ValueError, struct.error):
            pass
    raise SaveError("This save has something in it that would get lost as text, so nothing was written.")


def _whole_bytes(dicWhole: Node) -> bytes:
    """The whole save that a text file stands for."""
    return b"".join(
        (
            base64.b64decode(dicWhole["beginning"], validate=True),
            text(dicWhole["what"]),
            _list_bytes(dicWhole["values"]),
            base64.b64decode(dicWhole["end"], validate=True),
        )
    )


def from_text(strText: str) -> SaveFile:
    """A save from JSON that this app made."""
    try:
        dicWhole = json.loads(strText)
        if not isinstance(dicWhole, dict) or dicWhole.get("format") != _FORMAT:
            raise SaveError("This text file was not made by this app, so it cannot become a save.")
        if dicWhole.get("version") != _VERSION:
            raise SaveError("This text file was made by a newer version of this app.")
        bytData = _whole_bytes(dicWhole)
        # Reading it once finds a mistake now, and not when the game opens the save.
        _strClass, intAt = read_header(bytData)
        _Reader(bytearray(bytData)).list_at(intAt, len(bytData))
    except json.JSONDecodeError as excWhy:
        raise SaveError(f"There is a typing mistake in line {excWhy.lineno} of the text file.") from excWhy
    except RecursionError as excWhy:
        raise SaveError("This text file was not made by this app, so it cannot become a save.") from excWhy
    except (KeyError, TypeError, ValueError, struct.error, TagError) as excWhy:
        raise SaveError(f"Something in the text file does not fit a save: {excWhy}") from excWhy
    return SaveFile(bytearray(bytData), "none")


def convert_file(
    pthFrom: Path, pthTo: Path, fncShow: Callable[[str, float], None] = lambda _strWhat, _dblDone: None
) -> None:
    """Turns a save into JSON or JSON into a save, by what the first file is."""
    if pthFrom.resolve() == pthTo.resolve():
        raise SaveError("Choose another name, so the original is kept.")
    fncShow("Opening the file", 0.0)
    if pthFrom.suffix.lower() == ".json":
        try:
            strText = pthFrom.read_text("utf-8-sig")
        except UnicodeError as excWhy:
            raise SaveError("This text file was not made by this app, so it cannot become a save.") from excWhy
        except OSError as excWhy:
            raise SaveError(f"The text file cannot be read: {excWhy}") from excWhy
        objSave = from_text(strText)
        fncShow("Writing the save", 0.6)
        objSave.write(pthTo)
        return
    objSave = open_file(pthFrom)
    fncShow("Writing the text file", 0.3)
    try:
        strText = to_text(objSave)
    except TagError as excWhy:
        raise SaveError(f"The save is damaged, so it cannot become text. {excWhy}") from excWhy
    write_atomic(pthTo, strText.encode("utf-8"))
