"""Who shares an address with somebody who is banned: often the same person with another account, sometimes a brother.

So it is only told. Of a banned person's address the app keeps a fingerprint beside the server, and of everybody else
nothing that outlives the app.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from pathlib import Path

from ..files import read_json, write_json

_MOST = 1000


def address(strSaid: str) -> str:
    """The address in what a server writes, without its port. Nothing for one at home, which many people can have."""
    strSaid = strSaid.strip().lstrip("/")
    mchIs = re.match(r"\[([0-9a-fA-F:.]+)\]|(\d{1,3}(?:\.\d{1,3}){3})|([0-9a-fA-F:]+)$", strSaid)
    try:
        objIs = ipaddress.ip_address(next(strOne for strOne in mchIs.groups() if strOne) if mchIs else "")
    except ValueError:
        return ""
    return str(objIs) if objIs.is_global else ""


class Neighbours:
    """The addresses of one server."""

    def __init__(self, pthFile: Path) -> None:
        """``pthFile`` keeps the fingerprints of the banned ones."""
        self._pthFile = pthFile
        self._dicSeen: dict[str, str] = {}

    @staticmethod
    def _print(strAddress: str) -> str:
        """An address as a word that says nothing about it."""
        return hashlib.sha256(b"outpost" + strAddress.encode()).hexdigest()[:32]

    def _banned(self) -> dict[str, str]:
        """The names by fingerprint."""
        varIs = read_json(self._pthFile)
        return {str(strOne): str(strName) for strOne, strName in varIs.items()} if isinstance(varIs, dict) else {}

    def came(self, strName: str, strSaid: str) -> str:
        """Notes from where somebody came. Gives the name of a banned one who came from there too, or nothing."""
        strFrom = address(strSaid)
        if not strName or not strFrom:
            return ""
        if len(self._dicSeen) >= _MOST:
            self._dicSeen.pop(next(iter(self._dicSeen)))
        self._dicSeen[strName.casefold()] = self._print(strFrom)
        strOther = self._banned().get(self._print(strFrom), "")
        return strOther if strOther.casefold() != strName.casefold() else ""

    def ban(self, strName: str) -> None:
        """Keeps the fingerprint of somebody who was banned, when it is known."""
        if strPrint := self._dicSeen.get(strName.casefold()):
            self._pthFile.parent.mkdir(parents=True, exist_ok=True)
            write_json(self._pthFile, dict(list({**self._banned(), strPrint: strName}.items())[-_MOST:]))

    def unban(self, strName: str) -> None:
        """Forgets it again."""
        dicBanned = self._banned()
        dicLeft = {strOne: strIs for strOne, strIs in dicBanned.items() if strIs.casefold() != strName.casefold()}
        if len(dicLeft) != len(dicBanned):
            write_json(self._pthFile, dicLeft)
