"""Keeps attackers away from the control panel.

Every request passes here first. Programs that look for holes ask for pages this site never had, so the first such
question blocks them. Wrong passwords block an address for longer and longer. Nobody at this computer is ever blocked.
"""

from __future__ import annotations

import ipaddress
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ..files import from_row, read_json, to_row, write_json
from ..settings import SiteSettings

type Address = ipaddress.IPv4Address | ipaddress.IPv6Address
type Network = ipaddress.IPv4Network | ipaddress.IPv6Network

LONGEST_BLOCK = 7 * 86400.0
REMEMBERED = 5000  # Addresses kept in memory. An attack from more of them cannot fill it up.
TRAP_HOURS = 24
# What only a program that looks for holes asks for.
_TRAPS = re.compile(
    r"\.(php\d?|asp|aspx|jsp|cgi|env|git|svn|sql|bak|ini|cfg|ya?ml|pem|key)(/|$)"
    r"|/(wp-|wordpress|phpmyadmin|pma|xmlrpc|cgi-bin|vendor/|\.aws|\.ssh|\.git|\.env|\.vscode|actuator|solr|boaform|"
    r"hnap1|manager/html|owa/|ecp/|autodiscover|_ignition|telescope|server-status|geoserver)"
    r"|\.\./|%2e%2e|%00|<script|union(\s|%20|\+)+select|/etc/passwd|\$\{jndi",
    re.IGNORECASE,
)


@dataclass(slots=True)
class Block:
    """An address that is kept out."""

    strNetwork: str
    strWhy: str
    dblSince: float
    dblUntil: float
    # How often it was blocked. The next time takes twice as long.
    intTimes: int = 1
    strBy: str = ""


@dataclass(slots=True)
class _Visitor:
    """What an address did lately."""

    dblLeft: float = 0.0
    dblAt: float = 0.0
    lstWrong: list[float] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Verdict:
    """What happens with a request: 0 lets it through, another number is the answer to give."""

    intStatus: int = 0
    strWords: str = ""
    dblWait: float = 0.0


OPEN = Verdict()


def networks(itrTexts: Iterable[str]) -> list[Network]:
    """Addresses and ranges from the settings. What cannot be read is left out."""
    lstFound: list[Network] = []
    for strText in itrTexts:
        try:
            lstFound.append(ipaddress.ip_network(strText.strip(), strict=False))
        except ValueError:
            continue
    return lstFound


def plain(strAddress: str) -> Address | None:
    """An address in its simplest form. An IPv4 address inside IPv6 comes out as itself, and a port behind it goes."""
    if strAddress.count(":") == 1 or "]:" in strAddress:
        strAddress = strAddress.rpartition(":")[0]
    try:
        objAddress = ipaddress.ip_address(strAddress.split("%")[0].strip("[]"))
    except ValueError:
        return None
    return getattr(objAddress, "ipv4_mapped", None) or objAddress


def group(objAddress: Address) -> Network:
    """Who is counted together: one IPv4 address, or the /64 that one IPv6 connection gets."""
    return ipaddress.ip_network((objAddress, 64 if objAddress.version == 6 else 32), strict=False)


def inside(objAddress: Address, lstNetworks: Iterable[Network]) -> bool:
    """Says if an address is in one of these ranges."""
    return any(objAddress.version == objNetwork.version and objAddress in objNetwork for objNetwork in lstNetworks)


def at_home(objAddress: Address) -> bool:
    """Says if an address belongs to this computer or this network."""
    return objAddress.is_loopback or objAddress.is_link_local or (objAddress.is_private and not objAddress.is_unspecified)


