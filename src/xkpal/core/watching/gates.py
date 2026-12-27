"""Watches the control ports: who connects from outside, how often, and how many wrong passwords were given."""

from __future__ import annotations

import ipaddress
import re
from collections import deque
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

import psutil

WINDOW = 300.0
# The server writes this line on Linux, without saying where the wrong password came from.
_REFUSED = re.compile(r"REST accessed endpoint .*\bUnauthorized\b(?! \(AdminPassword is empty\))")


@dataclass(frozen=True, slots=True)
class Visit:
    """One connection to a control port."""

    strAddress: str
    intPort: int
    intFrom: int
    blnOpen: bool


@dataclass(slots=True)
class Visitor:
    """What one address did in the last minutes."""

    # When each connection was first seen. The far end of a connection tells them apart.
    dicSeen: dict[tuple[int, int], float] = field(default_factory=dict)
    intOpen: int = 0


def plain_address(strAddress: str) -> str:
    """An address without the wrapping that systems put around older ones."""
    return strAddress.lower().removeprefix("::ffff:").partition("%")[0]


def outside(strAddress: str) -> bool:
    """Says if an address belongs to the internet, not to this computer or this network."""
    try:
        return ipaddress.ip_address(strAddress).is_global
    except ValueError:
        return False


def is_known(strAddress: str, itrKnown: Iterable[str]) -> bool:
    """Says if the user named this address, or a range such as 203.0.113.0/24 that it is in."""
    try:
        objAddress = ipaddress.ip_address(strAddress)
    except ValueError:
        return False
    for strKnown in itrKnown:
        try:
            if objAddress in ipaddress.ip_network(strKnown.strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


def visits(prcServer: psutil.Process | None, setPorts: Collection[int]) -> list[Visit]:
    """The connections to the control ports, now and just before. The server alone is asked when it can be."""
    lstLinks = []
    if prcServer is not None:
        try:
            lstLinks = prcServer.net_connections("tcp")
        except psutil.Error:
            prcServer = None
    if prcServer is None:
        try:
            lstLinks = psutil.net_connections("tcp")
        except (psutil.Error, OSError):
            # On a Mac only an administrator may ask.
            return []
    return [
        Visit(
            plain_address(objLink.raddr.ip),
            objLink.laddr.port,
            objLink.raddr.port,
            objLink.status == psutil.CONN_ESTABLISHED,
        )
        for objLink in lstLinks
        if objLink.laddr and objLink.raddr and objLink.laddr.port in setPorts
    ]


class Gates:
    """Remembers for five minutes who came to the control ports."""

    def __init__(self) -> None:
        """Starts without having seen anybody."""
        self.dicVisitors: dict[str, Visitor] = {}
        self._lstWrong: deque[float] = deque(maxlen=1000)

    def note(self, lstVisits: Iterable[Visit], dblNow: float) -> None:
        """Takes in who is connected at this moment."""
        for objVisitor in self.dicVisitors.values():
            objVisitor.intOpen = 0
        for objVisit in lstVisits:
            objVisitor = self.dicVisitors.setdefault(objVisit.strAddress, Visitor())
            objVisitor.dicSeen.setdefault((objVisit.intPort, objVisit.intFrom), dblNow)
            objVisitor.intOpen += objVisit.blnOpen
        for strAddress, objVisitor in list(self.dicVisitors.items()):
            objVisitor.dicSeen = {tupEnd: dblAt for tupEnd, dblAt in objVisitor.dicSeen.items() if dblNow - dblAt < WINDOW}
            if not objVisitor.dicSeen:
                del self.dicVisitors[strAddress]

    def strangers(self, itrKnown: Iterable[str]) -> list[str]:
        """The addresses from the internet that nobody named."""
        lstKnown = list(itrKnown)
        return [strAddress for strAddress in self.dicVisitors if outside(strAddress) and not is_known(strAddress, lstKnown)]

    def read(self, lstLines: Iterable[str], dblNow: float) -> int:
        """Counts wrong passwords in new lines of the server's log, and says how many there were."""
        intWrong = sum(bool(_REFUSED.search(strLine)) for strLine in lstLines)
        self._lstWrong.extend([dblNow] * intWrong)
        return intWrong

    def wrong(self, dblNow: float) -> int:
        """How many wrong passwords there were in the last five minutes."""
        return sum(dblNow - dblAt < WINDOW for dblAt in self._lstWrong)

    def forget_wrong(self) -> None:
        """Starts counting wrong passwords again, after they were told."""
        self._lstWrong.clear()
