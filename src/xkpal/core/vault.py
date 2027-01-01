"""Keeps secrets in the password store that comes with the system."""

from __future__ import annotations

import logging
from typing import Any

from .layout import MAC, WINDOWS

logApp = logging.getLogger(__name__)

# The name the app had first. Everything that is in the password store already is filed under it.
SERVICE = "xKiller Palworld Server Manager"
NAME = "Windows Credential Manager" if WINDOWS else "Keychain" if MAC else "the system's password store"

_varStore: Any = None
_setSaid: set[str] = set()


def _say_once(strWords: str, excError: Exception) -> None:
    """Writes it down one time. A computer without a password store would fill the log otherwise."""
    if strWords not in _setSaid:
        _setSaid.add(strWords)
        logApp.warning("%s: %s", strWords, excError)


def _open() -> Any:
    """Each store is named directly, so nothing else installed here can offer itself in its place."""
    global _varStore
    if _varStore is None:
        if WINDOWS:
            from keyring.backends.Windows import WinVaultKeyring as Store
        elif MAC:
            from keyring.backends.macOS import Keyring as Store
        else:
            from keyring.backends.SecretService import Keyring as Store
        _varStore = Store()
    return _varStore


def usable() -> bool:
    """Some Linux systems have no password store at all."""
    try:
        _open().get_password(SERVICE, "check")
    except Exception as excError:
        _say_once("There is no password store that can be used", excError)
        return False
    return True


def get(strName: str) -> str:
    """Reads one password from the computer's password store."""
    try:
        return _open().get_password(SERVICE, strName) or ""
    except Exception as excError:
        _say_once("The password store could not be read", excError)
        return ""


def put(strName: str, strValue: str) -> None:
    """Raises OSError when it cannot be kept."""
    try:
        _open().set_password(SERVICE, strName, strValue)
    except Exception as excError:
        raise OSError(
            "The password store did not accept it."
            if WINDOWS or MAC
            else "The password store did not accept it. Install GNOME Keyring or KWallet, then try again."
        ) from excError


def forget(strName: str) -> None:
    """Removes one password from the computer's password store."""
    try:
        varStore = _open()
        if varStore.get_password(SERVICE, strName) is not None:
            varStore.delete_password(SERVICE, strName)
    except Exception as excError:
        _say_once("It could not be removed from the password store", excError)
