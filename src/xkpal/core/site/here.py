"""The way in for whoever sits at this computer.

The app opens the browser with a key that works once and for a minute. The sign-in it gives is only good on this computer
and only until the app closes, so nothing about it is written down.
"""

from __future__ import annotations

import hmac
import math
import secrets
import threading
import time

from . import codes
from .people import Member, SiteError, Visit

LASTS = 60.0
MOST = 20  # Browsers that can be open at once.
ID = "here"


class Here:
    """The key that waits for the browser, and the browsers that used one."""

    def __init__(self) -> None:
        """No key was made yet."""
        # The app belongs to whoever sits here, so the browser it opens may do the same as the app.
        self.objMember = Member(ID, "This computer", "owner")
        self._strMark = ""
        self._dblEnds = 0.0
        self._dicVisits: dict[str, Visit] = {}
        self._lckGuard = threading.Lock()

    def key(self) -> str:
        """A new key. The one before it stops working."""
        strKey = secrets.token_urlsafe(32)
        with self._lckGuard:
            self._strMark, self._dblEnds = codes.mark(strKey), time.time() + LASTS
        return strKey

    def sign_in(self, strKey: str, strBrowser: str, strAddress: str) -> str:
        """Takes the key for good. Gives the secret for the cookie."""
        strSecret, dblNow = secrets.token_urlsafe(32), time.time()
        with self._lckGuard:
            blnRight = bool(self._strMark) and hmac.compare_digest(self._strMark, codes.mark(strKey))
            if not blnRight or dblNow > self._dblEnds:
                raise SiteError("This link was used. Open it from the app again.")
            self._strMark = ""
            strMark = codes.mark(strSecret)
            # Nobody typed a password, and the one who sits at the app needs none for anything.
            self._dicVisits[strMark] = Visit(strMark, ID, strBrowser, strAddress, dblNow, dblNow, math.inf)
            for strOld in list(self._dicVisits)[:-MOST]:
                del self._dicVisits[strOld]
        return strSecret

    def visit(self, strSecret: str) -> Visit | None:
        """The sign-in this secret belongs to."""
        with self._lckGuard:
            objVisit = self._dicVisits.get(codes.mark(strSecret)) if strSecret else None
        if objVisit is not None:
            objVisit.dblSeen = time.time()
        return objVisit

    def sign_out(self, strMark: str) -> None:
        """Ends one sign-in."""
        with self._lckGuard:
            self._dicVisits.pop(strMark, None)
