"""Settings that make it easy for a stranger to get in, each with the page where it is changed."""

from __future__ import annotations

import ctypes
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import ini
from ..layout import MAC, WINDOWS

if TYPE_CHECKING:
    from ..engine import Engine

# Shorter passwords are found by trying, because the server never makes anybody wait.
LONG_ENOUGH = 10
_COMMON = ("admin", "password", "palworld", "server", "123", "qwerty", "letmein", "changeme", "test")


@dataclass(frozen=True, slots=True)
class Opening:
    """One thing that stands open."""

    strTitle: str
    strWords: str
    # The page of the app, with the part of it that is meant.
    strPage: str
    strButton: str


def weak(strPassword: str) -> bool:
    """Says if a password is found quickly by trying."""
    strPlain = strPassword.casefold()
    return (
        len(strPassword) < LONG_ENOUGH
        or len(set(strPlain)) < 5
        or strPassword.isdecimal()
        or any(strPlain.strip("0123456789!.-_") == strWord for strWord in _COMMON)
    )


def all_rights() -> bool:
    """Says if this app, and so the server it starts, may change everything on this computer."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin()) if WINDOWS else os.geteuid() == 0
    except (AttributeError, OSError):
        return False


def _passwords(dicValues: Mapping[str, str]) -> Iterator[Opening]:
    """What is wrong with the passwords in the world settings."""
    strAdmin, strJoin = (ini.unquote(dicValues.get(strKey, "")) for strKey in ("AdminPassword", "ServerPassword"))
    blnReachable = any(dicValues.get(strKey, "").strip().lower() == "true" for strKey in ("RESTAPIEnabled", "RCONEnabled"))
    if strAdmin and strAdmin == strJoin:
        yield Opening(
            "The join password is also the admin password",
            "Everybody who can join can also kick, ban and change things. Use two different ones.",
            "world:AdminPassword",
            "Change it",
        )
    elif weak(strAdmin) and (blnReachable or strAdmin):
        yield Opening(
            "The admin password is easy to guess" if strAdmin else "There is no admin password",
            f"Use at least {LONG_ENOUGH} signs that are no word. The server lets anybody try as often as they like.",
            "world:AdminPassword",
            "Change it",
        )


def find(objEngine: Engine) -> list[Opening]:
    """Everything that stands open now."""
    lstFound: list[Opening] = []
    if objEngine.objWorld is not None:
        lstFound += _passwords(objEngine.objWorld.raw())
    objSite = objEngine.settings.objSite
    if objEngine.objFeatures.is_on("site") and objSite.strReach == "everywhere":
        if not objSite.blnSecure:
            strWords = "Passwords travel to it in the open. Turn on the secure connection, or let only this network in."
            lstFound.append(
                Opening("The control site is on the internet without protection", strWords, "remote:own", "Change it")
            )
        elif objSite.strTwoStep != "needed":
            strWords = "A stolen password is enough to get in. With the two-step code it is not."
            lstFound.append(
                Opening("The control site does not ask everybody for a two-step code", strWords, "remote:own", "Change it")
            )
    # A container and a sandbox take these rights away again.
    if not MAC and not objEngine.distant and objEngine.settings.objServer.objWay.strWay == "direct" and all_rights():
        strWho = "an administrator" if WINDOWS else "root"
        lstFound.append(
            Opening(
                f"The server runs as {strWho}",
                "Whoever finds a hole in the game or in a mod gets the whole computer. Start this app without these rights, "
                "or run the server in a sandbox.",
                "server",
                "Ways to run it",
            )
        )
    return lstFound
