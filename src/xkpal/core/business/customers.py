"""The book of customers: which servers each one rents, what the plan allows, and until when it is paid."""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..access import Role
from ..files import read_json, write_json
from ..settings import PLAN_NAMES, PlanLimits, from_dict, to_dict
from ..settings.limits import LIMITS

SWITCH = "customers"  # What this part is called in the features and in the switches of the website.
ROLE = "customer"
# What a new customer may do on their own servers. The owner can change it like every other role.
FIRST_ROLE = Role(ROLE, "Member", ["view", "power", "save", "talk", "kick", "ban", "settings", "world", "events"])
# These are about the owner's website and computer, so no customer ever gets them, whatever the role says.
NEVER = frozenset({"people", "design", "sites", "files", "files_add", "files_remove"})
NOT_PAID = "The paid time is over."
MOST_PLAYERS = 1000
NAME_LIMIT = 40
ENDED_KEPT = 2000


def is_email(strText: str) -> bool:
    """Says if this can be the address of one person. Whether it exists, only an email can tell."""
    return (
        len(strText) <= 254
        and re.fullmatch(r"[^@\s,;:<>()\[\]\"\\]+@[^@\s,;:<>()\[\]\"\\]+\.[^@\s,;:<>()\[\]\"\\]+", strText) is not None
    )


class CustomerError(ValueError):
    """Something about a customer that cannot be done, in words for the owner."""


@dataclass(slots=True)
class Customer:
    """Somebody who rents servers."""

    strId: str = ""
    strName: str = ""
    # The servers, by the ID they have on the Servers page. A server belongs to one customer at most.
    lstServers: list[str] = field(default_factory=list)
    # How many players each server may have, and how many people the customer may invite. 0 players means no limit.
    intPlayers: int = 0
    intPeople: int = 5
    # What each server may use: memory and disk space in GB, cores, and how many backups are kept. 0 means no limit.
    intMemory: int = 0
    intCores: int = 0
    intDisk: int = 0
    intBackups: int = 0
    # Where emails go, and what was said already: why it is paused, and the end somebody was told about.
    strEmail: str = ""
    strPauseTold: str = ""
    dblEndTold: float = 0.0
    # Until when it is paid. 0 means there is no end.
    dblUntil: float = 0.0
    blnPaused: bool = False
    strWhy: str = ""
    # The order in the owner's shop, so that the same order is never carried out twice.
    strOrder: str = ""
    # Why the shop wants the servers off, apart from what the owner decided. A payment never ends the owner's pause.
    strOwed: str = ""
    # How many servers are paid but not handed out yet, because none was free.
    intWaiting: int = 0
    # What somebody who just paid shows to get in, as a hash. It works until they chose a password.
    strClaim: str = ""
    # When the shop said the last thing about this order. Messages can overtake each other.
    dblHeard: float = 0.0
    dblMade: float = 0.0

    @property
    def over(self) -> bool:
        """Says if the paid time has ended."""
        return bool(self.dblUntil) and self.dblUntil < time.time()

    @property
    def pause(self) -> str:
        """Why the servers are paused, or nothing when they are not."""
        if self.blnPaused:
            return self.strWhy or "Paused by the owner."
        if self.strOwed:
            return self.strOwed
        return NOT_PAID if self.over else ""

    @property
    def limits(self) -> dict[str, int]:
        """What each server may use."""
        return {strName: getattr(self, strField) for strName, strField in PLAN_NAMES.items()}

    def may_fetch(self, intDays: int) -> bool:
        """Says if somebody who did not go on paying can still download the world. Who was paused by hand cannot."""
        dblEnded = self.dblUntil if self.over else self.dblHeard if self.strOwed else 0.0
        return not self.blnPaused and time.time() < dblEnded + intDays * 86400


@dataclass(slots=True)
class ShopRules:
    """What the owner allows the shop."""

    # The kinds of shop that may send orders. None may until the owner turns one on.
    lstShops: list[str] = field(default_factory=list)
    # Servers nobody used yet. The shop hands out each one once, so nobody ever gets the world of somebody else.
    lstReady: list[str] = field(default_factory=list)
    # How many days after the end a customer can still download the world.
    intFetchDays: int = 14


@dataclass(slots=True)
class MailRules:
    """The emails to customers: if there are any, and the owner's own words for each kind, as a subject and a text."""

    blnOn: bool = False
    dicTexts: dict[str, list[str]] = field(default_factory=dict)


