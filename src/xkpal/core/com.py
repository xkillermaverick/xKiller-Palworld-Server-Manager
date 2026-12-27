"""Talks to parts of Windows that can only be reached through COM: a table of numbered functions behind a pointer.

The numbers and names come from Microsoft's header files.
"""

from __future__ import annotations

import ctypes
import uuid
from typing import Any


class Guid(ctypes.Structure):
    """A name of 16 bytes that Windows gives to every kind of object."""

    _fields_ = (("bytAll", ctypes.c_ubyte * 16),)


def guid(strText: str) -> Guid:
    """Turns the written form of such a name into its 16 bytes."""
    return Guid((ctypes.c_ubyte * 16)(*uuid.UUID(strText).bytes_le))


def call(ptrObject: ctypes.c_void_p, intNumber: int, *tupGiven: Any) -> None:
    """Calls one numbered function of a COM object, and raises an error when it fails."""
    ptrTable = ctypes.cast(ptrObject, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    typFunction = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *(type(varItem) for varItem in tupGiven))
    intResult = typFunction(ptrTable[intNumber])(ptrObject, *tupGiven)
    if intResult < 0:
        raise OSError(f"Windows refused this with error {intResult & 0xFFFFFFFF:#x}.")


def other_side(ptrObject: ctypes.c_void_p, strWanted: str) -> ctypes.c_void_p:
    """Asks a COM object for another set of its functions."""
    ptrFound, objWanted = ctypes.c_void_p(), guid(strWanted)
    call(ptrObject, 0, ctypes.pointer(objWanted), ctypes.pointer(ptrFound))
    return ptrFound


def release(ptrObject: ctypes.c_void_p) -> None:
    """Lets go of a COM object."""
    if ptrObject:
        ptrTable = ctypes.cast(ptrObject, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(ptrTable[2])(ptrObject)
