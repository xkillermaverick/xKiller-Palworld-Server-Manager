"""Finds out why the website does not answer: because it is away, or because this computer keeps it away.

From one place nobody can tell the two apart. So GitHub looks at the website every two hours, from outside, and writes
down what it saw (``.github/workflows/outside.yml`` and ``tools/outside.py``). The app reads that small file only when the
website did not answer here.

- It was away for GitHub too, or nobody knows, for example without the internet: nothing happens. Everything that is
  free stays free, however long it takes.
- It answered GitHub, and this computer, its DNS or its firewall lets nobody through: ``usage.py`` counts the days.

The file also has the website's switches with their signature. So a feature that damages saves is disabled here as well.
"""

from __future__ import annotations

import logging
import os
import socket
import ssl
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .. import REPOSITORY, services
from . import proof
from .download import DownloadError, fetch_json
from .layout import WINDOWS
from .proof import Signed

logApp = logging.getLogger(__name__)

PLACE = f"https://raw.githubusercontent.com/{REPOSITORY}/outside/website.json"
_FRESH = 7 * 3600  # GitHub looks every two hours, and sometimes is late.

HOSTS, DNS, OTHER, WALL = "hosts", "dns", "other", "wall"
# What keeps the website away, and what helps.
WHY = {
    HOSTS: "The hosts file of this computer blocks it. Remove the line with xkillerclan.com.",
    DNS: "Its name is not found here. Allow it in your ad blocker, DNS filter or router.",
    OTHER: "Something else answers in its place. Look at your antivirus, proxy or VPN.",
    WALL: "The connection is blocked. Allow it in your firewall, antivirus or VPN.",
}


@dataclass(frozen=True, slots=True)
class Seen:
    """What GitHub saw when it looked last."""

    blnUp: bool
    objSigned: Signed | None = None


def ask() -> Seen | None:
    """Reads what GitHub saw. None when that is not known, or too long ago to say anything about now."""
    try:
        varSaid = fetch_json(PLACE, intLimit=512 * 1024, dblTimeout=10)
    except DownloadError as excError:
        logApp.info("Nobody can say if the website works: %s", excError)
        return None
    varLooked = varSaid.get("looked") if isinstance(varSaid, dict) else None
    if not isinstance(varLooked, int) or isinstance(varLooked, bool) or abs(time.time() - varLooked) > _FRESH:
        return None
    if varSaid.get("up") is not True:
        return Seen(blnUp=False)
    try:
        return Seen(blnUp=True, objSigned=proof.read(services.SETTINGS, varSaid.get("settings")))
    except proof.NotOurs:
        return None


def host() -> str:
    """The name of the website."""
    return urlsplit(services.WEBSITE).hostname or ""


def _hosts_file() -> Path:
    """The file in which a computer can lead a name to another place."""
    return (
        Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/drivers/etc/hosts" if WINDOWS else Path("/etc/hosts")
    )


def in_hosts() -> bool:
    """Says if the website stands in the hosts file."""
    try:
        with _hosts_file().open(encoding="utf-8", errors="replace") as filHosts:
            strText = filHosts.read(8 * 1024 * 1024)
    except OSError:
        return False
    return any(host() in strLine.partition("#")[0].lower().split()[1:] for strLine in strText.splitlines())


def reason(excError: Exception) -> str:
    """What in the way of the website is, from how the question failed. Empty when the website itself said no.

    Its certificate is checked before anything else, so an error it answers with really comes from there.
    """
    excCause = excError.__cause__
    if not isinstance(excError, proof.NotOurs) and (excCause is None or hasattr(excCause, "code")):
        return ""
    if in_hosts():
        return HOSTS
    if isinstance(excError, proof.NotOurs):
        return OTHER
    varWhy = getattr(excCause, "reason", excCause)
    if isinstance(varWhy, socket.gaierror):
        return DNS
    if isinstance(varWhy, ssl.SSLError):
        return OTHER
    return (DNS if _leads_nowhere() else WALL) if isinstance(varWhy, OSError) else ""


def _leads_nowhere() -> bool:
    """Says if the name leads to 0.0.0.0 or back to this computer, which is what ad blockers answer."""
    try:
        setPlaces = {str(tupOne[4][0]) for tupOne in socket.getaddrinfo(host(), 443, type=socket.SOCK_STREAM)}
    except OSError:
        return True
    return all(strPlace.startswith(("0.", "127.")) or strPlace in ("::", "::1") for strPlace in setPlaces)
