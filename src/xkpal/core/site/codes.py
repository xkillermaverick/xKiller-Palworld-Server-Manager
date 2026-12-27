"""Two-step codes: the six digits that an authenticator app shows, and a set of spare ones (RFC 6238)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from collections.abc import Sequence
from urllib.parse import quote, urlencode

STEP = 30
DIGITS = 6
SPARES = 8
# Letters and digits that nobody mistakes for one another.
_PLAIN = "abcdefghjkmnpqrstuvwxyz23456789"


def new_key() -> str:
    """A new key to put in an authenticator app."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def code_at(strKey: str, intStep: int) -> str:
    """The code for one stretch of thirty seconds."""
    bytHash = hmac.new(base64.b32decode(strKey), struct.pack(">Q", intStep), hashlib.sha1).digest()
    intFrom = bytHash[-1] & 15
    intNumber = struct.unpack(">I", bytHash[intFrom : intFrom + 4])[0] & 0x7FFFFFFF
    return str(intNumber % 10**DIGITS).zfill(DIGITS)


def fits(strKey: str, strTyped: str, intLast: int = 0, dblNow: float | None = None) -> int:
    """The stretch of time a typed code belongs to, or 0 when it is wrong.

    A clock may be half a minute off. A code that was used is not taken again, so ``intLast`` is the last one used.
    """
    strPlain = "".join(strTyped.split())
    if len(strPlain) != DIGITS or not strPlain.isascii() or not strPlain.isdigit():
        return 0
    intNow = int((time.time() if dblNow is None else dblNow) // STEP)
    for intStep in (intNow, intNow - 1, intNow + 1):
        if hmac.compare_digest(code_at(strKey, intStep), strPlain) and intStep > intLast:
            return intStep
    return 0


def address(strKey: str, strName: str, strSite: str) -> str:
    """What an authenticator app reads from the square picture, or opens on a phone."""
    strLabel = quote(f"{strSite}:{strName}", safe="")
    return f"otpauth://totp/{strLabel}?{urlencode({'secret': strKey, 'issuer': strSite}, quote_via=quote)}"


def square(strAddress: str) -> str:
    """The square picture a phone scans, as an address a page can show. Without the drawing part there is only the key."""
    try:
        import segno
    except ImportError:
        return ""
    return segno.make(strAddress, error="m").svg_data_uri(border=1, dark="#1d1d1f")


def new_spares() -> list[str]:
    """Codes for the day the phone is lost. Each one works once."""
    return ["-".join("".join(secrets.choice(_PLAIN) for _ in range(5)) for _ in range(2)) for _ in range(SPARES)]


def mark(strSecret: str) -> str:
    """What is kept of a long random secret. The secret itself cannot be worked out from it."""
    return hashlib.sha256(strSecret.encode("utf-8")).hexdigest()


def used_spare(lstMarks: Sequence[str], strTyped: str) -> str:
    """The mark of the spare code that was typed, or nothing."""
    strMark = mark("-".join(strTyped.strip().lower().split()))
    return next((strOne for strOne in lstMarks if hmac.compare_digest(strOne, strMark)), "")