@dataclass(slots=True)
class Kept:
    """Everything in the file."""

    lstCustomers: list[Customer] = field(default_factory=list)
    # The servers this manager paused, and why. Only these are started again when the reason is gone.
    dicHeld: dict[str, str] = field(default_factory=dict)
    # The servers this manager gave limits. They lose them when nobody rents them any more.
    lstLimited: list[str] = field(default_factory=list)
    objShop: ShopRules = field(default_factory=ShopRules)
    objMail: MailRules = field(default_factory=MailRules)
    # Orders that ended. A late copy of an old message must not bring one back.
    lstEnded: list[str] = field(default_factory=list)


class Customers:
    """The customers of one website. Every method can be used from any thread."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the book. A damaged file means nobody rents anything, so nobody gets in by mistake."""
        self._pthLocation = pthLocation
        self._lckGuard = threading.RLock()
        self._objKept: Kept = from_dict(Kept, read_json(pthLocation))

    def _save(self) -> None:
        """Writes the file, for this user only."""
        write_json(self._pthLocation, to_dict(self._objKept), blnPrivate=True)

    def everyone(self) -> list[Customer]:
        """Every customer, by name."""
        with self._lckGuard:
            return sorted(self._objKept.lstCustomers, key=lambda objOne: objOne.strName.casefold())

    def find(self, strId: str) -> Customer:
        """One customer."""
        for objOne in self.everyone():
            if objOne.strId == strId:
                return objOne
        raise CustomerError("This customer is not in the list any more.")

    def get(self, strId: str) -> Customer | None:
        """One customer, or nobody."""
        return next((objOne for objOne in self.everyone() if objOne.strId == strId), None) if strId else None

    def ordered(self, strOrder: str) -> Customer | None:
        """The customer an order in the shop belongs to."""
        return next((objOne for objOne in self.everyone() if objOne.strOrder == strOrder), None) if strOrder else None

    def owner_of(self, strServer: str) -> Customer | None:
        """Who rents a server."""
        return next((objOne for objOne in self.everyone() if strServer in objOne.lstServers), None)

    def add(self, strName: str, itrServers: Iterable[str] = (), *, strOrder: str = "") -> Customer:
        """Writes down a new customer."""
        with self._lckGuard:
            objCustomer = Customer(
                secrets.token_hex(8), self._free_name(strName), strOrder=strOrder[:80], dblMade=time.time()
            )
            self._take(objCustomer, itrServers)
            self._objKept.lstCustomers.append(objCustomer)
            self._save()
        return objCustomer

    def change(self, strId: str, **dicWith: object) -> Customer:
        """Changes one customer. Everything is checked before the first thing counts."""
        with self._lckGuard:
            objCustomer = self.find(strId)
            objNew = replace(objCustomer, **dicWith)  # type: ignore[arg-type]
            if objNew.strName != objCustomer.strName:
                objNew.strName = self._free_name(objNew.strName, strId)
            objNew.intPlayers = max(0, min(MOST_PLAYERS, int(objNew.intPlayers)))
            objNew.intPeople = max(0, min(100, int(objNew.intPeople)))
            for strField in PLAN_NAMES.values():
                dblMost = LIMITS[PlanLimits, strField][1]
                setattr(objNew, strField, int(max(0, min(dblMost, getattr(objNew, strField)))))
            objNew.strEmail = objNew.strEmail.strip()
            if objNew.strEmail and not is_email(objNew.strEmail):
                raise CustomerError("Type the email address again.")
            objNew.strWhy = " ".join(objNew.strWhy.split())[:200]
            self._take(objNew, objNew.lstServers)
            self._objKept.lstCustomers[self._objKept.lstCustomers.index(objCustomer)] = objNew
            self._save()
        return objNew

    def remove(self, strId: str) -> Customer:
        """Takes a customer out of the book. The servers and their worlds stay as they are."""
        with self._lckGuard:
            objCustomer = self.find(strId)
            self._objKept.lstCustomers.remove(objCustomer)
            if objCustomer.strOrder:
                self._objKept.lstEnded = [*self._objKept.lstEnded[-ENDED_KEPT:], objCustomer.strOrder]
            self._save()
        return objCustomer

    def held(self) -> dict[str, str]:
        """The servers this manager paused, and why."""
        with self._lckGuard:
            return dict(self._objKept.dicHeld)

    def mark(self, strServer: str, strWhy: str) -> None:
        """Remembers that a server is paused now, or with no reason that it is not any more."""
        with self._lckGuard:
            if strWhy:
                self._objKept.dicHeld[strServer] = strWhy
            else:
                self._objKept.dicHeld.pop(strServer, None)
            self._save()

    def limited(self) -> list[str]:
        """The servers this manager gave limits."""
        with self._lckGuard:
            return list(self._objKept.lstLimited)

    def mark_limited(self, strServer: str, blnNow: bool) -> None:
        """Remembers that a server has limits now, or that it has none any more."""
        with self._lckGuard:
            if (strServer in self._objKept.lstLimited) != blnNow:
                (self._objKept.lstLimited.append if blnNow else self._objKept.lstLimited.remove)(strServer)
                self._save()

    def _take(self, objCustomer: Customer, itrServers: Iterable[str]) -> None:
        """Gives servers to a customer. One that another customer rents cannot be given away."""
        lstServers = list(dict.fromkeys(itrServers))
        for strServer in lstServers:
            objOther = self.owner_of(strServer)
            if objOther is not None and objOther.strId != objCustomer.strId:
                raise CustomerError(f"{objOther.strName} already rents one of these servers.")
            if strServer in self._objKept.objShop.lstReady:
                self._objKept.objShop.lstReady.remove(strServer)
        objCustomer.lstServers = lstServers

    # Emails

    def mail(self) -> MailRules:
        """What is sent to customers now."""
        with self._lckGuard:
            return replace(self._objKept.objMail, dicTexts=dict(self._objKept.objMail.dicTexts))

    def set_mail(self, **dicWith: object) -> None:
        """Changes that."""
        with self._lckGuard:
            self._objKept.objMail = replace(self._objKept.objMail, **dicWith)  # type: ignore[arg-type]
            self._save()

    def told(self, strId: str, strPause: str, dblEnd: float) -> None:
        """Remembers what a customer knows now."""
        with self._lckGuard:
            objCustomer = self.find(strId)
            objCustomer.strPauseTold, objCustomer.dblEndTold = strPause, dblEnd
            self._save()

    # The shop

    def rules(self) -> ShopRules:
        """What the shop may do now."""
        with self._lckGuard:
            objRules = self._objKept.objShop
            return replace(objRules, lstShops=list(objRules.lstShops), lstReady=list(objRules.lstReady))

    def set_rules(self, **dicWith: object) -> None:
        """Changes that. A server somebody rents cannot be handed out."""
        with self._lckGuard:
            objNew = replace(self._objKept.objShop, **dicWith)  # type: ignore[arg-type]
            objNew.intFetchDays = max(0, min(365, int(objNew.intFetchDays)))
            objNew.lstReady = [strId for strId in dict.fromkeys(objNew.lstReady) if self.owner_of(strId) is None]
            self._objKept.objShop = objNew
            self._save()

    def end(self, strOrder: str) -> None:
        """Writes down that an order is over, also one that never became a customer."""
        with self._lckGuard:
            if strOrder not in self._objKept.lstEnded:
                self._objKept.lstEnded = [*self._objKept.lstEnded[-ENDED_KEPT:], strOrder]
                self._save()

    def ended(self, strOrder: str) -> bool:
        """Says if an order was there before and is over."""
        with self._lckGuard:
            return strOrder in self._objKept.lstEnded

    def claimed_by(self, strClaim: str) -> Customer | None:
        """The customer who shows this after paying."""
        return next((objOne for objOne in self.everyone() if objOne.strClaim == strClaim), None) if strClaim else None

    def hand_out(self) -> list[Customer]:
        """Gives free servers to whoever paid and waits, the longest first. Gives those who got everything now."""
        lstDone = []
        with self._lckGuard:
            for objOne in sorted(self._objKept.lstCustomers, key=lambda objOne: objOne.dblMade):
                lstReady = self._objKept.objShop.lstReady[: objOne.intWaiting]
                if not lstReady:
                    continue
                objNew = self.change(
                    objOne.strId,
                    lstServers=[*objOne.lstServers, *lstReady],
                    intWaiting=objOne.intWaiting - len(lstReady),
                )
                if not objNew.intWaiting:
                    lstDone.append(objNew)
        return lstDone

    def _free_name(self, strName: str, strId: str = "") -> str:
        """The name in one line, when nobody else has it."""
        strPlain = " ".join("".join(strOne for strOne in strName if strOne.isprintable()).split())[:NAME_LIMIT]
        if len(strPlain) < 2:
            raise CustomerError("Type a name.")
        if any(objOne.strName.casefold() == strPlain.casefold() and objOne.strId != strId for objOne in self.everyone()):
            raise CustomerError(f"There is already a customer called {strPlain}.")
        return strPlain
