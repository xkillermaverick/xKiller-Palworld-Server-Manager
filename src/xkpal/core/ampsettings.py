"""World settings of a server that AMP runs.

AMP keeps them in a file of its own and writes PalWorldSettings.ini from it at every start, so what is only changed in
that file is gone then. Everything changed in this app therefore goes to AMP too, under the names the game has. What
AMP cannot take now waits, also when this app is closed, and goes along before the next start at the latest.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from pathlib import Path

from . import catalog, ini
from .files import read_json, write_json
from .ways.panels import Amp

# Two that AMP has for every game, under names of its own.
_OWN_NAMES = {"maxusers": "ServerPlayerMaxNum", "remoteadminpassword": "AdminPassword"}


def _plain(strKey: str, strRaw: str) -> str:
    """A value as AMP keeps it: without the quotation marks, and without the brackets around a list."""
    objSetting = catalog.BY_KEY.get(strKey)
    if objSetting is not None and objSetting.enmType in (catalog.Type.TEXT, catalog.Type.SECRET):
        return ini.unquote(strRaw)
    strRaw = strRaw.strip()
    return strRaw[1:-1] if strRaw.startswith("(") and strRaw.endswith(")") else strRaw


def _nodes(dicAll: Mapping[str, str]) -> dict[str, str]:
    """Where AMP keeps each setting of the game. Its own name for one counts only when the game's is not there."""
    dicKnown = {strKey.casefold(): strKey for strKey in catalog.BY_KEY}
    dicNodes: dict[str, str] = {}
    for strNode in dicAll:
        strLast = strNode.rpartition(".")[2].casefold()
        if strLast in dicKnown:
            dicNodes[dicKnown[strLast]] = strNode
        elif strLast in _OWN_NAMES:
            dicNodes.setdefault(_OWN_NAMES[strLast], strNode)
    return dicNodes


class AmpSettings:
    """What goes to AMP, and what waits for it."""

    def __init__(self, pthFile: Path, objAmp: Amp) -> None:
        """Reads what is still waiting from the last time."""
        self._pthFile, self._objAmp, self._lckGuard = pthFile, objAmp, threading.Lock()
        varNotes = read_json(pthFile)
        blnSame = isinstance(varNotes, dict) and varNotes.get("server") == objAmp.strId
        varWaiting = varNotes.get("changes") if blnSame else None
        self.dicWaiting = (
            {str(strKey): str(varIs) for strKey, varIs in varWaiting.items()} if isinstance(varWaiting, dict) else {}
        )

    def _store(self) -> None:
        """Keeps what waits, for this user only, because there can be a password in it."""
        if self.dicWaiting:
            dicNotes = {"server": self._objAmp.strId, "changes": self.dicWaiting}
            write_json(self._pthFile, dicNotes, blnPrivate=True)
        else:
            self._pthFile.unlink(missing_ok=True)

    def note(self, dicChanges: Mapping[str, str]) -> None:
        """Something was changed here."""
        if dicChanges:
            with self._lckGuard:
                self.dicWaiting |= dicChanges
                self._store()

    def send(self) -> list[str]:
        """Gives AMP what waits. Returns the names of settings that AMP does not have. Raises WayError."""
        with self._lckGuard:
            dicWaiting = dict(self.dicWaiting)
        if not dicWaiting:
            return []
        dicNow = self._objAmp.options()
        dicNodes = _nodes(dicNow)
        dicSend = {
            dicNodes[strKey]: strPlain
            for strKey, strRaw in dicWaiting.items()
            if strKey in dicNodes and (strPlain := _plain(strKey, strRaw)) != dicNow[dicNodes[strKey]]
        }
        if dicSend:
            self._objAmp.set_options(dicSend)
        with self._lckGuard:
            # What was changed meanwhile goes with the next time.
            self.dicWaiting = {
                strKey: strRaw for strKey, strRaw in self.dicWaiting.items() if dicWaiting.get(strKey) != strRaw
            }
            self._store()
        return sorted(strKey for strKey in dicWaiting if strKey not in dicNodes)

    def theirs(self) -> dict[str, str]:
        """The settings as they are in AMP. What it replaces itself at the start is left out."""
        dicNow = self._objAmp.options()
        return {
            strKey: dicNow[strNode]
            for strKey, strNode in _nodes(dicNow).items()
            if dicNow[strNode] and "{{" not in dicNow[strNode]
        }
