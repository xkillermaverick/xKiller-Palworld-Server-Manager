"""Passwords and tokens, kept so that only the signed-in user can read them.

On Windows, Data Protection ties the stored value to the Windows account, so the file is
useless if it is copied to another computer. On a Mac and on Linux they go in the system's
password store. A Linux system without one keeps them in a file only that user can open.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import logging
import sys
import threading
from pathlib import Path

from . import vault
from .files import read_json, write_json

logApp = logging.getLogger(__name__)

_ENTROPY = b"xKiller Palworld Server Manager"
# Written in the file in place of a value that is in the password store. Never valid base64.
_ELSEWHERE = "@"


class SecretError(RuntimeError):
    """A password could not be encrypted or read."""

    pass


if sys.platform == "win32":
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        """How Windows wants to be given bytes."""

        _fields_ = (("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char)))

    _objCrypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _objKernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _typBlobPointer = ctypes.POINTER(_Blob)
    for _strName in ("CryptProtectData", "CryptUnprotectData"):
        _varFunction = getattr(_objCrypt32, _strName)
        _varFunction.argtypes = (
            _typBlobPointer,
            ctypes.c_void_p,
            _typBlobPointer,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            _typBlobPointer,
        )
        _varFunction.restype = wintypes.BOOL
    _objKernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    _objKernel32.LocalFree.restype = ctypes.c_void_p

    def _blob(bytData: bytes) -> tuple[_Blob, ctypes.Array[ctypes.c_char]]:
        """Wraps bytes for Windows. The second value must be kept until Windows is done."""
        objBuffer = ctypes.create_string_buffer(bytData, len(bytData))
        return _Blob(len(bytData), ctypes.cast(objBuffer, ctypes.POINTER(ctypes.c_char))), objBuffer

    def _transform(strName: str, bytData: bytes) -> bytes:
        """Lets Windows encrypt or decrypt for this user account only."""
        objSource, objKeepSource = _blob(bytData)
        objEntropy, objKeepEntropy = _blob(_ENTROPY)
        objOutput = _Blob()
        intNoPrompt = 0x1
        varWorked = getattr(_objCrypt32, strName)(
            ctypes.byref(objSource), None, ctypes.byref(objEntropy), None, None, intNoPrompt, ctypes.byref(objOutput)
        )
        del objKeepSource, objKeepEntropy
        if not varWorked:
            raise SecretError(f"Windows could not process the secret (error {ctypes.get_last_error()}).")
        try:
            return ctypes.string_at(objOutput.data, objOutput.size)
        finally:
            _objKernel32.LocalFree(objOutput.data)

    def _protect(bytData: bytes) -> bytes:
        """Encrypts with the key of this Windows account."""
        return _transform("CryptProtectData", bytData)

    def _unprotect(bytData: bytes) -> bytes:
        """Decrypts with the key of this Windows account."""
        return _transform("CryptUnprotectData", bytData)

    ENCRYPTED = True
else:

    def _protect(bytData: bytes) -> bytes:
        """Without Windows there is no encryption here. The file is readable by this user only."""
        return bytData

    def _unprotect(bytData: bytes) -> bytes:
        """The other direction of the same."""
        return bytData

    ENCRYPTED = False


class SecretStore:
    """Keeps the passwords, encrypted by the computer where that is possible."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the encrypted values. They are only decrypted when asked for."""
        self._pthLocation = pthLocation
        self._lckGuard = threading.Lock()
        varStored = read_json(pthLocation)
        self._dicValues: dict[str, str] = (
            {str(strKey): str(varValue) for strKey, varValue in varStored.items()} if isinstance(varStored, dict) else {}
        )

    def _place(self, strName: str) -> str:
        """Extra servers have their own folder, so their secrets never mix."""
        return f"{strName} {hashlib.sha256(str(self._pthLocation).encode()).hexdigest()[:12]}"

    def has(self, strName: str) -> bool:
        """Says if there is a value, without reading it."""
        return strName in self._dicValues

    def get(self, strName: str) -> str:
        """Reads one password, or nothing when this account cannot read it."""
        strEncoded = self._dicValues.get(strName)
        if not strEncoded:
            return ""
        if strEncoded == _ELSEWHERE:
            return vault.get(self._place(strName))
        try:
            return _unprotect(base64.b64decode(strEncoded)).decode("utf-8")
        except (SecretError, ValueError):
            logApp.warning("The saved value for %s cannot be read by this account", strName)
            return ""

    def set(self, strName: str, strValue: str) -> None:
        """Keeps one password. An empty one is removed."""
        with self._lckGuard:
            if self._dicValues.get(strName) == _ELSEWHERE and not strValue:
                vault.forget(self._place(strName))
            if not strValue:
                self._dicValues.pop(strName, None)
            elif not ENCRYPTED and vault.usable():
                vault.put(self._place(strName), strValue)
                self._dicValues[strName] = _ELSEWHERE
            else:
                self._dicValues[strName] = base64.b64encode(_protect(strValue.encode("utf-8"))).decode("ascii")
            write_json(self._pthLocation, self._dicValues, blnPrivate=True)
