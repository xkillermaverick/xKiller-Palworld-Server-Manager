"""Asks the website once a day about the logo and its switches, and about a sign-in or a key that has a limit.

Offline mode closes the website for the whole app. A sign-in or a key that counts for good is only asked about when the
app looks for updates, which parts/updater.py does.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from .. import services
from . import account, download, logo
from .download import DownloadError, fetch_json

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

DAY, HOUR = 86400, 3600


class Website:
    """Looks when the app starts and then once a day. It asks nothing when nobody uses anything of the website."""

    def __init__(self, objEngine: Engine) -> None:
        """Waits for the first turn."""
        self._objEngine = objEngine
        self._dblNext = 0.0
        self._blnActive = account.activated(objEngine)
        self.apply()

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
        if dblNow < self._dblNext or self.offline or not (self._wants_settings or account.needs_website(self._objEngine)):
            return
        self._dblNext = dblNow + DAY
        self._objEngine.background(self._look, "website")

    @property
    def _wants_settings(self) -> bool:
        """The logo and the switches matter only when one of these is on."""
        dicFeatures = self._objEngine.settings.dicFeatures
        return any(dicFeatures.get(strName) for strName in ("app_updates", "discord_bot", "notifications"))

    def _look(self) -> None:
        """Asks everything once. No answer means another try in an hour."""
        blnAnswered = account.look(self._objEngine, blnAll=False)
        if self._wants_settings:
            blnAnswered = self._ask_settings() and blnAnswered
        if not blnAnswered:
            self._dblNext -= DAY - HOUR

    def _ask_settings(self) -> bool:
        """Takes over the switches and the logo. False when the website did not answer."""
        try:
            varAnswer = fetch_json(services.SETTINGS, intLimit=256 * 1024, dblTimeout=10)
        except DownloadError as excError:
            logApp.info("The website did not answer: %s", excError)
            return False
        if not isinstance(varAnswer, dict):
            return False
        self._take_switches(varAnswer.get("free"))
        try:
            if "logo" in varAnswer and logo.refresh(varAnswer["logo"], self._objEngine.objPaths.pthRoot):
                self._objEngine.objBus.publish(logo.LogoChanged())
        except (DownloadError, OSError) as excError:
            logApp.info("The logo was not changed: %s", excError)
        return True

    def _take_switches(self, varFree: Any) -> None:
        """Keeps the switches this app knows. A name it does not know is left out, and a missing one is on."""
        if not isinstance(varFree, dict):
            return
        dicFree = {strName: varFree[strName] for strName in account.FREE if isinstance(varFree.get(strName), bool)}
        if dicFree != self._objEngine.settings.objRemote.dicFree:
            self._objEngine.settings.objRemote.dicFree = dicFree
            self._objEngine.save_settings()
