"""Signed messages from a shop: who sent one, and that nobody changed it or sends it a second time.

The way is the one Stripe uses: a time and the text of the message are signed together with a secret that both sides know.
The secret itself is never sent, so nobody can learn it on the way.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

HEADER = "X-Palworld-Signature"
STRIPE_HEADER = "Stripe-Signature"
FRESH = 300.0  # Seconds a message counts. The clocks of two computers are never quite the same.
BEGINNING = "pws_"
_SECRET = re.compile(r"[\x21-\x7e]{16,200}")


class NotSigned(ValueError):
    """A message that does not come from the shop."""


def new_secret() -> str:
    """A secret for a shop. The beginning says what it is for, for whoever finds it somewhere later."""
    return BEGINNING + secrets.token_urlsafe(32)


def fits(strSecret: str) -> bool:
    """Says if this can be a secret at all."""
    return _SECRET.fullmatch(strSecret) is not None


def sign(strSecret: str, bytBody: bytes, dblNow: float | None = None) -> str:
    """Signs a message. Tests and examples use this. A shop does the same in its own language."""
    strTime = str(int(time.time() if dblNow is None else dblNow))
    return f"t={strTime},v1={_seal(strSecret, strTime, bytBody)}"


def _seal(strSecret: str, strTime: str, bytBody: bytes) -> str:
    """The signature of a message at a time."""
    return hmac.new(strSecret.encode(), strTime.encode() + b"." + bytBody, hashlib.sha256).hexdigest()


class Checker:
    """Checks signatures, and remembers those of the last minutes."""

    def __init__(self) -> None:
        """Nothing has arrived yet."""
        self._dicSeen: dict[str, float] = {}

    def check(self, strSecret: str, strHeader: str, bytBody: bytes, *, blnOnce: bool = True) -> None:
        """Stops here when a message is not signed with the secret, too old, or was here before.

        Stripe sends the same event again when it got no answer, and signs it anew. Its events may come twice.
        """
        strTime, lstSeals = "", []
        for strPart in strHeader[:4000].split(","):
            strName, _strEquals, strValue = strPart.strip().partition("=")
            if strName == "t":
                strTime = strValue
            elif strName == "v1":
                lstSeals.append(strValue)
        if not (strTime.isascii() and strTime.isdigit() and len(strTime) < 12) or not fits(strSecret):
            raise NotSigned("The signature is missing.")
        strRight = _seal(strSecret, strTime, bytBody)
        # Every one is compared, so the time this takes says nothing about how close somebody is.
        lstSame = [hmac.compare_digest(strRight.encode(), strOne.encode()) for strOne in lstSeals[:10]]
        if not any(lstSame):
            raise NotSigned("The signature is wrong.")
        dblNow = time.time()
        if abs(dblNow - int(strTime)) > FRESH:
            raise NotSigned("The message is too old, or a clock is wrong.")
        self._dicSeen = {strSeal: dblAt for strSeal, dblAt in self._dicSeen.items() if dblNow - dblAt < FRESH * 2}
        if blnOnce and strRight in self._dicSeen:
            raise NotSigned("This message was here before.")
        self._dicSeen[strRight] = dblNow
