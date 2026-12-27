"""Other managers that may use this site: the codes that let them in once, and what each of them may do afterwards.

A manager is an account without a password. It has a key instead, and of that only a mark is kept here.
"""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..files import read_json, write_json
from ..linked.code import mark, proof
from ..settings import from_dict, to_dict
from .people import Member, SiteError, tidy_name

OFFER_FOR = 600.0  # A code that nobody uses within ten minutes is worth nothing.
MOST = 200


@dataclass(slots=True)
class Manager(Member):
    """One manager that is linked. Everything that is asked of an account can be asked of it."""

    strMark: str = ""
    strAddress: str = ""
    strVersion: str = ""


@dataclass(slots=True)
class Kept:
    """Everything in the file."""

    lstManagers: list[Manager] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Offer:
    """A code that was made and not used yet. It is only in memory, so closing the app ends it."""

    strId: str
    strMark: str
    strRole: str
    dblEnds: float


class Managers:
    """The linked managers of one site. Every method can be used from any thread."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads who is linked. A damaged file lets nobody in."""
        self._pthLocation = pthLocation
        self._lckGuard = threading.RLock()
        self._objKept: Kept = from_dict(Kept, read_json(pthLocation))
        self._objOffer: Offer | None = None
        self._dblWritten = 0.0

    def _save(self) -> None:
        """Writes the file, for this user only."""
        write_json(self._pthLocation, to_dict(self._objKept), blnPrivate=True)
        self._dblWritten = time.time()

    # Letting one in

    @property
    def offer(self) -> Offer | None:
        """The code that waits to be used, as long as it still counts."""
        objOffer = self._objOffer
        return objOffer if objOffer is not None and objOffer.dblEnds > time.time() else None

    def make_offer(self, strRole: str) -> tuple[str, str]:
        """A new code. An earlier one stops working. Gives its ID and its secret, which is not kept."""
        strId, strSecret = secrets.token_hex(8), secrets.token_urlsafe(32)
        self._objOffer = Offer(strId, mark(strSecret), strRole, time.time() + OFFER_FOR)
        return strId, strSecret

    def withdraw(self) -> None:
        """Ends the code that waits."""
        self._objOffer = None

    def proof(self, strId: str, strNonce: str, strSeal: str) -> str:
        """Shows the other side that this is the right computer. An unknown ID gets an answer that fits nothing."""
        objOffer = self.offer
        with self._lckGuard:
            strMark = next((objOne.strMark for objOne in self._objKept.lstManagers if objOne.strId == strId), "")
        if objOffer is not None and objOffer.strId == strId:
            strMark = objOffer.strMark
        return proof(strMark or secrets.token_hex(32), strNonce, strSeal)

    def accept(self, strId: str, strSecret: str, strName: str, strAddress: str, strVersion: str) -> tuple[Manager, str]:
        """Links a manager that has the right code. Gives the key it uses from now on."""
        with self._lckGuard:
            objOffer = self.offer
            if objOffer is None or objOffer.strId != strId or not hmac.compare_digest(objOffer.strMark, mark(strSecret)):
                raise SiteError("This code was used or is too old. Make a new one on the other computer.")
            if len(self._objKept.lstManagers) >= MOST:
                raise SiteError("There are too many linked managers. Remove one first.")
            self._objOffer = None
            strKey, dblNow = secrets.token_urlsafe(32), time.time()
            objManager = Manager(
                strId=secrets.token_hex(8),
                strName=self._free_name(tidy_name(strName[:40] or "Another manager")),
                strRole=objOffer.strRole,
                dblMade=dblNow,
                dblSeen=dblNow,
                strMark=mark(strKey),
                strAddress=strAddress,
                strVersion=strVersion[:20],
            )
            self._objKept.lstManagers.append(objManager)
            self._save()
        return objManager, strKey

    def _free_name(self, strName: str) -> str:
        """A name that no other manager has."""
        setTaken = {objOne.strName.casefold() for objOne in self._objKept.lstManagers}
        strFree, intNumber = strName, 1
        while strFree.casefold() in setTaken:
            intNumber += 1
            strFree = f"{strName} {intNumber}"
        return strFree

    def recognize(self, strId: str, strSecret: str, strAddress: str) -> Manager | None:
        """The manager behind a key, or nobody."""
        strMark, dblNow = mark(strSecret), time.time()
        with self._lckGuard:
            for objOne in self._objKept.lstManagers:
                if objOne.strId == strId and hmac.compare_digest(objOne.strMark, strMark):
                    if objOne.blnStopped:
                        return None
                    objOne.dblSeen, objOne.strAddress = dblNow, strAddress
                    if dblNow - self._dblWritten > 300:
                        self._save()
                    return objOne
        return None

    # The list

    def everyone(self) -> list[Manager]:
        """Every linked manager, by name."""
        with self._lckGuard:
            return sorted(self._objKept.lstManagers, key=lambda objOne: objOne.strName.casefold())

    def find(self, strId: str) -> Manager:
        """One of them."""
        for objOne in self.everyone():
            if objOne.strId == strId:
                return objOne
        raise SiteError("That manager is not linked any more.")

    def set_role(self, strId: str, strRole: str) -> None:
        """Gives one of them another permission list."""
        with self._lckGuard:
            self.find(strId).strRole = strRole
            self._save()

    def stop(self, strId: str, blnStopped: bool) -> None:
        """Keeps one out for a while, or lets it in again."""
        with self._lckGuard:
            self.find(strId).blnStopped = blnStopped
            self._save()

    def remove(self, strId: str) -> None:
        """Ends a link. A connection that is open loses every right at once."""
        with self._lckGuard:
            objManager = self.find(strId)
            self._objKept.lstManagers.remove(objManager)
            objManager.strRole = ""
            self._save()


class OneKey(Managers):
    """A single manager with every right, for another window of this app on the same computer. Nothing is written down."""

    def __init__(self) -> None:
        """Makes the key at once."""
        super().__init__(Path())
        self.strKey = secrets.token_urlsafe(32)
        self.objOwner = Manager(
            strId=secrets.token_hex(8), strName="The Servers page", strRole="owner", strMark=mark(self.strKey)
        )
        self._objKept.lstManagers.append(self.objOwner)

    def _save(self) -> None:
        """There is nothing to keep."""
        self._dblWritten = time.time()
