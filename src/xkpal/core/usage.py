"""Whether this app is used for fun or for a business. Only a business has to ask for permission.

Nobody can prove this from the outside, so a sign never decides anything: it only makes the app ask, once. The answer
stays on this computer and nothing is switched off. What counts as a business is written in COMMERCIAL-USE.md.

These are not signs, however many there are: players, servers, donations, supporter pages, a rented computer, or a panel
such as AMP, Pelican or Pterodactyl. Large groups of friends use all of them.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import account, ini
from .layout import MAC, WINDOWS

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

HOUR = 3600
PERSONAL, BUSINESS = "personal", "business"
NOTICE = "A business asks xKillerMaverick for permission to use this app. Everything keeps working in the meantime."
_TOLD = "told"


@dataclass(frozen=True, slots=True)
class Sign:
    """One reason to ask, with the question that goes with it."""

    strId: str
    strQuestion: str


SHOP = Sign(
    "shop",
    "This app is free, also for servers that take money to pay the bills. A text of your server points to a paid shop. "
    "Does it earn more than the server costs?",
)
RENT = Sign(
    "rent",
    "This app is free for your own servers, however many there are. A text of your server offers servers for rent. "
    "Do you rent servers to other people?",
)
PANEL = Sign(
    "panel",
    "This app is free for your own servers, however many there are. TCAdmin is installed here, which is made for renting "
    "out servers. Do you rent servers to other people?",
)
WORK = Sign(
    "work",
    "This app is free for private use, schools and charities. This computer is managed by an organization. "
    "Is the server run for a business?",
)

# Sites that exist to sell things on game servers. Supporter pages such as Patreon or Ko-fi are left out on purpose.
_SHOPS = r"\b(?:[\w-]+\.)*(?:tebex\.io|buycraft\.net|craftingstore\.net|paynow\.gg)\b"
_RANK = r"(?:vip|premium|rank|ranks|kits?|slots?|access)"
_PRICE = r"(?:[$€£]\s?\d+(?:[.,]\d+)?|\b\d+(?:[.,]\d+)?\s?(?:[$€£]|usd|eur|gbp|dollars?|euros?)(?!\w))"
_SELLS = re.compile(
    rf"{_SHOPS}|\b(?:buy|purchase)\s+(?:\w+\s+){{0,2}}{_RANK}\b.{{0,40}}(?:{_PRICE}|https?://|www\.)"
    rf"|\b{_RANK}\s+(?:for|only|from|costs?)\s+(?:only\s+)?{_PRICE}",
    re.IGNORECASE,
)
_RENTS = re.compile(
    r"\brent\s+(?:your\s+own|our)\s+(?:\w+\s+){0,2}servers?\b|\bservers?\s+(?:for|to)\s+rent\b"
    rf"|\bservers?\s+(?:hosting\s+)?(?:from|starting\s+at|for)\s+(?:only\s+)?{_PRICE}",
    re.IGNORECASE,
)
# A line about keeping the server alive together is never a sign, whatever amount is in it.
_SHARED = re.compile(
    r"donat|donor|supporters?\b|support (?:us|the|our|this)|tip\s?jar|chip in|crowdfund|pay for the|bills?\b|costs\b",
    re.IGNORECASE,
)


def sign_in_text(strText: str) -> Sign | None:
    """Looks at one text that players can read."""
    if _SHARED.search(strText):
        return None
    if _RENTS.search(strText):
        return RENT
    return SHOP if _SELLS.search(strText) else None


def texts(objEngine: Engine) -> list[str]:
    """Every text that players of this server can read."""
    objMessages = objEngine.settings.objMessages
    lstTexts = [objMessages.strWelcome, *objMessages.lstLines]
    if objEngine.objWorld is not None:
        dicWorld = objEngine.objWorld.raw()
        lstTexts += [ini.unquote(dicWorld.get(strKey, "")) for strKey in ("ServerName", "ServerDescription")]
    return lstTexts


# The computer


def _windows_managed() -> bool:
    """Says if this PC is in a domain of a company, or signed in to its cloud. A private Microsoft account is neither."""
    import winreg

    ptrName, intKind = ctypes.c_wchar_p(), ctypes.c_int()
    # 3 means that the PC belongs to a domain.
    if not ctypes.windll.netapi32.NetGetJoinInformation(None, ctypes.byref(ptrName), ctypes.byref(intKind)):
        ctypes.windll.netapi32.NetApiBufferFree(ptrName)
        if intKind.value == 3:
            return True
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\CloudDomainJoin\JoinInfo"
        ) as objHandle:
            return winreg.QueryInfoKey(objHandle)[0] > 0
    except OSError:
        return False


def _mac_managed() -> bool:
    """Says if an organization manages this Mac."""
    objSaid = subprocess.run(
        ["/usr/bin/profiles", "status", "-type", "enrollment"], capture_output=True, text=True, timeout=20, check=False
    )
    return "MDM enrollment: Yes" in objSaid.stdout


def managed() -> bool:
    """Says if this computer belongs to an organization. No answer counts as no."""
    try:
        if WINDOWS:
            return _windows_managed()
        return _mac_managed() if MAC else os.path.exists("/etc/krb5.keytab")  # noqa: PTH110 - never raises
    except (OSError, AttributeError, subprocess.SubprocessError):
        logApp.info("It is not known who manages this computer", exc_info=True)
        return False


def renting_panel() -> bool:
    """Says if TCAdmin is installed. It is sold to companies that rent out servers."""
    pthPlace = (
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "TCAdmin2" if WINDOWS else Path("/home/tcadmin/Monitor")
    )
    return os.path.isdir(pthPlace)  # noqa: PTH112 - never raises


# Asking


class Usage:
    """Looks for a sign now and then, and remembers the answers."""

    def __init__(self, objEngine: Engine) -> None:
        """Waits a few minutes, so that nobody is asked while they set up the app."""
        self._objEngine = objEngine
        self._dblNext = 0.0
        self.objSign: Sign | None = None

    @property
    def options(self):
        """What was answered so far."""
        return self._objEngine.settings.objUse

    def tick(self, dblNow: float) -> None:
        """Looks once an hour. The first time is a few minutes after the start."""
        if not self._dblNext:
            self._dblNext = dblNow + 300
        elif dblNow >= self._dblNext:
            self._dblNext = dblNow + HOUR
            self._objEngine.background(self.look, "usage")

    def look(self) -> None:
        """Finds the first sign that was not asked about before."""
        self.objSign = None if self._settled else next(filter(self._open, self._signs()), None)

    @property
    def _settled(self) -> bool:
        """There is nothing to ask: it is known to be a business, or the app is activated."""
        return self.options.strUse == BUSINESS or account.activated(self._objEngine)

    def _open(self, objSign: Sign | None) -> bool:
        """This sign is there and was not answered yet."""
        return objSign is not None and objSign.strId not in self.options.lstAnswered

    def _signs(self):
        """Every sign there is, one after the other."""
        for strText in texts(self._objEngine):
            yield sign_in_text(strText)
        # These say something about this computer, so they matter only when the server runs here.
        if not self._objEngine.distant:
            yield PANEL if renting_panel() else None
            yield WORK if managed() else None

    @property
    def question(self) -> str:
        """What to ask right now, or nothing."""
        return self.objSign.strQuestion if self.objSign is not None and not self._settled else ""

    def answer(self, *, blnBusiness: bool) -> None:
        """Keeps the answer to the question. The same question never comes again."""
        if self.objSign is not None and self.objSign.strId not in self.options.lstAnswered:
            self.options.lstAnswered.append(self.objSign.strId)
        self.objSign = None
        self.choose(BUSINESS if blnBusiness else PERSONAL)

    def choose(self, strUse: str) -> None:
        """Keeps how the app is used."""
        self.options.strUse = strUse
        self._objEngine.save_settings()

    @property
    def notice(self) -> str:
        """What a business should know, until it was read once."""
        return NOTICE if self.options.strUse == BUSINESS and _TOLD not in self.options.lstAnswered else ""

    def read(self) -> None:
        """Somebody read the notice, so it does not come again."""
        if _TOLD not in self.options.lstAnswered:
            self.options.lstAnswered.append(_TOLD)
            self._objEngine.save_settings()
