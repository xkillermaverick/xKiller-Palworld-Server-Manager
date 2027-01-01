"""What this app remembers about other servers: how to reach them, how they are sorted, and what they share."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

from ..files import read_json, write_json
from ..secrets import SecretStore
from ..settings import from_dict, to_dict
from .costs import Costs
from .spare import Spare


@dataclass(slots=True)
class Known:
    """One manager on another computer that this one is linked to. The key is in the password store."""

    strId: str = ""
    strName: str = ""
    strAddress: str = ""
    # Other addresses that came with the code. They are tried when the first one does not answer.
    lstOthers: list[str] = field(default_factory=list)
    # What this side is called over there.
    strManager: str = ""
    dblMade: float = 0.0


@dataclass(slots=True)
class Kept:
    """Everything in the file."""

    lstLinked: list[Known] = field(default_factory=list)
    # By the ID of a server: its own name here, its group, and if it shares its bans.
    dicNames: dict[str, str] = field(default_factory=dict)
    dicGroups: dict[str, str] = field(default_factory=dict)
    lstSharing: list[str] = field(default_factory=list)
    # Those with the same invited players.
    lstInviting: list[str] = field(default_factory=list)
    lstSpares: list[Spare] = field(default_factory=list)
    # The alerts of the others are sent from here too.
    blnAlerts: bool = False
    objCosts: Costs = field(default_factory=Costs)


class Book:
    """Keeps the list. Every method can be used from any thread."""

    def __init__(self, pthLocation: Path, objSecrets: SecretStore) -> None:
        """Reads the list."""
        self._pthLocation, self._objSecrets = pthLocation, objSecrets
        self._lckGuard = threading.RLock()
        self._objKept: Kept = from_dict(Kept, read_json(pthLocation))

    def _save(self) -> None:
        """Writes the list, for this user only."""
        write_json(self._pthLocation, to_dict(self._objKept), blnPrivate=True)

    # Links

    def linked(self) -> list[Known]:
        """Every manager on another computer."""
        with self._lckGuard:
            return list(self._objKept.lstLinked)

    def key(self, strId: str) -> str:
        """The key for one of them, or nothing when it got lost."""
        return self._objSecrets.get(f"link.{strId}") or ""

    def add(self, objKnown: Known, strKey: str) -> None:
        """Remembers a new one. A second link to the same place takes over from the first."""
        with self._lckGuard:
            for objOld in self.linked():
                if objOld.strAddress == objKnown.strAddress:
                    self.remove(objOld.strId)
            self._objSecrets.set(f"link.{objKnown.strId}", strKey)
            self._objKept.lstLinked.append(objKnown)
            self._save()

    def move(self, strId: str, strAddress: str) -> None:
        """Another of the addresses answered, so it comes first from now on."""
        with self._lckGuard:
            for objOne in self._objKept.lstLinked:
                if objOne.strId == strId and objOne.strAddress != strAddress:
                    lstAll = [objOne.strAddress, *objOne.lstOthers]
                    objOne.lstOthers = [strOne for strOne in lstAll if strOne != strAddress][:6]
                    objOne.strAddress = strAddress
                    self._save()

    def remove(self, strId: str) -> None:
        """Forgets a server and its key."""
        with self._lckGuard:
            objKept = self._objKept
            objKept.lstLinked = [objOne for objOne in objKept.lstLinked if objOne.strId != strId]
            objKept.dicNames.pop(strId, None)
            objKept.dicGroups.pop(strId, None)
            objKept.lstSharing = [strOne for strOne in objKept.lstSharing if strOne != strId]
            objKept.lstInviting = [strOne for strOne in objKept.lstInviting if strOne != strId]
            objKept.lstSpares = [objOne for objOne in objKept.lstSpares if strId not in (objOne.strFrom, objOne.strTo)]
            self._objSecrets.set(f"link.{strId}", "")
            self._save()

    # What the user calls them, and how they are sorted

    def name(self, strId: str) -> str:
        """The name the user gave a server, or nothing."""
        return self._objKept.dicNames.get(strId, "")

    def group(self, strId: str) -> str:
        """The group of a server, or nothing."""
        return self._objKept.dicGroups.get(strId, "")

    def groups(self) -> list[str]:
        """Every group that has a server in it."""
        with self._lckGuard:
            return sorted(set(self._objKept.dicGroups.values()), key=str.casefold)

    def rename(self, strId: str, strName: str) -> None:
        """Gives a server a name here. Nothing brings its own name back."""
        self._set(self._objKept.dicNames, strId, strName)

    def put(self, strId: str, strGroup: str) -> None:
        """Puts a server in a group, or takes it out."""
        self._set(self._objKept.dicGroups, strId, strGroup)

    def _set(self, dicWhere: dict[str, str], strId: str, strWords: str) -> None:
        """Keeps a word about a server."""
        with self._lckGuard:
            strPlain = " ".join(strWords.split())[:40]
            if strPlain:
                dicWhere[strId] = strPlain
            else:
                dicWhere.pop(strId, None)
            self._save()

    # Spare servers

    def spares(self) -> list[Spare]:
        """Which servers keep a copy of others."""
        with self._lckGuard:
            return list(self._objKept.lstSpares)

    def spare_of(self, strId: str) -> Spare | None:
        """The one that keeps a copy of this server."""
        return next((objOne for objOne in self.spares() if objOne.strFrom == strId), None)

    def set_spare(self, strId: str, objSpare: Spare | None) -> None:
        """Keeps what was chosen or found out. Nothing ends it."""
        with self._lckGuard:
            lstRest = [objOne for objOne in self._objKept.lstSpares if objOne.strFrom != strId]
            self._objKept.lstSpares = [*lstRest, objSpare] if objSpare is not None else lstRest
            self._save()

    # Sharing

    @property
    def costs(self) -> Costs:
        """What the computers cost and the customers pay. ``keep_costs`` saves a change."""
        return self._objKept.objCosts

    def keep_costs(self) -> None:
        """Saves what was typed."""
        with self._lckGuard:
            self._save()

    def alerts(self) -> bool:
        """Says if the alerts of the other servers are sent from here too."""
        return self._objKept.blnAlerts

    def set_alerts(self, blnOn: bool) -> None:
        """Turns that on or off."""
        with self._lckGuard:
            self._objKept.blnAlerts = blnOn
            self._save()

    def shares(self, strId: str) -> bool:
        """Says if a server has the same bans as the others that share."""
        return strId in self._objKept.lstSharing

    def share(self, strId: str, blnOn: bool) -> None:
        """Lets a server share its bans, or stops that."""
        with self._lckGuard:
            lstRest = [strOne for strOne in self._objKept.lstSharing if strOne != strId]
            self._objKept.lstSharing = [*lstRest, strId] if blnOn else lstRest
            self._save()

    def invites(self, strId: str) -> bool:
        """Says if a server has the same invited players as the others that share them."""
        return strId in self._objKept.lstInviting

    def share_guests(self, strId: str, blnOn: bool) -> None:
        """Lets a server share its invited players, or stops that."""
        with self._lckGuard:
            lstRest = [strOne for strOne in self._objKept.lstInviting if strOne != strId]
            self._objKept.lstInviting = [*lstRest, strId] if blnOn else lstRest
            self._save()
