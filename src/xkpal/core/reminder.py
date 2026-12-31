"""Reminds a business that uses this app without a commercial license.

The first time only the owner reads it, in the window and on the control panel. It comes back after 30 days, then after
20, after 10, and from then on every day, and players in the game and visitors of the website read it as well. From the
second time on the owner of xkillerclan.com can see this install too. When five daily ones in a row were only closed, he
is asked to block it. A product key ends all of it at once, and so does a false alarm, which ``usage.py`` takes.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from . import commercial
from .events import Kind

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

WORDS = "xKiller Palworld Server Manager is not intended for commercial use without activation."
DAY = commercial.DAY
_GAPS = (30, 20, 10, 1)  # Days until the next time. The last one repeats.
IGNORED = 5  # So many daily ones in a row are closed before the website is asked to block this install.
_LOOK = 60


class Reminder:
    """Knows if there is something to remind of, and says it in the game."""

    def __init__(self, objEngine: Engine) -> None:
        """Begins with the first turn of the engine."""
        self._objEngine = objEngine
        self._dblNext = 0.0

    @property
    def options(self):
        """What was answered, and when somebody was reminded."""
        return self._objEngine.settings.objUse

    @property
    def needed(self) -> bool:
        """Says if this looks like a business without a license, or if the website's owner calls it one."""
        objUsage = self._objEngine.objUsage
        return objUsage.judged or bool(objUsage.signs)

    @property
    def reported(self) -> bool:
        """Says if the website hears of it. It does from the second time on, so nobody is reported by surprise."""
        return self._objEngine.objUsage.activation and self.needed and self.options.intReminders > 1

    @property
    def ignored(self) -> bool:
        """Says if the daily reminders were closed again and again."""
        return self.needed and self.options.intClosed >= IGNORED

    @property
    def public(self) -> bool:
        """Says if visitors read it now. They do for a day each time, except for the first."""
        return self.needed and self.options.intReminders > 1 and abs(time.time() - self.options.dblReminded) < DAY

    @property
    def notice(self) -> str:
        """What the owner has to read now. The end of the time for customers comes first, because it says more."""
        objUsage = self._objEngine.objUsage
        if not self.needed or not self.options.blnOwnerReads or self._objEngine.objLicense.notice or objUsage.blocked:
            return ""
        strWhy = "xKillerMaverick looked at your report. This is commercial use."
        lstWords = [strWhy if objUsage.judged else objUsage.signs[0].strReason, WORDS]
        if self.reported:
            lstWords.append("Without a license, this install can be blocked.")
        return " ".join(lstWords)

    @property
    def _daily(self) -> bool:
        """Says if the one that is shown now is one of those that come every day."""
        return self.options.intReminders > len(_GAPS)

    def read(self) -> None:
        """The owner closed it."""
        if not self.options.blnOwnerReads:
            return
        self.options.blnOwnerReads = False
        if self._daily:
            self.options.intClosed += 1
        self._objEngine.save_settings()
        if self.options.intClosed == IGNORED:
            self._objEngine.objWebsite.ask_soon()

    def hurry(self) -> None:
        """The next one comes now, because the website's owner said that this is a business."""
        self.options.dblReminded = 0.0
        self._dblNext = 0.0

    def tick(self, dblNow: float) -> None:
        """Looks once a minute."""
        if dblNow < self._dblNext:
            return
        self._dblNext = dblNow + _LOOK
        self._count(dblNow)
        objNow = self._objEngine.objSnapshot
        if objNow.running and objNow.objMetrics and objNow.objMetrics.intPlayers and self.options.blnPlayersRead:
            self._objEngine.background(self._say, "reminder")

    def _count(self, dblNow: float) -> None:
        """Begins the next reminder when its day has come, and forgets all of them once nobody needs them any more."""
        objOptions = self.options
        if not self.needed:
            self._rest()
            return
        # A clock that was turned back does not make it wait for years.
        dblGap = _GAPS[min(max(objOptions.intReminders, 1), len(_GAPS)) - 1] * DAY
        if objOptions.intReminders and abs(dblNow - objOptions.dblReminded) < dblGap:
            return
        if objOptions.blnOwnerReads:
            # Nobody saw the last one, so nobody ignored it either.
            objOptions.intClosed = 0
        objOptions.intReminders += 1
        objOptions.dblReminded = dblNow
        objOptions.blnOwnerReads, objOptions.blnPlayersRead = True, objOptions.intReminders > 1
        self._objEngine.save_settings()
        if objOptions.intReminders == 2:
            self._objEngine.objWebsite.ask_soon()

    def _rest(self) -> None:
        """There is nothing to remind of. Only a license or a false alarm starts the count again, not a sign that is gone."""
        objOptions = self.options
        blnOver = commercial.licensed(self._objEngine) or bool(objOptions.lstCleared)
        if not blnOver and not self._objEngine.objUsage.blnLooked:
            return
        if objOptions.blnOwnerReads or objOptions.blnPlayersRead or (blnOver and objOptions.intReminders):
            objOptions.blnOwnerReads = objOptions.blnPlayersRead = False
            if blnOver:
                objOptions.intReminders, objOptions.dblReminded, objOptions.intClosed = 0, 0.0, 0
            self._objEngine.save_settings()

    def _say(self) -> None:
        """Writes it to everybody in the game, once for each time."""
        try:
            self._objEngine.say(self._objEngine.told(WORDS))
        except (RuntimeError, OSError) as excError:
            logApp.info("The reminder was not sent: %s", excError)
            return
        self.options.blnPlayersRead = False
        self._objEngine.announce_event(Kind.NOTE, "Commercial license", "Players were reminded that one is missing.")
        self._objEngine.save_settings()
