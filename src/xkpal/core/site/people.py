"""Who may sign in to the control panel: accounts, invitations and the browsers that are signed in.

Passwords are never kept, only what scrypt makes of them. Of invitations and sign-ins only a mark is kept, so the file
is no use to somebody who reads it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import secrets
import threading
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..files import read_json, write_json
from ..settings import from_dict, to_dict
from . import codes

SHORTEST, LONGEST = 10, 200
NAME_LIMIT = 40
INVITED_FOR = 7 * 86400.0
_ROUNDS = {"n": 2**15, "r": 8, "p": 3}
_MEMORY = 96 * 1024 * 1024
# Two calculations at once are plenty. Without a limit, many wrong tries together could use up the memory.
_sckTurns = threading.BoundedSemaphore(2)
# The passwords that are tried first everywhere. Long ones of the same kind are caught by the check on the letters.
_COMMON = ("password", "palworld", "qwertyuiop", "1234567890", "0123456789", "administrator", "iloveyou", "letmein")


class SiteError(ValueError):
    """Something that cannot be done on the site, in words for the person who asked."""


_MOST_PLACES = 40


def _network(strAddress: str) -> str:
    """The network an address belongs to. Homes and phones get another address in it every few days."""
    try:
        objAddress = ipaddress.ip_address(strAddress)
    except ValueError:
        return strAddress
    return str(ipaddress.ip_network(f"{objAddress}/{24 if objAddress.version == 4 else 48}", strict=False))


@dataclass(slots=True)
class Member:
    """One account."""

    strId: str = ""
    strName: str = ""
    strRole: str = "viewer"
    # What scrypt made of the password, with its salt. Empty until an invitation was answered.
    strProof: str = ""
    # The key for two-step codes, the last stretch of time a code was used in, and the marks of the spare codes.
    strKey: str = ""
    intStep: int = 0
    lstSpares: list[str] = field(default_factory=list)
    # The mark of the invitation and when it ends.
    strInvite: str = ""
    dblInviteEnds: float = 0.0
    dblMade: float = 0.0
    # When it got its last invitation or role. A new account cannot agree to dangerous things at once.
    dblChanged: float = 0.0
    dblSeen: float = 0.0
    blnStopped: bool = False
    # When the access ends by itself. 0 means never.
    dblEnds: float = 0.0
    # Set for a customer and the friends of one, who only see the servers this customer rents.
    strCustomer: str = ""
    # The role on servers other than the main one, by the ID each has on the Servers page.
    dicServers: dict[str, str] = field(default_factory=dict)
    # The browsers and networks this person signed in from before.
    lstPlaces: list[str] = field(default_factory=list)
    # Who this is at the company whose sign-in is used here: the company's address and the number it gave.
    strCompany: str = ""

    @property
    def two_step(self) -> bool:
        """Says if a code is needed after the password."""
        return bool(self.strKey)

    @property
    def out(self) -> bool:
        """Says if this person may not come in now."""
        return self.blnStopped or 0 < self.dblEnds < time.time()


@dataclass(slots=True)
class Visit:
    """One browser that is signed in."""

    strMark: str = ""
    strMember: str = ""
    # The browser in words, such as "Firefox on Windows", and where it signed in from.
    strBrowser: str = ""
    strAddress: str = ""
    dblBegan: float = 0.0
    dblSeen: float = 0.0
    # The password was typed again a moment ago, which some things ask for.
    dblProved: float = 0.0
    # The account of the customer whose view this browser shows, when one of the owner's people wants to help.
    strAs: str = ""
    # The company let this person in, and asked for whatever it wants besides a password.
    blnCompany: bool = False


@dataclass(slots=True)
class Kept:
    """Everything in the file."""

    # Only this site knows it. It signs the note a browser gets that somebody signed in there before.
    strSeal: str = ""
    lstMembers: list[Member] = field(default_factory=list)
    lstVisits: list[Visit] = field(default_factory=list)


def prove(strPassword: str) -> str:
    """Turns a password into something to check it against later."""
    bytSalt = secrets.token_bytes(16)
    return f"{base64.b64encode(bytSalt).decode()}${base64.b64encode(_stretch(strPassword, bytSalt)).decode()}"


def _stretch(strPassword: str, bytSalt: bytes) -> bytes:
    """The slow calculation. It takes the memory and time that make guessing expensive."""
    with _sckTurns:
        return hashlib.scrypt(
            strPassword.encode("utf-8"),
            salt=bytSalt,
            n=_ROUNDS["n"],
            r=_ROUNDS["r"],
            p=_ROUNDS["p"],
            maxmem=_MEMORY,
            dklen=32,
        )


# Checked when there is no such account, so that a wrong name takes as long as a wrong password.
_NOBODY = f"{base64.b64encode(bytes(16)).decode()}${base64.b64encode(bytes(32)).decode()}"


def is_right(strProof: str, strPassword: str) -> bool:
    """Says if a password fits. It always takes the same time."""
    strSalt, _, strWanted = (strProof or _NOBODY).partition("$")
    bytMade = _stretch(strPassword[:LONGEST], base64.b64decode(strSalt))
    return hmac.compare_digest(bytMade, base64.b64decode(strWanted)) and bool(strProof)


def check_password(strPassword: str, strName: str) -> None:
    """Refuses a password that is guessed quickly. Raises SiteError with the reason."""
    if len(strPassword) < SHORTEST:
        raise SiteError(f"Use at least {SHORTEST} characters. A few words in a row work well.")
    if len(strPassword) > LONGEST:
        raise SiteError(f"Use at most {LONGEST} characters.")
    strPlain = strPassword.casefold()
    if len(set(strPlain)) < 5 or any(strPlain.strip("0123456789!. ") == strWord for strWord in ("", *_COMMON)):
        raise SiteError("That password is guessed within seconds. Choose another one.")
    if strPlain in _COMMON or (len(strName) > 3 and strPlain.replace(strName.casefold(), "").strip("0123456789!. ") == ""):
        raise SiteError("That password is guessed within seconds. Choose another one.")


def tidy_name(strName: str) -> str:
    """A name without anything that could pretend to be another one."""
    strPlain = " ".join("".join(strLetter for strLetter in strName if strLetter.isprintable()).split())
    if not 2 <= len(strPlain) <= NAME_LIMIT:
        raise SiteError(f"A name has 2 to {NAME_LIMIT} characters.")
    return strPlain


class People:
    """The accounts of one site and who is signed in now. Every method can be used from any thread."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the accounts. A file that is damaged lets nobody in."""
        self._pthLocation = pthLocation
        self._lckGuard = threading.RLock()
        self._objKept: Kept = from_dict(Kept, read_json(pthLocation))
        self._objKept.strSeal = self._objKept.strSeal or secrets.token_hex(32)
        self._dblWritten = 0.0
        # Two-step keys that were shown but not confirmed yet.
        self._dicTrying: dict[str, str] = {}

    def _save(self) -> None:
        """Writes the file, for this user only."""
        write_json(self._pthLocation, to_dict(self._objKept), blnPrivate=True)
        self._dblWritten = time.time()

    # Accounts

    def everyone(self) -> list[Member]:
        """Every account, by name."""
        with self._lckGuard:
            return sorted(self._objKept.lstMembers, key=lambda objItem: objItem.strName.casefold())

    def find(self, strId: str) -> Member:
        """One account by its ID."""
        with self._lckGuard:
            for objMember in self._objKept.lstMembers:
                if hmac.compare_digest(objMember.strId, strId):
                    return objMember
        raise SiteError("There is no such account any more.")

    def _named(self, strName: str) -> Member | None:
        """One account by its name. Capital letters make no difference."""
        strWanted = strName.strip().casefold()
        return next((objItem for objItem in self._objKept.lstMembers if objItem.strName.casefold() == strWanted), None)

    def add(self, strName: str, strRole: str, strPassword: str = "", *, strCustomer: str = "") -> tuple[Member, str]:
        """Adds an account. Without a password it comes with an invitation, which is given back once."""
        strName = tidy_name(strName)
        if strPassword:
            check_password(strPassword, strName)
        strProof = prove(strPassword) if strPassword else ""
        with self._lckGuard:
            if self._named(strName):
                raise SiteError(f"{strName} already has an account.")
            objMember = Member(
                secrets.token_hex(8), strName, strRole, strProof, dblMade=time.time(), strCustomer=strCustomer
            )
            objMember.dblChanged = objMember.dblMade
            self._objKept.lstMembers.append(objMember)
            strInvite = "" if strPassword else self._invite(objMember)
            self._save()
        return objMember, strInvite

    @staticmethod
    def _invite(objMember: Member) -> str:
        """Makes a new invitation. An earlier one stops working."""
        strInvite = secrets.token_urlsafe(24)
        objMember.strInvite, objMember.dblInviteEnds = codes.mark(strInvite), time.time() + INVITED_FOR
        objMember.dblChanged = time.time()
        return strInvite

    def invite_again(self, strId: str) -> str:
        """A new link for somebody who lost the first one, the password or the phone. The old password still works."""
        with self._lckGuard:
            strInvite = self._invite(self.find(strId))
            self._save()
        return strInvite

    def invited(self, strInvite: str) -> Member:
        """Whose invitation this is."""
        strMark = codes.mark(strInvite)
        with self._lckGuard:
            for objMember in self._objKept.lstMembers:
                if (
                    objMember.strInvite
                    and hmac.compare_digest(objMember.strInvite, strMark)
                    and objMember.dblInviteEnds > time.time()
                    and not objMember.out
                ):
                    return objMember
        raise SiteError("This invitation was used or is too old. Ask for a new one.")

    def accept(self, strInvite: str, strPassword: str) -> Member:
        """Answers an invitation with a password. Everything else that was signed in is signed out."""
        objMember = self.invited(strInvite)
        check_password(strPassword, objMember.strName)
        strProof = prove(strPassword)
        with self._lckGuard:
            self.invited(strInvite)
            objMember.strProof, objMember.strInvite, objMember.dblInviteEnds = strProof, "", 0.0
            objMember.strKey, objMember.intStep, objMember.lstSpares = "", 0, []
            self._end(objMember.strId)
            self._save()
        return objMember

    def change_password(self, strId: str, strOld: str, strNew: str, strKeep: str) -> None:
        """Changes a password. Every other browser is signed out."""
        objMember = self.find(strId)
        if not is_right(objMember.strProof, strOld):
            raise SiteError("The current password is not right.")
        check_password(strNew, objMember.strName)
        strProof = prove(strNew)
        with self._lckGuard:
            objMember.strProof = strProof
            self._end(strId, strKeep)
            self._save()

    def set_role(self, strId: str, strRole: str) -> None:
        """Gives an account another role."""
        with self._lckGuard:
            objMember = self.find(strId)
            objMember.strRole, objMember.dblChanged = strRole, time.time()
            self._save()

    def set_servers(self, strId: str, dicServers: dict[str, str]) -> None:
        """Says which role somebody has on each of the other servers."""
        with self._lckGuard:
            objMember = self.find(strId)
            objMember.dicServers, objMember.dblChanged = dict(dicServers), time.time()
            self._save()

    def of_customer(self, strCustomer: str) -> list[Member]:
        """The accounts of one customer and of their friends."""
        return [objOne for objOne in self.everyone() if strCustomer and objOne.strCustomer == strCustomer]

    def stop(self, strId: str, blnStopped: bool) -> None:
        """Keeps somebody out without losing the account, or lets them in again."""
        with self._lckGuard:
            self.find(strId).blnStopped = blnStopped
            if blnStopped:
                self._end(strId)
            self._save()

    def ends(self, strId: str, dblEnds: float) -> None:
        """Lets the access of somebody end at a time, or never with 0."""
        with self._lckGuard:
            self.find(strId).dblEnds = dblEnds
            self._save()

    def remove(self, strId: str) -> None:
        """Removes an account and signs it out everywhere."""
        with self._lckGuard:
            objMember = self.find(strId)
            self._objKept.lstMembers.remove(objMember)
            objMember.strRole = ""  # A page that is still open loses every right at once.
            self._end(strId)
            self._save()

    # Two steps

    def begin_two_step(self, strId: str) -> str:
        """A key to put in an authenticator app. It only counts once a code from it was typed."""
        with self._lckGuard:
            self.find(strId)
            self._dicTrying[strId] = codes.new_key()
            return self._dicTrying[strId]

    def confirm_two_step(self, strId: str, strCode: str) -> list[str]:
        """Turns two-step sign-in on, and gives the spare codes. They are shown this once."""
        with self._lckGuard:
            objMember, strKey = self.find(strId), self._dicTrying.get(strId, "")
            if not strKey or not (intStep := codes.fits(strKey, strCode)):
                raise SiteError("That code is not right. Check that the phone shows the right time.")
            lstSpares = codes.new_spares()
            objMember.strKey, objMember.intStep = strKey, intStep
            objMember.lstSpares = [codes.mark(strSpare) for strSpare in lstSpares]
            self._dicTrying.pop(strId, None)
            self._save()
        return lstSpares

    def end_two_step(self, strId: str) -> None:
        """Turns two-step sign-in off."""
        with self._lckGuard:
            objMember = self.find(strId)
            objMember.strKey, objMember.intStep, objMember.lstSpares = "", 0, []
            self._save()

    def _code_fits(self, objMember: Member, strCode: str) -> bool:
        """Checks a two-step code or a spare one, and uses it up."""
        if intStep := codes.fits(objMember.strKey, strCode, objMember.intStep):
            objMember.intStep = intStep
            return True
        if strSpare := codes.used_spare(objMember.lstSpares, strCode):
            objMember.lstSpares.remove(strSpare)
            return True
        return False

    # Signing in

    def check(self, strName: str, strPassword: str, strCode: str) -> tuple[Member | None, bool]:
        """Checks a name, a password and a code. Gives the account, and whether only the code was missing.

        A wrong name and a wrong password look the same from outside.
        """
        with self._lckGuard:
            objMember = self._named(strName)
        blnRight = is_right(objMember.strProof if objMember else "", strPassword)
        if objMember is None or not blnRight or objMember.out:
            return None, False
        if not objMember.two_step:
            return objMember, False
        if not strCode.strip():
            return None, True
        with self._lckGuard:
            if not self._code_fits(objMember, strCode):
                return None, False
            self._save()
        return objMember, False

    def from_company(self, strWho: str) -> Member | None:
        """The account that is connected with somebody at the company."""
        return next((objOne for objOne in self.everyone() if strWho and objOne.strCompany == strWho), None)

    def connect(self, strId: str, strWho: str) -> Member:
        """Connects an account with somebody at the company, or ends that without a name. One of them has one account."""
        with self._lckGuard:
            objMember, objOther = self.find(strId), self.from_company(strWho)
            if objOther is not None and objOther is not objMember:
                raise SiteError(f"{objOther.strName} is already connected with this account.")
            if not strWho and not objMember.strProof:
                raise SiteError("This account has no password, so it needs the company sign-in.")
            objMember.strCompany = strWho
            if strWho:
                objMember.strInvite, objMember.dblInviteEnds = "", 0.0
            self._save()
        return objMember

    def sign_in(self, objMember: Member, strBrowser: str, strAddress: str, *, blnCompany: bool = False) -> str:
        """Remembers a browser. Gives the secret for its cookie, which is not kept here."""
        strSecret, dblNow = secrets.token_urlsafe(32), time.time()
        with self._lckGuard:
            objMember.dblSeen = dblNow
            objVisit = Visit(codes.mark(strSecret), objMember.strId, strBrowser, strAddress, dblNow, dblNow, dblNow)
            objVisit.blnCompany = blnCompany
            self._objKept.lstVisits.append(objVisit)
            lstMine = [objItem for objItem in self._objKept.lstVisits if objItem.strMember == objMember.strId]
            for objOld in lstMine[:-20]:
                self._objKept.lstVisits.remove(objOld)
            self._save()
        return strSecret

    def from_new_place(self, objMember: Member, strBrowser: str, strAddress: str) -> bool:
        """Says if somebody signs in with a browser and from a network that are both new, and remembers them.

        A new telephone at home and the usual one on a journey are no news. The very first time is none either.
        """
        lstPlaces = [f"browser {strBrowser}", f"network {_network(strAddress)}"]
        with self._lckGuard:
            blnNew = bool(objMember.lstPlaces) and not any(strPlace in objMember.lstPlaces for strPlace in lstPlaces)
            objMember.lstPlaces = [
                *(strPlace for strPlace in objMember.lstPlaces if strPlace not in lstPlaces),
                *lstPlaces,
            ][-_MOST_PLACES:]
        return blnNew

    def known_mark(self, objMember: Member) -> str:
        """A note for a browser that somebody signed in there before. It opens nothing."""
        return hmac.new(self._objKept.strSeal.encode(), objMember.strId.encode(), hashlib.sha256).hexdigest()

    def knows(self, strName: str, strMark: str) -> bool:
        """Says if a browser has the note for this name."""
        with self._lckGuard:
            objMember = self._named(strName)
        return objMember is not None and hmac.compare_digest(self.known_mark(objMember), strMark)

    def visit(self, strSecret: str, dblLongest: float, dblIdle: float) -> tuple[Member, Visit] | None:
        """Who a browser is signed in as, as long as that has not ended."""
        if not strSecret:
            return None
        strMark, dblNow = codes.mark(strSecret), time.time()
        with self._lckGuard:
            for objVisit in self._objKept.lstVisits:
                if not hmac.compare_digest(objVisit.strMark, strMark):
                    continue
                if dblNow - objVisit.dblBegan > dblLongest or dblNow - objVisit.dblSeen > dblIdle:
                    self._objKept.lstVisits.remove(objVisit)
                    self._save()
                    return None
                objMember = next(
                    (objItem for objItem in self._objKept.lstMembers if objItem.strId == objVisit.strMember), None
                )
                if objMember is None or objMember.out:
                    return None
                objVisit.dblSeen = objMember.dblSeen = dblNow
                if dblNow - self._dblWritten > 300:
                    self._save()
                return objMember, objVisit
        return None

    def prove_again(self, objVisit: Visit, strPassword: str) -> bool:
        """The password once more, before something that cannot be taken back."""
        if not is_right(self.find(objVisit.strMember).strProof, strPassword):
            return False
        objVisit.dblProved = time.time()
        return True

    def visits(self, strId: str) -> list[Visit]:
        """Where somebody is signed in, the newest first."""
        with self._lckGuard:
            lstMine = [objVisit for objVisit in self._objKept.lstVisits if objVisit.strMember == strId]
        return sorted(lstMine, key=lambda objVisit: objVisit.dblSeen, reverse=True)

    def sign_out(self, strMark: str) -> None:
        """Ends one sign-in."""
        with self._lckGuard:
            self._objKept.lstVisits = [objVisit for objVisit in self._objKept.lstVisits if objVisit.strMark != strMark]
            self._save()

    def end_others(self, strId: str, strKeep: str) -> None:
        """Signs somebody out everywhere except in one browser."""
        with self._lckGuard:
            self._end(strId, strKeep)
            self._save()

    def _end(self, strId: str, strKeep: str = "") -> None:
        """Forgets the sign-ins of one account."""
        self._objKept.lstVisits = [
            objVisit for objVisit in self._objKept.lstVisits if objVisit.strMember != strId or objVisit.strMark == strKeep
        ]


def in_words(objVisits: Iterable[Visit]) -> list[dict[str, Any]]:
    """Sign-ins for a list on a page, with the first letters of their mark to point at one."""
    return [{**asdict(objVisit), "strMark": objVisit.strMark[:16]} for objVisit in objVisits]
