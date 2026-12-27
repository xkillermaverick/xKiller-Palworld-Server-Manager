"""What belongs to the server and to this app: how it looked last time, and what nobody can explain about it now.

Every part has a look of its own in looks.py. This file keeps what they saw, and takes care of three things for all of
them: the first look only learns, what this app did itself is learned as well, and what the user calls fine is gone.
"""

from __future__ import annotations

import contextlib
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..files import from_row, read_json, to_row, write_json
from ..ownwork import Notes

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator

    from ..engine import Engine

# Until the app has written its note after changing a file. Before that a look could blame somebody else.
_SETTLE = 0.4
# A list that gets longer than this is no longer read by anybody.
_MOST_DOUBTS = 60


@dataclass(slots=True)
class Doubt:
    """One thing that is not what it was, until somebody says that this is fine."""

    strKey: str
    strTitle: str
    strWords: str
    # The page of the app where it can be looked at or put right.
    strPage: str
    dblAt: float = field(default_factory=time.time)


@dataclass(slots=True)
class Seen:
    """How everything looked last time."""

    strServer: str = ""
    # Secret values are only kept as a mark that is made with this.
    strSalt: str = field(default_factory=lambda: secrets.token_hex(16))
    # The parts that were looked at before, and how often this app had changed each of them by then.
    lstLearned: list[str] = field(default_factory=list)
    dicTurns: dict[str, int] = field(default_factory=dict)
    dicSettings: dict[str, str] = field(default_factory=dict)
    lstBanned: list[str] = field(default_factory=list)
    strWorld: str = ""
    intLevel: int = 0
    lstPlayers: list[str] = field(default_factory=list)
    # Size and time of each backup.
    dicBackups: dict[str, list[int]] = field(default_factory=dict)
    dicOwn: dict[str, str] = field(default_factory=dict)
    dicPlugins: dict[str, str] = field(default_factory=dict)
    # What the user called fine, for things that stay as they are.
    lstFine: list[str] = field(default_factory=list)
    lstDoubts: list[Doubt] = field(default_factory=list)


@dataclass(slots=True)
class Glance:
    """What one look has to know."""

    objEngine: Engine
    objSeen: Seen
    objNotes: Notes
    # True when this look only learns: it is the first one, or this app changed the part itself.
    blnLearn: bool = False


