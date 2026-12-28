"""Asks the website at each start and once a day: about its switches and the logo, a sign-in or a key.

One of the switches is activation. Only when it is on, the app also asks if this install may go on, and sends its ID.
Every answer has to be signed by the website, which ``proof.py`` checks. Offline mode closes the website for the whole app, and with a license there is no question about the install. A sign-in
or a key that counts for good is only asked about when the app looks for updates, which parts/updater.py does.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from .. import services
from . import account, commercial, download, free, logo, ownfiles, proof
from .download import DownloadError, fetch_json
from .events import Kind, Level
from .proof import Signed

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

DAY, HOUR = 86400, 3600
AWAY = "The website is not answering."
_PATIENCE = 5  # Seconds the app waits for the first answer before it looks after anything.


class Website:
    """Looks when the app starts, once a day, and whenever somebody wants to know."""

    def __init__(self, objEngine: Engine) -> None:
        """Waits for the first turn."""
        self._objEngine = objEngine
        self._dblNext = 0.0
        # The first question is over, with or without an answer.
        self.blnAsked = False
        # The logo and the switches were asked about since something that uses them is on.
        self._blnKnown = False
        # Why the last question had no answer that counts.
        self.strProblem = ""
        self._prove()
        self._blnActive = account.activated(objEngine)
        # If this copy is as it was published. Known after the first look.
        self.objOwn = ownfiles.Look()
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
            return
        objRemote.dicFree = self._switches(objSigned)
        objRemote.blnActivation = objSigned.dicSaid.get("activation") is True

    @property
    def offline(self) -> bool:
        """The user does not want the website to be contacted."""
        return self._objEngine.settings.objRemote.blnOffline

    def apply(self) -> None:
        """Opens or closes the website for the whole app, as the user chose."""
        strHost = urlsplit(services.WEBSITE).hostname or ""
        blnWas = strHost in download.setClosed
        if self.offline:
            download.setClosed.add(strHost)
        elif blnWas:
            download.setClosed.discard(strHost)
            self._dblNext = 0.0

    def tick(self, dblNow: float) -> None:
        """Asks when it is time for it, and notices when a license runs out or counts again."""
        if (blnActive := account.activated(self._objEngine)) != self._blnActive:
            self._blnActive = blnActive
            self._objEngine.save_settings()
        blnNew = self._wants_settings and not self._blnKnown
        if (dblNow < self._dblNext and not blnNew) or self.offline or not self._wanted:
            return
        self._blnKnown = self._wants_settings
        # A block can be taken back, so a blocked install asks more often.
        self._dblNext = dblNow + (HOUR if self._objEngine.objUsage.blocked else DAY)
        self._objEngine.background(self._look, "website")

    def first(self) -> None:
        """Asks before this app starts or changes anything by itself. A website that is slow or away does not hold it up."""
        if not self.offline and not commercial.licensed(self._objEngine):
            self._dblNext, self._blnKnown = time.time() + DAY, self._wants_settings
            self._objEngine.background(self._look, "website").join(_PATIENCE)
        self.blnAsked = True

    def ask_soon(self) -> None:
        """There is something to tell the website, so it is asked with the next turn."""
        self._dblNext = 0.0

    def ask_now(self) -> bool:
        """Asks everything at once, because somebody wants to know. False when the website was not reached."""
        self.apply()
        if self.offline:
            self.strProblem = "Offline mode is on."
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
        """The logo and the switches matter only when one of these is on."""
        dicFeatures = self._objEngine.settings.dicFeatures
        return any(dicFeatures.get(strName) for strName in ("app_updates", "discord_bot", "notifications"))

    def _look(self, *, blnAll: bool = False) -> bool:
        """Asks everything once: the switches, the activation and the license. No answer means another try in an hour.

        ``blnAll`` also asks about what counts for good, which is otherwise left alone.
        """
        with self._lckLooking:
            self.objOwn, self.strProblem = ownfiles.look(), ""
            blnLicensed = commercial.licensed(self._objEngine)
            blnAnswered = True
            if blnAll or self._wants_settings or not blnLicensed:
                blnAnswered = self._ask_settings()
            if not blnLicensed and self._objEngine.settings.objRemote.blnActivation:
                blnAnswered = self._objEngine.objUsage.ask() and blnAnswered
            blnAnswered = account.look(self._objEngine, blnAll=blnAll) and blnAnswered
            if not blnAnswered:
                self.strProblem = self.strProblem or AWAY
                self._dblNext = min(self._dblNext, time.time() + HOUR)
            return blnAnswered

    def _ask_settings(self) -> bool:
        """Takes over the switches and the logo. False when the website did not answer."""
        try:
            objSigned = proof.read(services.SETTINGS, fetch_json(services.SETTINGS, intLimit=256 * 1024, dblTimeout=10))
        except DownloadError as excError:
            logApp.info("The website did not answer: %s", excError)
            self.strProblem = AWAY
            return False
        except proof.NotOurs as excError:
            logApp.warning("The switches were not taken over: %s", excError)
            self.strProblem = str(excError)
            return False
        objRemote, varAnswer = self._objEngine.settings.objRemote, objSigned.dicSaid
        if objSigned.dblAt < self._known_at():
            logApp.warning("The website sent older switches than the ones already here, so they were ignored.")
        else:
            objRemote.lstSwitches = [objSigned.strText, objSigned.strSignature]
            self._take_switches(self._switches(objSigned))
            self._take_activation(varAnswer.get("activation") is True)
        try:
            if (
                self._wants_settings
                and "logo" in varAnswer
                and logo.refresh(varAnswer["logo"], self._objEngine.objPaths.pthRoot)
            ):
                self._objEngine.objBus.publish(logo.LogoChanged())
        except (DownloadError, OSError) as excError:
            logApp.info("The logo was not changed: %s", excError)
        return True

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

    @staticmethod
    def _switches(objSigned: Signed) -> dict[str, bool]:
        """The switches this app knows. A name it does not know is left out, and a missing one stays as usual."""
        varFree = objSigned.dicSaid.get("free")
        if not isinstance(varFree, dict):
            return {}
        return {strName: varFree[strName] for strName in free.FREE if isinstance(varFree.get(strName), bool)}

    def _take_switches(self, dicFree: dict[str, bool]) -> None:
        """Keeps them, and says what changed for the person here."""
        objRemote = self._objEngine.settings.objRemote
        if dicFree == objRemote.dicFree:
            return
        lstBefore = self._closed()
        objRemote.dicFree = dicFree
        self._objEngine.save_settings()
        self._tell(lstBefore, self._closed())

    def _closed(self) -> list[str]:
        """The parts that are turned on here, or are pages, and do not work without a license now."""
        dicOn = self._objEngine.settings.dicFeatures
        return [
            strTitle
            for strName, strTitle in free.FREE.items()
            if not account.works(self._objEngine, strName)
            and (not strName.startswith("part.") or dicOn.get(strName.removeprefix("part.")))
            and not strName.startswith("business.")
        ]

    def _tell(self, lstBefore: list[str], lstNow: list[str]) -> None:
        """Puts on record what stopped or came back, so that nobody misses a backup without knowing why."""
        if lstGone := [strTitle for strTitle in lstNow if strTitle not in lstBefore]:
            self._objEngine.announce_event(Kind.NOTE, "No longer free", ", ".join(lstGone), Level.WARNING)
        if lstBack := [strTitle for strTitle in lstBefore if strTitle not in lstNow]:
            self._objEngine.announce_event(Kind.NOTE, "Free again", ", ".join(lstBack), Level.GOOD)
