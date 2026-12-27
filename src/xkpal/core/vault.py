"""Keeps secrets in the password store that comes with the system."""

from __future__ import annotations

import logging
from typing import Any

from .layout import MAC, WINDOWS

log = logging.getLogger(__name__)

SERVICE = "xKiller Palworld Server Manager"
NAME = "Windows Credential Manager" if WINDOWS else "Keychain" if MAC else "the system's password store"

_store: Any = None


def _open() -> Any:
    """Each store is named directly, so nothing else installed here can offer itself in its place."""
    global _store
    if _store is None:
        if WINDOWS:
            from keyring.backends.Windows import WinVaultKeyring as Store
        elif MAC:
            from keyring.backends.macOS import Keyring as Store
        else:
            from keyring.backends.SecretService import Keyring as Store
        _store = Store()
    return _store


def usable() -> bool:
    """Some Linux systems have no password store at all."""
    try:
        _open().get_password(SERVICE, "check")
    except Exception:
        log.info("There is no password store that can be used", exc_info=True)
        return False
    return True


def get(name: str) -> str:
    try:
        return _open().get_password(SERVICE, name) or ""
    except Exception:
        log.exception("The password store could not be read")
        return ""


def put(name: str, value: str) -> None:
    """Raises OSError when it cannot be kept."""
    try:
        _open().set_password(SERVICE, name, value)
    except Exception as error:
        words = f"{NAME[0].upper()}{NAME[1:]} did not accept it."
        raise OSError(words if WINDOWS or MAC else f"{words} Install GNOME Keyring or KWallet, then try again.") from error


def forget(name: str) -> None:
    try:
        store = _open()
        if store.get_password(SERVICE, name) is not None:
            store.delete_password(SERVICE, name)
    except Exception:
        log.exception("It could not be removed from the password store")