class Shield:
    """Decides about every request before anything else looks at it."""

    def __init__(self, pthFile: Path, objOptions: SiteSettings, fncTell: Callable[[str, str], None]) -> None:
        """Reads the blocks that still count. ``fncTell`` writes a new block in the event log."""
        self._pthFile, self._fncTell = pthFile, fncTell
        self._lckGuard = threading.RLock()
        self._dicVisitors: dict[Network, _Visitor] = {}
        self._dicNames: dict[str, list[float]] = {}
        self._dicBlocks: dict[str, Block] = {}
        varRaw = read_json(pthFile)
        for varRow in varRaw if isinstance(varRaw, list) else []:
            try:
                objBlock = from_row(Block, varRow)
                ipaddress.ip_network(objBlock.strNetwork)
            except (TypeError, ValueError):
                continue
            self._dicBlocks[objBlock.strNetwork] = objBlock
        self.use(objOptions)

    def use(self, objOptions: SiteSettings) -> None:
        """Takes over the settings."""
        self._objOptions = objOptions
        self._lstOnly, self._lstRefused = networks(objOptions.lstOnly), networks(objOptions.lstRefused)
        self._setCountries = {strCode.strip().upper() for strCode in objOptions.lstCountries if strCode.strip()}

    # Asking

    def look(self, objAddress: Address, strPath: str, strCountry: str = "", *, blnDoor: bool = False) -> Verdict:
        """Decides about one request. Whoever comes through the website's address on the internet may be anywhere."""
        objOptions = self._objOptions
        if objOptions.strReach == "here" and not blnDoor and not objAddress.is_loopback:
            return Verdict(403, "This site can only be used on its own computer.")
        if objOptions.strReach == "home" and not blnDoor and not at_home(objAddress):
            return Verdict(403, "This site can only be used on its own network.")
        if objAddress.is_loopback or not objOptions.blnShield:
            return OPEN
        if inside(objAddress, self._lstRefused) or (self._lstOnly and not inside(objAddress, self._lstOnly)):
            return Verdict(403, "This address may not use this site.")
        if self._setCountries and strCountry and (strCountry in self._setCountries) != objOptions.blnOnlyCountries:
            return Verdict(403, "This site is not available in your country.")
        objGroup, dblNow = group(objAddress), time.time()
        with self._lckGuard:
            objBlock = self._dicBlocks.get(str(objGroup))
            if objBlock is not None and objBlock.dblUntil > dblNow:
                return Verdict(403, "This address is blocked for now.", objBlock.dblUntil - dblNow)
        if objOptions.blnTraps and _TRAPS.search(strPath):
            self.block(objGroup, "Looked for holes in the site", TRAP_HOURS * 3600)
            return Verdict(404, "There is nothing here.")
        return self._pace(objGroup, dblNow)

    def _pace(self, objGroup: Network, dblNow: float) -> Verdict:
        """Lets everybody ask a certain number of things each minute, with some room for a page that just opened."""
        dblEach = self._objOptions.intPerMinute / 60
        with self._lckGuard:
            objVisitor = self._visitor(objGroup)
            dblFull = float(self._objOptions.intPerMinute)
            dblFilled = objVisitor.dblLeft + (dblNow - objVisitor.dblAt) * dblEach if objVisitor.dblAt else dblFull
            objVisitor.dblLeft, objVisitor.dblAt = min(dblFull, dblFilled), dblNow
            if objVisitor.dblLeft < 1:
                return Verdict(429, "Too many requests. Wait a moment.", (1 - objVisitor.dblLeft) / dblEach)
            objVisitor.dblLeft -= 1
        return OPEN

    def uncount(self, objAddress: Address) -> None:
        """Takes the last question out of the count again.

        A manager with a right key asks for many people at once, so the limit for one visitor does not fit it.
        """
        with self._lckGuard:
            objVisitor = self._dicVisitors.get(group(objAddress))
            if objVisitor is not None:
                objVisitor.dblLeft = min(float(self._objOptions.intPerMinute), objVisitor.dblLeft + 1)

    def _visitor(self, objGroup: Network) -> _Visitor:
        """What is known about an address. The one that was quiet the longest is forgotten first."""
        objVisitor = self._dicVisitors.pop(objGroup, None) or _Visitor()
        self._dicVisitors[objGroup] = objVisitor
        while len(self._dicVisitors) > REMEMBERED:
            self._dicVisitors.pop(next(iter(self._dicVisitors)))
        return objVisitor

    # Signing in

    def may_try(self, strName: str, blnKnown: bool) -> Verdict:
        """Slows guessing at one account down when it comes from many addresses at once.

        Somebody who signed in from this address before can always try, so an attacker cannot keep the owner out.
        """
        if blnKnown or not self._objOptions.blnShield:
            return OPEN
        dblNow = time.time()
        with self._lckGuard:
            lstWrong = [dblAt for dblAt in self._dicNames.get(strName.strip().casefold(), []) if dblNow - dblAt < 900]
        if len(lstWrong) < self._objOptions.intTries * 4:
            return OPEN
        dblWait = 30 - (dblNow - lstWrong[-1])
        return Verdict(429, "Too many wrong tries for this account. Wait half a minute.", dblWait) if dblWait > 0 else OPEN

    def wrong(self, objAddress: Address, strName: str) -> None:
        """Somebody typed a wrong name, password or code."""
        if not self._objOptions.blnShield:
            return
        dblNow, objGroup = time.time(), group(objAddress)
        with self._lckGuard:
            strPlain = strName.strip().casefold()[:80]
            self._dicNames[strPlain] = [*self._dicNames.pop(strPlain, []), dblNow][-100:]
            while len(self._dicNames) > REMEMBERED:
                self._dicNames.pop(next(iter(self._dicNames)))
            objVisitor = self._visitor(objGroup)
            objVisitor.lstWrong = [dblAt for dblAt in objVisitor.lstWrong if dblNow - dblAt < 3600] + [dblNow]
            blnEnough = len(objVisitor.lstWrong) >= self._objOptions.intTries
            if blnEnough:
                objVisitor.lstWrong = []
        if blnEnough and not objAddress.is_loopback:
            self.block(
                objGroup, f"{self._objOptions.intTries} wrong tries to sign in", self._objOptions.intBlockMinutes * 60
            )

    def right(self, objAddress: Address, strName: str) -> None:
        """Somebody signed in, so the earlier mistakes no longer count."""
        with self._lckGuard:
            self._visitor(group(objAddress)).lstWrong = []
            self._dicNames.pop(strName.strip().casefold()[:80], None)

    # Blocks

    def block(self, objGroup: Network, strWhy: str, dblSeconds: float, strBy: str = "") -> Block:
        """Keeps an address out. Every time again takes twice as long, up to a week."""
        dblNow = time.time()
        with self._lckGuard:
            objOld = self._dicBlocks.get(str(objGroup))
            # Somebody who behaved for a month starts again.
            intTimes = objOld.intTimes + 1 if objOld and dblNow - objOld.dblUntil < 30 * 86400 else 1
            dblLasts = dblSeconds if strBy else min(LONGEST_BLOCK, dblSeconds * 2 ** min(intTimes - 1, 12))
            objBlock = Block(str(objGroup), strWhy, dblNow, dblNow + dblLasts, intTimes, strBy)
            self._dicBlocks[str(objGroup)] = objBlock
            self._save(dblNow)
        self._fncTell(name(objGroup), strWhy)
        return objBlock

    def lift(self, strNetwork: str) -> bool:
        """Lets an address in again, and forgets that it was blocked."""
        with self._lckGuard:
            objBlock = self._dicBlocks.pop(strNetwork, None)
            if objBlock is not None:
                self._dicVisitors.pop(ipaddress.ip_network(strNetwork), None)
                self._save(time.time())
        return objBlock is not None

    def blocks(self) -> list[Block]:
        """The addresses that are kept out now, the newest first."""
        dblNow = time.time()
        with self._lckGuard:
            lstNow = [objBlock for objBlock in self._dicBlocks.values() if objBlock.dblUntil > dblNow]
        return sorted(lstNow, key=lambda objBlock: objBlock.dblSince, reverse=True)

    def _save(self, dblNow: float) -> None:
        """Writes the blocks down. The ones that ended long ago are left out, and there are never too many."""
        lstKept = sorted(self._dicBlocks.values(), key=lambda objBlock: objBlock.dblUntil)[-REMEMBERED:]
        self._dicBlocks = {objBlock.strNetwork: objBlock for objBlock in lstKept if dblNow - objBlock.dblUntil < 30 * 86400}
        write_json(self._pthFile, [to_row(objBlock) for objBlock in self._dicBlocks.values()], blnPrivate=True)


def name(objGroup: Network) -> str:
    """An address the way people write it."""
    return str(objGroup.network_address) if objGroup.version == 4 and objGroup.prefixlen == 32 else str(objGroup)
