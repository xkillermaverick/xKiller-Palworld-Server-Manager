"""Whether this app is used for fun or for a business. Only a business needs a license.

Nobody can prove this from the outside, so a sign only makes ``reminder.py`` speak up, and everybody can say that it is a
false alarm. When activation is on at xkillerclan.com, every install without a license asks there at each start if it may
go on, and the website's owner looks at the false alarms. He is also the only one who can block an install. When it is
off, nothing is sent, and a false alarm simply counts. What counts as a business is written in COMMERCIAL-USE.md.

These are not signs, however many there are: players, servers, donations, supporter pages, a rented computer, or a panel
such as AMP, Pelican or Pterodactyl. Large groups of friends use all of them.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import commercial, doubt, identity, ini, outside, remote
from .events import Kind, Level
from .layout import MAC, WINDOWS

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

HOUR = 3600
# How many days this computer can keep the website away before the app locks, and when it says so.
KEPT_DAYS = 30
_SAID = (KEPT_DAYS - 1, 20, 10, 5, 3, 2, 1)
PERSONAL, BUSINESS = "personal", "business"


@dataclass(frozen=True, slots=True)
class Sign:
    """One reason to think of a business."""

    strId: str
    strReason: str
    # The text it was found in, which every player can read.
    strText: str = ""


SAID = Sign("said", "This app is set to “For a business”.")
CUSTOMERS = Sign("customers", "Customers is on, which is for renting out servers.")
SHOP = Sign("shop", "A text of your server points to a paid shop.")
RENT = Sign("rent", "A text of your server offers servers for rent.")
PANEL = Sign("panel", "TCAdmin is installed here, which is made for renting out servers.")
WORK = Sign("work", "This computer is managed by an organization.")
# What a report is about when an install was blocked by mistake.
BLOCK = Sign("block", "")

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


# Deciding


class Usage:
    """Looks for a sign now and then, and knows what the website's owner decided."""

    def __init__(self, objEngine: Engine) -> None:
        """Waits a few minutes, so that nobody is bothered while they set up the app."""
        self._objEngine = objEngine
        self._dblNext = 0.0
        self._tupFound: tuple[Sign, ...] = ()
        self.blnLooked = False

    @property
    def options(self):
        """What was said and decided so far."""
        return self._objEngine.settings.objUse

    def tick(self, dblNow: float) -> None:
        """Looks once an hour. The first time is a few minutes after the start, or at once when there was a sign before."""
        if not self._dblNext:
            self._dblNext = dblNow + (0 if self.options.intReminders else 300)
        if dblNow >= self._dblNext:
            self._dblNext = dblNow + HOUR
            self._objEngine.background(self.look, "usage")

    def look(self) -> None:
        """Finds every sign there is. With a license there is nothing to look for."""
        self._tupFound = () if commercial.licensed(self._objEngine) else tuple(self._find())
        self.blnLooked = True

    def _find(self):
        """One sign after the other, each of them once."""
        dicTexts = {}
        for strText in texts(self._objEngine):
            if (objSign := sign_in_text(strText)) is not None:
                dicTexts.setdefault(objSign.strId, replace(objSign, strText=strText[:300]))
        yield from dicTexts.values()
        # These say something about this computer, so they matter only when the server runs here.
        if not self._objEngine.distant:
            if renting_panel():
                yield PANEL
            if managed():
                yield WORK

    @property
    def signs(self) -> list[Sign]:
        """The signs that count now. One that was reported as a false alarm does not, until somebody decides otherwise."""
        if commercial.licensed(self._objEngine) or self.options.strVerdict == remote.OPEN:
            return []
        lstAll = [SAID] if self.options.strUse == BUSINESS else []
        if commercial.used(self._objEngine) and not commercial.covered(self._objEngine):
            lstAll.append(CUSTOMERS)
        setQuiet = {*self.options.lstReported, *self.options.lstCleared}
        return [objSign for objSign in (*lstAll, *self._tupFound) if objSign.strId not in setQuiet]

    @property
    def judged(self) -> bool:
        """Says if the website's owner looked at this install and calls it a business."""
        return self.options.strVerdict == remote.BUSINESS and not commercial.licensed(self._objEngine)

    @property
    def blocked(self) -> bool:
        """Says if this install starts nothing new: the website blocked it, or this computer blocks the website."""
        return self.locked or self._refused

    @property
    def _refused(self) -> bool:
        """Says if the website blocked this install. A license always counts more, and a hacked website counts nothing."""
        return (
            self.options.strVerdict == remote.BLOCKED
            and not commercial.licensed(self._objEngine)
            and not doubt.hacked_at(self._objEngine.settings.objRemote)
        )

    @property
    def block(self) -> str:
        """The same in words."""
        if self.locked:
            return "This computer blocks xkillerclan.com, so the app is not activated any more."
        if self.options.blnForChanges:
            return "The code of this copy was changed, so it is blocked."
        strWhat = "This IP address" if self.options.blnByAddress else "This install"
        return f"Commercial use was detected. {strWhat} is blocked."

    # A computer that keeps the website away

    @property
    def _kept(self) -> bool:
        """Says if it matters that the website is kept away. It does only while installs have to activate themselves."""
        return (
            bool(self.options.strKeptAway)
            and self.activation
            and not self._objEngine.settings.objRemote.blnOffline
            and not commercial.licensed(self._objEngine)
        )

    @property
    def days_left(self) -> int:
        """How many more days the app goes on without the website."""
        return max(0, KEPT_DAYS + 1 - self.options.intKeptAway)

    @property
    def locked(self) -> bool:
        """Says if this computer kept the website away for too long. Offline mode and a license end that at once."""
        return self._kept and not self.days_left

    @property
    def away(self) -> str:
        """What the owner has to read about it, from the second day on. One bad day can happen to anybody."""
        if not self._kept or self.options.intKeptAway < 2 or self.locked:
            return ""
        intDays = self.days_left
        return f"This computer blocks xkillerclan.com. Days until the app locks: {intDays}. {self.helps}"

    @property
    def helps(self) -> str:
        """What to do so that this computer lets the app reach the website again."""
        return outside.WHY.get(self.options.strKeptAway, "")

    def keep_count(self, strWhy: str) -> None:
        """The website did not answer. With a reason it was kept away from this computer, without one it is not known.

        Only days on which it really was kept away are counted, so somebody without the internet loses none.
        """
        objOptions, blnWas = self.options, self.blocked
        varBefore = objOptions.strKeptAway, objOptions.intKeptAway
        objOptions.strKeptAway = strWhy if strWhy in outside.WHY else ""
        # A little less than a day, so that a computer that is on every evening does not miss one.
        if self._kept and abs(time.time() - objOptions.dblKeptAway) > 20 * HOUR:
            objOptions.intKeptAway, objOptions.dblKeptAway = objOptions.intKeptAway + 1, time.time()
            if self.away and self.days_left in _SAID:
                self._objEngine.announce_event(Kind.NOTE, "xkillerclan.com is blocked", self.away, Level.WARNING)
        if varBefore != (objOptions.strKeptAway, objOptions.intKeptAway):
            self._objEngine.save_settings()
        if self.locked and not blnWas:
            self._objEngine.announce_event(Kind.NOTE, "Locked", self.block, Level.ERROR)

    def reached(self) -> None:
        """The website answered, so the days begin again the next time."""
        if self.options.strKeptAway or self.options.intKeptAway:
            self.options.strKeptAway, self.options.intKeptAway, self.options.dblKeptAway = "", 0, 0.0
            self._objEngine.save_settings()

    def choose(self, strUse: str) -> None:
        """Keeps how the app is used."""
        self.options.strUse = strUse
        self._objEngine.save_settings()

    # False alarms

    @property
    def can_report(self) -> bool:
        """Says if somebody can still report a false alarm. Once it was looked at, the answer stands."""
        if self.locked:
            return False
        if self.blocked:
            return BLOCK.strId not in self.options.lstReported
        return bool(self.signs) and not self.judged

    def report(self, strNote: str = "") -> None:
        """Somebody says that this is no business. It counts at once.

        With activation on, the website's owner is asked to look at it.
        """
        objOptions = self.options
        lstSigns = [BLOCK] if self.blocked else self.signs
        for objSign in lstSigns:
            # Setting it to a business by mistake is put right here, and nobody has to look at that.
            if objSign is SAID:
                objOptions.strUse = PERSONAL
                continue
            objOptions.lstReported.append(objSign.strId)
            if self.activation:
                objOptions.dicReports[objSign.strId] = objSign.strText
        objOptions.strNote = " ".join(strNote.split())[:300] if objOptions.dicReports else ""
        self._objEngine.save_settings()
        self._objEngine.objWebsite.ask_soon()

    # Asking the website

    @property
    def activation(self) -> bool:
        """Says if the website's owner wants installs to activate themselves."""
        return self._objEngine.settings.objRemote.blnActivation

    def forget(self) -> None:
        """Ends everything that the website decided, because it does not look after installs any more."""
        objOptions = self.options
        objOptions.dblActivated, objOptions.strVerdict, objOptions.blnByAddress = 0.0, "", False
        objOptions.blnForChanges = objOptions.blnRefused = False
        objOptions.dicReports, objOptions.strNote = {}, ""
        # What was no business stays none.
        setReported = {*objOptions.lstReported, *objOptions.lstCleared} - {BLOCK.strId}
        objOptions.lstReported, objOptions.lstCleared = sorted(setReported), []

    def _to_tell(self) -> dict[str, Any]:
        """What the website hears besides the ID and the version.

        That is whether this copy was changed, false alarms, and a business that goes on without a license.
        """
        objOptions, objReminder = self.options, self._objEngine.objReminder
        objOwn = self._objEngine.objWebsite.objOwn
        dicMore: dict[str, Any] = {"seal": objOwn.strSeal, "code": objOwn.strCode} if objOwn.blnPublished else {}
        if objOwn.tupChanged:
            dicMore["changed"] = [strName[:120] for strName in objOwn.tupChanged[:20]]
        if objOptions.dicReports:
            lstReports = [{"sign": strSign, "text": strText} for strSign, strText in objOptions.dicReports.items()]
            dicMore |= {"reports": lstReports, "note": objOptions.strNote}
        if objReminder.reported:
            lstSigns = [objSign.strId for objSign in self.signs]
            dicMore |= {"signs": lstSigns, "reminders": objOptions.intReminders, "ignored": objReminder.ignored}
        return dicMore

    def _ask(self, dicMore: dict[str, Any]) -> remote.Verdict:
        """Asks once. When the website gave this ID to somebody else, for example in a copied folder, it gets a new one."""
        strInstall, strTicket = identity.read(self._objEngine)
        try:
            objVerdict = remote.check_use(strInstall, strTicket, identity.computer(), dicMore)
        except remote.RemoteError as excError:
            if excError.intStatus != 409:
                raise
            # Another server on this computer may have asked at the same moment, and has the ticket now.
            strAgain, strNow = identity.read(self._objEngine)
            strInstall = strAgain if strNow and strNow != strTicket else identity.renew(self._objEngine)
            objVerdict = remote.check_use(strInstall, identity.read(self._objEngine)[1], identity.computer(), dicMore)
        identity.keep_ticket(self._objEngine, strInstall, objVerdict.strTicket)
        return objVerdict

    @property
    def standing(self) -> str:
        """In words, whether this install is activated, or nothing when it does not have to be."""
        if commercial.licensed(self._objEngine):
            return "Activated with a commercial license."
        if not self.activation:
            return ""
        if self.blocked:
            return self.block
        if self.away:
            return self.away
        if self.options.dblActivated:
            return "Activated for personal use."
        if self._objEngine.settings.objRemote.blnOffline:
            return "Not activated yet, because offline mode is on. Everything works."
        if not self._objEngine.objWebsite.blnAsked:
            return "Activating…"
        strWhy = self._objEngine.objWebsite.strProblem or "The website is not answering."
        return f"Not activated yet. {strWhy} Everything works, and the app tries again."

    def _decided(self) -> tuple[Any, ...]:
        """Everything the website decided, to see if it has to be saved."""
        objNow = self.options
        return (
            objNow.strVerdict,
            objNow.lstCleared,
            objNow.blnByAddress,
            objNow.blnForChanges,
            objNow.blnRefused,
            objNow.dicReports,
            objNow.lstReported.copy(),
        )

    def ask(self) -> bool:
        """Asks if this install may go on, and tells what there is to tell. False when the website was not reached.

        Without an answer everything stays as it was: a website that is down stops nobody, and lifts no block.
        """
        objOptions, dicMore = self.options, self._to_tell()
        try:
            objVerdict = self._ask(dicMore)
        except remote.RemoteError as excError:
            logApp.info("The website did not say if this install may go on: %s", excError)
            self._objEngine.objWebsite.strProblem = str(excError)
            return excError.intStatus == 404  # A website that does not know the question yet is asked again tomorrow.
        self.reached()
        if blnNew := not objOptions.dblActivated and objVerdict.strSaid != remote.BLOCKED:
            objOptions.dblActivated = time.time()
            self._objEngine.announce_event(Kind.NOTE, "Activated", "This install is activated for personal use.", Level.GOOD)
        blnWas, blnJudged = self._refused, self.judged
        varBefore = blnNew, *self._decided()
        objOptions.strVerdict = "" if objVerdict.strSaid == remote.NONE else objVerdict.strSaid
        objOptions.lstCleared = list(objVerdict.tupCleared)
        objOptions.blnByAddress, objOptions.blnForChanges = objVerdict.blnByAddress, objVerdict.blnForChanges
        objOptions.blnRefused = objVerdict.blnRefused
        # What was added while the website was asked goes with the next question.
        objOptions.dicReports = {
            strSign: strText
            for strSign, strText in objOptions.dicReports.items()
            if strSign not in {dicOne["sign"] for dicOne in dicMore.get("reports", ())}
        }
        if self.judged and not blnJudged:
            self._objEngine.objReminder.hurry()
        if not self._refused and BLOCK.strId in objOptions.lstReported:
            objOptions.lstReported.remove(BLOCK.strId)
        if varBefore != (False, *self._decided()):
            self._objEngine.save_settings()
        if self._refused and not blnWas:
            self._objEngine.announce_event(Kind.NOTE, "Blocked", self.block, Level.ERROR)
        return True
