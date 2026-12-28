"""The code that links two managers, and the proof that they really talk to each other.

A certificate that the app made itself proves nothing to somebody who sees it for the first time. So both sides
calculate with a secret that only they know, together with the certificate each of them sees. Somebody in between would
have to show another certificate, and then the results differ. The secret itself is only sent after that.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

START = "palworld-link."
SCHEME = "Link"  # The word before the key in a request.
_PLAIN_ID = re.compile(r"[0-9a-f]{16}")
_PLAIN_SECRET = re.compile(r"[A-Za-z0-9_-]{20,80}")


class LinkError(RuntimeError):
    """Something about a linked server that did not work, in words for the user."""


@dataclass(frozen=True, slots=True)
class LinkCode:
    """What one manager gives the other to begin with. It works once, and only for a few minutes."""

    strId: str
    strSecret: str
    tupAddresses: tuple[str, ...]

    def __str__(self) -> str:
        """One line that can be copied."""
        strInside = json.dumps([self.strId, self.strSecret, *self.tupAddresses], separators=(",", ":"))
        return START + base64.urlsafe_b64encode(strInside.encode()).decode().rstrip("=")


def read_code(strTyped: str) -> LinkCode:
    """Reads a pasted code. Spaces and line breaks that slipped in do no harm."""
    strPlain = "".join(strTyped.split())
    intAt = strPlain.find(START)
    excCause: Exception | None = None
    if intAt >= 0:
        strInside = strPlain[intAt + len(START) :]
        try:
            varInside = json.loads(base64.urlsafe_b64decode(strInside + "=" * (-len(strInside) % 4)))
            strId, strSecret, *lstAddresses = varInside
            if _PLAIN_ID.fullmatch(strId) and _PLAIN_SECRET.fullmatch(strSecret):
                return LinkCode(strId, strSecret, tuple(tidy_address(strOne) for strOne in lstAddresses[:6]))
        except (ValueError, TypeError, binascii.Error, LinkError) as excError:
            excCause = excError
    raise LinkError("That is not a complete link code. Copy all of it, from the first letter to the last.") from excCause


def tidy_address(strTyped: str) -> str:
    """The address of a control panel without anything behind it. Raises LinkError when it is none."""
    strPlain = strTyped.strip()
    strPlain = (strPlain if "://" in strPlain else f"https://{strPlain}").rstrip("/")
    try:
        objParts = urlsplit(strPlain)
        intPort = objParts.port
    except ValueError as excError:
        raise LinkError("An address looks like https://192.168.1.20:8480.") from excError
    if objParts.scheme not in ("https", "http") or not objParts.hostname or objParts.username or objParts.path:
        raise LinkError("An address looks like https://192.168.1.20:8480.")
    strHost = f"[{objParts.hostname}]" if ":" in objParts.hostname else objParts.hostname
    return f"{objParts.scheme}://{strHost}{f':{intPort}' if intPort else ''}"


def mark(strSecret: str) -> str:
    """What is kept of a secret on the side that only has to recognize it."""
    return hashlib.sha256(strSecret.encode()).hexdigest()


def proof(strMark: str, strNonce: str, strSeal: str) -> str:
    """Shows that somebody knows the secret behind a mark and sees this certificate."""
    return hmac.new(strMark.encode(), f"{strNonce}|{strSeal}".encode(), hashlib.sha256).hexdigest()


def key_line(strId: str, strSecret: str) -> str:
    """The header that opens a site to a linked manager."""
    return f"{SCHEME} {strId}.{strSecret}"


def read_key_line(strHeader: str) -> tuple[str, str]:
    """The other direction. Two empty words when it is something else."""
    strWord, _, strRest = strHeader.partition(" ")
    strId, _, strSecret = strRest.strip().partition(".")
    if strWord != SCHEME or not _PLAIN_ID.fullmatch(strId) or not _PLAIN_SECRET.fullmatch(strSecret):
        return "", ""
    return strId, strSecret
