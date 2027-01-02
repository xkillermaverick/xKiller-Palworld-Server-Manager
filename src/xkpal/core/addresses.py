"""The addresses players use to join."""

from __future__ import annotations

import ipaddress
import socket
import time
import urllib.request

LOOKUP = "https://ipv4.icanhazip.com"
KEPT = 15.0  # Seconds that the address on the home network is remembered.

_lstHome: list[tuple[float, str]] = []
_lstOut: list[tuple[float, str]] = []
_AN_HOUR = 3600.0


def home() -> str:
    """This PC's address on the home network, or nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckProbe:
        try:
            # Nothing is sent. This only asks the system which of its addresses faces the network.
            sckProbe.connect(("192.0.2.1", 9))
            return str(sckProbe.getsockname()[0])
        except OSError:
            return ""


def home_lately() -> str:
    """The same, a few seconds old at most. The site asks for it with every request."""
    dblNow = time.monotonic()
    if not _lstHome or dblNow - _lstHome[0][0] > KEPT:
        _lstHome[:] = [(dblNow, home())]
    return _lstHome[0][1]


def internet_lately() -> str:
    """The same as ``internet``, an hour old at most, and nothing when the page does not answer."""
    dblNow = time.monotonic()
    if not _lstOut or dblNow - _lstOut[0][0] > _AN_HOUR:
        try:
            _lstOut[:] = [(dblNow, internet())]
        except (OSError, ValueError):
            _lstOut[:] = [(dblNow, _lstOut[0][1] if _lstOut else "")]
    return _lstOut[0][1]


def internet() -> str:
    """The address the rest of the internet sees. Asks Cloudflare's lookup page, and only when told to."""
    with urllib.request.urlopen(LOOKUP, timeout=10) as objAnswer:
        return str(ipaddress.IPv4Address(objAnswer.read(64).decode("ascii", "replace").strip()))