class Belongings:
    """The record of one server, in a file beside the settings."""

    def __init__(self, pthRecord: Path) -> None:
        """Keeps the record in pthRecord."""
        self._pthRecord = pthRecord
        self._lckRecord = threading.RLock()
        # What was wrong with the world a moment ago. The game swaps its files while it saves, so one look is not enough.
        self._setMaybe: set[str] = set()

    def known(self) -> Seen:
        """What is remembered. A file that cannot be read counts as nothing."""
        varRaw = read_json(self._pthRecord)
        try:
            objSeen = from_row(Seen, varRaw)
            objSeen.lstDoubts = [from_row(Doubt, varOne) for varOne in varRaw["doubts"]]
        except (TypeError, KeyError, AttributeError):
            return Seen()
        return objSeen

    @staticmethod
    def _as_row(objSeen: Seen) -> dict[str, object]:
        """The record in the form of the file."""
        return to_row(objSeen) | {"doubts": [to_row(objDoubt) for objDoubt in objSeen.lstDoubts]}

    @classmethod
    def _as_text(cls, objSeen: Seen) -> str:
        """The record as one text, to see if anything in it changed."""
        return repr(cls._as_row(objSeen))

    def _save(self, objSeen: Seen) -> None:
        """Writes the record."""
        write_json(self._pthRecord, self._as_row(objSeen), blnPrivate=True)

    def forget(self) -> None:
        """Forgets everything, because the watch was turned off and will not know what happens until it is on again."""
        with self._lckRecord, contextlib.suppress(OSError):
            self._pthRecord.unlink(missing_ok=True)

    def look(self, objEngine: Engine, setParts: Collection[str], *, blnRunning: bool) -> list[Doubt]:
        """Looks at these parts, and returns what nobody can explain and nobody was told yet."""
        from .looks import LOOKS, WORLD

        with self._lckRecord:
            objSeen = self.known()
            strBefore = self._as_text(objSeen)
            strServer = str(objEngine.objLayout.pthRoot) if objEngine.objLayout is not None else ""
            if objSeen.strServer != strServer:
                objSeen = Seen(strServer)
            # A part that is turned off is learned again when it comes back.
            objSeen.lstLearned = [strPart for strPart in objSeen.lstLearned if strPart in setParts]
            lstNew: list[Doubt] = []
            for strPart in LOOKS:
                if strPart in setParts:
                    lstFound = self._part(objEngine, objSeen, strPart)
                    if strPart == WORLD and blnRunning:
                        setNow = {objDoubt.strKey for objDoubt in lstFound}
                        lstFound = [objDoubt for objDoubt in lstFound if objDoubt.strKey in self._setMaybe]
                        self._setMaybe = setNow
                    lstNew += self._keep(objSeen, lstFound)
            # Nearly always nothing changed, and then nothing is written.
            if self._as_text(objSeen) != strBefore:
                self._save(objSeen)
            return lstNew

    @staticmethod
    def _part(objEngine: Engine, objSeen: Seen, strPart: str) -> list[Doubt]:
        """One look at one part. When the app itself changes something meanwhile, the next look learns it."""
        from .looks import LOOKS

        pthRoot = objEngine.objPaths.pthRoot
        objNotes = Notes(pthRoot)
        intTurn = objNotes.turn(strPart)
        blnLearn = strPart not in objSeen.lstLearned or objSeen.dicTurns.get(strPart, 0) != intTurn
        try:
            lstFound = list(LOOKS[strPart](Glance(objEngine, objSeen, objNotes, blnLearn)))
        except OSError:
            # Somebody holds a file open, or a drive is away. It is looked at next time.
            return []
        if lstFound:
            time.sleep(_SETTLE)
            if Notes(pthRoot).turn(strPart) != intTurn:
                return []
        objSeen.dicTurns[strPart] = intTurn
        if strPart not in objSeen.lstLearned:
            objSeen.lstLearned.append(strPart)
        return lstFound

    @staticmethod
    def _keep(objSeen: Seen, lstFound: list[Doubt]) -> Iterator[Doubt]:
        """Puts doubts on the list. One that is there already, in the same words, is not told again."""
        for objDoubt in lstFound:
            objSame = next((objOld for objOld in objSeen.lstDoubts if objOld.strKey == objDoubt.strKey), None)
            if objSame is not None and (objSame.strTitle, objSame.strWords) == (
                objDoubt.strTitle,
                objDoubt.strWords,
            ):
                continue
            if objSame is not None:
                objSeen.lstDoubts.remove(objSame)
            objSeen.lstDoubts = [*objSeen.lstDoubts, objDoubt][-_MOST_DOUBTS:]
            yield objDoubt

    def settle(self, *strKeys: str) -> None:
        """The user says that these are fine. Without names, all of them are. What they are about is learned again."""
        with self._lckRecord:
            objSeen = self.known()
            lstFine = [objDoubt for objDoubt in objSeen.lstDoubts if not strKeys or objDoubt.strKey in strKeys]
            setParts = {objDoubt.strKey.partition(":")[0] for objDoubt in lstFine}
            objSeen.lstDoubts = [objDoubt for objDoubt in objSeen.lstDoubts if objDoubt not in lstFine]
            objSeen.lstLearned = [strPart for strPart in objSeen.lstLearned if strPart not in setParts]
            objSeen.lstFine = list(dict.fromkeys([*objSeen.lstFine, *(objDoubt.strKey for objDoubt in lstFine)]))[-200:]
            self._save(objSeen)
