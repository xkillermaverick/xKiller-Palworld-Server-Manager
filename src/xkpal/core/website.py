"""Asks the website at each start and once a day: about its switches, messages and the logo, a sign-in or a key.

The switches and messages are one small file, the same for everybody. The website says how often to look at it, and as long
as nothing changed its answer is empty.

One of the switches is activation. Only when it is on, the app also asks if this install may go on, and sends its ID.
Every answer has to be signed by the website, which ``proof.py`` checks. Offline mode closes the website for the whole
app, and with a license there is no question about the install. A sign-in or a key that counts for good is only asked
about when the app looks for updates, which parts/updater.py does.

When something the website sends looks like the work of somebody who broke in, the app stays away from it for two days.
Then it reads the one small file again, and only a clean one opens the website for everything else. See ``doubt.py``.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from .. import services
from . import (
    account,
    agreement,
    commercial,
    doubt,
    download,
    free,
    greetings,
    logo,
    outside,
    ownfiles,
    proof,
    text,
    webpicture,
    whom,
)
from .download import DownloadError, fetch_changed
from .events import Kind, Level
from .games import signs
from .proof import Signed

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

DAY, HOUR = 86400, 3600
AWAY = "The website is not answering."
_FREE, _LICENSE, _DISABLED = "free", "license", "disabled"
_TITLES = {_FREE: "Free for everybody now", _LICENSE: "Moved to the commercial license", _DISABLED: "Disabled for everybody"}
_BAD = (_TITLES[_LICENSE], _TITLES[_DISABLED])
_WORDS = 300  # The most letters of a reason.
_SOONEST = 5  # Minutes between two looks at the file, however often the website wants it.
_DARK = 48 * HOUR  # How long the app stays away from a website that looks hacked.
_HACKED = "xkillerclan.com may have been hacked."
_FALSE = "Its answer was not signed as before."
OFFLINE = "Offline mode is on, so the website is not contacted."
_FRESH = 600  # Seconds a look at the file is good enough before a world is changed.
_PATIENCE = 5  # Seconds the app waits for the first answer before it looks after anything.


class Website:
    """Looks when the app starts, once a day, and whenever somebody wants to know."""

    def __init__(self, objEngine: Engine) -> None:
        """Waits for the first turn."""
        self._objEngine = objEngine
        self._dblNext = 0.0
        # The same for the file with the switches and messages alone, and how many seconds are between two looks.
        self._dblNews, self._dblEvery = 0.0, float(DAY)
        self._dblLooked = 0.0
        # The mark of the file this app has read, so that the website only sends it again when it is another one.
        self._strMark = ""
        self.lstMessages: list[greetings.Message] = []
        # The website has a page with links that pay a commission. The app itself has none and counts nothing.
        self.blnPartners = False
        # More designs for the text of the event log (eventlook.py), for whoever is signed in. Checked there before use.
        self.dicDesigns: Any = None
        self.varThemes: Any = None
        # How cheaters give themselves away on servers of other games.
        self.objSigns: signs.Rules | None = None
        # The first question is over, with or without an answer.
        self.blnAsked = False
        # The logo and the switches were asked about since something that uses them is on.
        self._blnKnown = False
        # Why the last question had no answer that counts.
        self.strProblem = ""
        # How often in a row an answer was not signed, although this website signs.
        self._intFalse = 0
        self._prove()
        self._varActive = account.activated(objEngine), free.disabled(objEngine)
        # If this copy is as it was published. Known after the first look.
        self.objOwn, self._dblOwn = ownfiles.Look(), 0.0
        # What GitHub says about this version. The app updates ask for it.
        self.strPublished = ""
        self._lckLooking = threading.Lock()
        self.apply()

    def _prove(self) -> None:
        """Reads what the website said last from its signed words, so that nobody can change it in the settings file."""
        objRemote = self._objEngine.settings.objRemote
        account.prove(self._objEngine)
        try:
            objSigned = proof.prove(services.SETTINGS, *(objRemote.lstSwitches or ("", "")))
        except (proof.NotOurs, TypeError):
            objRemote.lstSwitches, objRemote.dicFree, objRemote.blnActivation = [], {}, False
            objRemote.lstDisabled, objRemote.dicWhy = [], {}
            return
        self._read(objSigned)
        objRemote.blnActivation = objSigned.dicSaid.get("activation") is True

    @property
    def offline(self) -> bool:
        """The user does not want the website to be contacted."""
        return self._objEngine.settings.objRemote.blnOffline

    def apply(self) -> None:
        """Opens or closes the website for the whole app, as the user chose."""
        strHost = urlsplit(services.WEBSITE).hostname or ""
        blnWas = strHost in download.dicClosed
        if strWhy := self.hacked or (OFFLINE if self.offline else ""):
            download.dicClosed[strHost] = strWhy
        elif blnWas:
            del download.dicClosed[strHost]
            self._dblNext = 0.0

    # A website that looks hacked

    @property
    def hacked(self) -> str:
        """In words, that the app stays away from the website and until when. Empty when all is well."""
        objRemote = self._objEngine.settings.objRemote
        if not objRemote.strHacked:
            return ""
        return f"{_HACKED} The app stays away from it and looks again {text.when(objRemote.dblLookAgain, blnInside=True)}."

    def go_dark(self, strWrong: str, tupProof: Sequence[str] = ()) -> None:
        """Stays away from the website for two days: no switches, messages, updates, activation or remote control."""
        objRemote = self._objEngine.settings.objRemote
        blnNew, dblNow = not objRemote.strHacked, time.time()
        logApp.warning("The website looks hacked: %s", strWrong)
        objRemote.strHacked, objRemote.dblLookAgain = strWrong, dblNow + _DARK
        if blnNew or tupProof:
            objRemote.lstHackProof = list(tupProof)
        self.apply()
        self.strProblem, self._strMark, self._intFalse = self.hacked, "", 0
        self._objEngine.save_settings()
        if blnNew:
            strDetail = (
                f"{strWrong} The app stays away from it for 48 hours, then looks again. Do not enter a password there."
            )
            with whom.asked_by(""):
                self._objEngine.announce_event(Kind.THREAT, _HACKED.rstrip("."), strDetail, Level.ERROR)

    def _back_to_normal(self) -> None:
        """The website sent a clean file, so it is used again."""
        objRemote = self._objEngine.settings.objRemote
        objRemote.strHacked, objRemote.dblLookAgain, objRemote.lstHackProof = "", 0.0, []
        self.apply()
        self._objEngine.save_settings()
        with whom.asked_by(""):
            self._objEngine.announce_event(
                Kind.NOTE, "xkillerclan.com is back to normal", "The app uses it again.", Level.GOOD
            )

    def _look_again(self) -> bool:
        """Reads the one file, although the website is closed for everything else. True when it is clean."""
        with self._lckLooking:
            objRemote = self._objEngine.settings.objRemote
            objRemote.dblLookAgain = max(objRemote.dblLookAgain, time.time() + HOUR)
            return self._ask_settings() and not self.hacked

    def compare(self) -> None:
        """Looks if this copy is still as it was published. This needs no website."""
        self._dblOwn = time.time() + DAY
        self.objOwn = ownfiles.look(strPublished=self.strPublished)

    @property
    def changed(self) -> bool:
        """Says if there is a change of the app's own files that nobody has decided about yet."""
        return self.objOwn.mark not in ("", self._objEngine.settings.objInterface.strKeptChanges)

    def tick(self, dblNow: float) -> None:
        """Asks when it is time for it, and notices when a license runs out or counts again."""
        if dblNow >= self._dblOwn:
            self._dblOwn = dblNow + DAY
            self._objEngine.background(self.compare, "own-files")
        varActive = account.activated(self._objEngine), free.disabled(self._objEngine)
        if varActive != self._varActive:
            self._varActive = varActive
            self._objEngine.save_settings()
        blnNew = self._wants_settings and not self._blnKnown
        if self.offline:
            return
        if self.hacked:
            objRemote = self._objEngine.settings.objRemote
            # A clock that was far ahead when this began does not keep the website closed for years.
            if dblNow >= objRemote.dblLookAgain or objRemote.dblLookAgain > dblNow + _DARK * 2:
                objRemote.dblLookAgain = dblNow + HOUR
                self._objEngine.background(self._look_again, "website")
            return
        if not self._wanted:
            return
        if dblNow < self._dblNext and not blnNew:
            if dblNow >= self._dblNews and self._blnKnown:
                self._plan(dblNow)
                self._objEngine.background(self._news, "website")
            return
        self._blnKnown = self._wants_settings
        # A block can be taken back, so a blocked install asks more often.
        self._dblNext = dblNow + (HOUR if self._objEngine.objUsage.blocked else DAY)
        self._objEngine.background(self._look, "website")

    def first(self) -> None:
        """Asks before this app starts or changes anything by itself. A website that is slow or away does not hold it up."""
        if not self.offline and not self.hacked and not commercial.licensed(self._objEngine):
            self._dblNext, self._blnKnown = time.time() + DAY, self._wants_settings
            self._objEngine.background(self._look, "website").join(_PATIENCE)
        self.blnAsked = True

    def _plan(self, dblNow: float) -> None:
        """Sets when to look at the file again. Everybody at a slightly different time, so they do not all come at once."""
        self._dblNews = dblNow + self._dblEvery * random.uniform(0.9, 1.1)  # noqa: S311

    def _news(self) -> None:
        """Looks at the file alone."""
        with self._lckLooking:
            if not self._ask_settings():
                self._dblNews = max(self._dblNews, time.time() + HOUR)

    def hear(self, dblAt: float) -> None:
        """The website mentioned from when its file is. A newer one is read with the next turn."""
        if dblAt > self._known_at():
            self._dblNews = 0.0

    def look_before(self) -> None:
        """Looks at the file once more before something changes a world, because that part may be disabled since then.

        A look from a few minutes ago is good enough, and a website that is slow or away does not hold anything up.
        """
        if self.offline or self.hacked or time.time() - self._dblLooked < _FRESH:
            return
        self._objEngine.background(self._news, "website").join(_PATIENCE)

    def ask_soon(self) -> None:
        """There is something to tell the website, so it is asked with the next turn."""
        self._dblNext = 0.0

    def ask_now(self) -> bool:
        """Asks everything at once, because somebody wants to know. False when the website was not reached."""
        self.apply()
        if self.offline:
            self.strProblem = "Offline mode is on."
            return False
        if self.hacked and not self._look_again():
            self.strProblem = self.hacked
            return False
        self._dblNext, self._blnKnown = time.time() + DAY, self._wants_settings
        blnAnswered = self._look(blnAll=True)
        self.blnAsked = True
        return blnAnswered

    @property
    def _wanted(self) -> bool:
        """Says if there is anything to ask."""
        return self._wants_settings or account.needs_website(self._objEngine) or not commercial.licensed(self._objEngine)

    @property
    def _wants_settings(self) -> bool:
        """The logo, the switches and the messages matter only when one of these is on."""
        dicFeatures = self._objEngine.settings.dicFeatures
        return self._objEngine.settings.objInterface.blnGreetings or any(
            dicFeatures.get(strName) for strName in ("app_updates", "discord_bot", "notifications")
        )

    def _look(self, *, blnAll: bool = False) -> bool:
        """Asks everything once: the switches, the activation and the license. No answer means another try in an hour.

        ``blnAll`` also asks about what counts for good, which is otherwise left alone.
        """
        with self._lckLooking:
            self.compare()
            self.strProblem = ""
            blnLicensed = commercial.licensed(self._objEngine)
            blnAnswered = True
            if blnAll or self._wants_settings or not blnLicensed:
                blnAnswered = self._ask_settings()
            if self.hacked:
                return False
            if not blnLicensed and self._objEngine.settings.objRemote.blnActivation and agreement.settled(self._objEngine):
                blnAnswered = self._objEngine.objUsage.ask() and blnAnswered
            blnAnswered = account.look(self._objEngine, blnAll=blnAll) and blnAnswered
            if not blnAnswered:
                self.strProblem = self.strProblem or AWAY
                self._dblNext = min(self._dblNext, time.time() + HOUR)
            return blnAnswered

    def _ask_settings(self) -> bool:
        """Takes over the switches, the messages and the logo. False when the website did not answer, or looks hacked."""
        self._plan(time.time())
        self._dblLooked = time.time()
        blnDark = bool(self.hacked)
        try:
            varAnswer, strMark = fetch_changed(
                services.SETTINGS, self._strMark, intLimit=256 * 1024, dblTimeout=10, blnEven=blnDark
            )
            if varAnswer is None:
                self._heard()
                self._objEngine.objUsage.reached()
                return True
            objSigned = proof.read(services.SETTINGS, varAnswer)
            self._objEngine.objUsage.reached()
        except DownloadError as excError:
            logApp.info("The website did not answer: %s", excError)
            self.strProblem = AWAY
            self._ask_outside(excError)
            return False
        except proof.NotOurs as excError:
            logApp.warning("The switches were not taken over: %s", excError)
            self.strProblem = str(excError)
            # The website signs for others, so it is something on this computer that answers in its place.
            if self._ask_outside(excError):
                return False
            # A website that signed before does not simply stop. Once can be an update of the website.
            self._intFalse += 1
            if self._known_at() and (self._intFalse > 1 or blnDark):
                self.go_dark(_FALSE)
            return False
        varAnswer, self._strMark, self._intFalse = objSigned.dicSaid, strMark, 0
        if strWrong := doubt.answer(varAnswer):
            self.go_dark(strWrong, (objSigned.strText, objSigned.strSignature))
            return False
        if objSigned.dblAt < self._known_at():
            logApp.warning("The website sent older switches than the ones already here, so they were ignored.")
            if blnDark:
                return False
        else:
            if blnDark:
                self._back_to_normal()
            self._take_switches(objSigned)
            self._heard()
            self._plan(time.time())
            self._take_activation(varAnswer.get("activation") is True)
        try:
            if self._wants_settings and "logo" in varAnswer and logo.refresh(varAnswer["logo"], self._objEngine):
                self._objEngine.objBus.publish(logo.LogoChanged())
        except webpicture.Infected as excError:
            self.go_dark(str(excError))
            return False
        except (DownloadError, OSError) as excError:
            # Without the mark the file is read again, and the logo tried again.
            self._strMark = ""
            logApp.info("The logo was not changed: %s", excError)
        return True

    def _ask_outside(self, excError: Exception) -> bool:
        """Finds out if the website is away for everybody, or kept away from this computer. True for the latter.

        What it says about its switches comes from GitHub then, with the same signature.
        """
        if not (strWhy := outside.reason(excError)):
            return False
        objSeen = outside.ask()
        if objSeen is None or objSeen.objSigned is None:
            self._objEngine.objUsage.keep_count("")
            return False
        objSigned = objSeen.objSigned
        if objSigned.dblAt >= self._known_at() and not self.hacked and not doubt.answer(objSigned.dicSaid):
            if [objSigned.strText, objSigned.strSignature] != self._objEngine.settings.objRemote.lstSwitches:
                self._take_switches(objSigned)
            self._heard()
            self._take_activation(objSigned.dicSaid.get("activation") is True)
        self._objEngine.objUsage.keep_count(strWhy)
        self.strProblem = f"This computer blocks xkillerclan.com. {outside.WHY[strWhy]}"
        return True

    @property
    def partners(self) -> bool:
        """If the page with the offers of partners is worth a hint: it exists, and this person wants to know."""
        objSettings = self._objEngine.settings
        return self.blnPartners and objSettings.objInterface.blnPartners and not self.hacked and not self.offline

    def _heard(self) -> None:
        """Remembers that the website still says the same. Once a day is enough, because it is written to the disk."""
        objRemote = self._objEngine.settings.objRemote
        if abs(time.time() - objRemote.dblHeard) > DAY:
            objRemote.dblHeard = time.time()
            self._objEngine.save_settings()

    def _take_activation(self, blnOn: bool) -> None:
        """Keeps if installs have to activate themselves. When that ends, every decision about this one ends with it."""
        objRemote = self._objEngine.settings.objRemote
        if objRemote.blnActivation is blnOn:
            return
        objRemote.blnActivation = blnOn
        if blnOn:
            # Reminders that were closed before nobody could be blocked for them do not count.
            self._objEngine.settings.objUse.intClosed = 0
        else:
            self._objEngine.objUsage.forget()
        self._objEngine.save_settings()

    def _known_at(self) -> float:
        """When the website signed the switches this app has."""
        lstSwitches = self._objEngine.settings.objRemote.lstSwitches
        try:
            return proof.prove(services.SETTINGS, *(lstSwitches or ("", ""))).dblAt
        except (proof.NotOurs, TypeError):
            return 0.0

    def _read(self, objSigned: Signed) -> None:
        """Takes over the switches this app knows. A missing one stays as usual, and one that is not known is left out."""
        varEvery = objSigned.dicSaid.get("every")
        blnNumber = isinstance(varEvery, (int, float)) and not isinstance(varEvery, bool)
        self._dblEvery = min(DAY, max(_SOONEST, varEvery) * 60) if blnNumber else DAY
        self.lstMessages = greetings.read(objSigned.dicSaid.get("messages"))
        self.blnPartners = objSigned.dicSaid.get("partners") is True
        self.varThemes = objSigned.dicSaid.get("themes")
        self.objSigns = signs.read_rules(objSigned.dicSaid.get("signs"))
        if (varDesigns := objSigned.dicSaid.get("log")) != self.dicDesigns:
            self.dicDesigns = varDesigns
            if self.blnAsked:
                self._objEngine.background(self._objEngine.objEventFile.draw_all, "Drawing the event log")
        objRemote = self._objEngine.settings.objRemote
        varFree, varDisabled, varWhy = (objSigned.dicSaid.get(strName) for strName in ("free", "disabled", "why"))
        dicFree = varFree if isinstance(varFree, dict) else {}
        dicWhy = varWhy if isinstance(varWhy, dict) else {}
        objRemote.dicFree = {strName: dicFree[strName] for strName in free.FREE if isinstance(dicFree.get(strName), bool)}
        objRemote.lstDisabled = free.read_disabled(varDisabled)
        objRemote.dicWhy = {
            strName: " ".join(dicWhy[strName].split())[:_WORDS]
            for strName in free.FREE
            if isinstance(dicWhy.get(strName), str)
        }

    def _take_switches(self, objSigned: Signed) -> None:
        """Keeps them, and tells everybody what changed."""
        objRemote = self._objEngine.settings.objRemote
        blnFirst = not objRemote.lstSwitches
        dicBefore, setUsed = self._state(), self._used()
        self._read(objSigned)
        objRemote.dblHeard = time.time()
        objRemote.lstSwitches = [objSigned.strText, objSigned.strSignature]
        self._varActive = account.activated(self._objEngine), free.disabled(self._objEngine)
        # With the first answer there was no change. Only what somebody already uses is worth a word then.
        dicMoved = {
            strName: strNow
            for strName, strNow in self._state().items()
            if strNow != dicBefore[strName] and (not blnFirst or strName in setUsed)
        }
        self._note_moved(dicMoved)
        self._objEngine.save_settings()
        # It is news even for somebody who just asked the website, so it does not count as their own doing.
        with whom.asked_by(""):
            self._tell(dicBefore, dicMoved)

    def _note_moved(self, dicMoved: dict[str, str]) -> None:
        """Remembers what needs a commercial license from now on, so that its place says so until somebody closes that."""
        objRemote = self._objEngine.settings.objRemote
        setNew = {strName for strName, strNow in dicMoved.items() if strNow == _LICENSE}
        if account.activated(self._objEngine):
            setNew = set()
        dicNow = self._state()
        objRemote.lstMoved = [
            strName
            for strName in free.FREE
            if strName in setNew or (strName in objRemote.lstMoved and dicNow[strName] == _LICENSE)
        ]

    def _state(self) -> dict[str, str]:
        """How each part stands for everybody: free, only with a license, or disabled."""
        setDisabled = free.disabled(self._objEngine)
        return {
            strName: _DISABLED if strName in setDisabled else _FREE if free.is_free(self._objEngine, strName) else _LICENSE
            for strName in free.FREE
        }

    def _used(self) -> set[str]:
        """The parts that are turned on here, and the pages, which have no switch of their own."""
        dicOn = self._objEngine.settings.dicFeatures
        return {
            strName
            for strName in free.FREE
            if dicOn.get(strName.partition(".")[2]) or not strName.startswith(("part.", "business."))
        }

    def _tell(self, dicBefore: dict[str, str], dicMoved: dict[str, str]) -> None:
        """Announces every change. Parts that changed the same way for the same reason share one message."""
        blnActive = account.activated(self._objEngine)
        dicSame: dict[tuple[str, str], list[str]] = {}
        for strName, strNow in dicMoved.items():
            strTitle = "Works again" if strNow == _FREE and dicBefore[strName] == _DISABLED else _TITLES[strNow]
            dicSame.setdefault((strTitle, free.why(self._objEngine, strName)), []).append(free.FREE[strName])
        # The bad news come last, because the window shows the last one the longest.
        for (strTitle, strWhy), lstParts in sorted(dicSame.items(), key=lambda varOne: varOne[0][0] in _BAD):
            strMore = "Your license covers it." if strTitle == _TITLES[_LICENSE] and blnActive else ""
            enmLevel = Level.WARNING if strTitle in _BAD and not strMore else Level.GOOD
            strDetail = " ".join(strPart for strPart in (f"{', '.join(lstParts)}.", strWhy, strMore) if strPart)
            self._objEngine.announce_event(Kind.NOTE, strTitle, strDetail, enmLevel)
