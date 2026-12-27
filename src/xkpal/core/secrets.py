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

log = logging.getLogger(__name__)

_ENTROPY = b"xKiller Palworld Server Manager"
# Written in the file in place of a value that is in the password store. Never valid base64.
_ELSEWHERE = "@"


class SecretError(RuntimeError):
    pass


if sys.platform == "win32":
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = (("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char)))

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _blob_pointer = ctypes.POINTER(_Blob)
    for _name in ("CryptProtectData", "CryptUnprotectData"):
        _function = getattr(_crypt32, _name)
        _function.argtypes = (
            _blob_pointer,
            ctypes.c_void_p,
            _blob_pointer,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            _blob_pointer,
        )
        _function.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _blob(data: bytes) -> tuple[_Blob, ctypes.Array[ctypes.c_char]]:
        buffer = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    def _transform(name: str, data: bytes) -> bytes:
        source, keep_source = _blob(data)
        entropy, keep_entropy = _blob(_ENTROPY)
        output = _Blob()
        no_prompt = 0x1
        worked = getattr(_crypt32, name)(
            ctypes.byref(source), None, ctypes.byref(entropy), None, None, no_prompt, ctypes.byref(output)
        )
        del keep_source, keep_entropy
        if not worked:
            raise SecretError(f"Windows could not process the secret (error {ctypes.get_last_error()}).")
        try:
            return ctypes.string_at(output.data, output.size)
        finally:
            _kernel32.LocalFree(output.data)

    def _protect(data: bytes) -> bytes:
        return _transform("CryptProtectData", data)

    def _unprotect(data: bytes) -> bytes:
        return _transform("CryptUnprotectData", data)

    ENCRYPTED = True
else:

    def _protect(data: bytes) -> bytes:
        return data

    def _unprotect(data: bytes) -> bytes:
        return data

    ENCRYPTED = False


class SecretStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        stored = read_json(path)
        self._values: dict[str, str] = (
            {str(key): str(value) for key, value in stored.items()} if isinstance(stored, dict) else {}
        )

    def _place(self, name: str) -> str:
        """Extra servers have their own folder, so their secrets never mix."""
        return f"{name} {hashlib.sha256(str(self._path).encode()).hexdigest()[:12]}"

    def has(self, name: str) -> bool:
        return name in self._values

    def get(self, name: str) -> str:
        encoded = self._values.get(name)
        if not encoded:
            return ""
        if encoded == _ELSEWHERE:
            return vault.get(self._place(name))
        try:
            return _unprotect(base64.b64decode(encoded)).decode("utf-8")
        except (SecretError, ValueError):
            log.warning("The saved value for %s cannot be read by this account", name)
            return ""

    def set(self, name: str, value: str) -> None:
        with self._lock:
            if self._values.get(name) == _ELSEWHERE and not value:
                vault.forget(self._place(name))
            if not value:
                self._values.pop(name, None)
            elif not ENCRYPTED and vault.usable():
                vault.put(self._place(name), value)
                self._values[name] = _ELSEWHERE
            else:
                self._values[name] = base64.b64encode(_protect(value.encode("utf-8"))).decode("ascii")
            write_json(self._path, self._values, private=True)
