"""Asks the router which address it got from the internet provider, to notice when nobody can reach it.

Many providers let customers share one address. A port that is opened in the router then leads nowhere, and nothing says
so. Routers with UPnP tell their address without a password. Nothing in the router is changed.
"""

from __future__ import annotations

import contextlib
import html
import http.client
import ipaddress
import re
import socket
import time
from enum import Enum
from urllib.parse import urlsplit

from . import addresses

EVERYBODY = ("239.255.255.250", 1900)  # Where every UPnP device of a home network listens.
SHARED = ipaddress.ip_network("100.64.0.0/10")  # Set aside for providers whose customers share an address.
_LARGEST = 256 * 1024
_ASK = (
    b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\n'
    b"ST: urn:schemas-upnp-org:device:InternetGatewayDevice:%d\r\n\r\n"
)
_SERVICE = re.compile(r"<service>(.*?)</service>", re.DOTALL | re.IGNORECASE)
_KIND = re.compile(
    r"<serviceType>\s*(urn:schemas-upnp-org:service:WAN(?:IP|PPP)Connection:\d)\s*</serviceType>", re.IGNORECASE
)
_CONTROL = re.compile(r"<controlURL>\s*(\S+?)\s*</controlURL>", re.IGNORECASE)
_OUTSIDE = re.compile(r"<NewExternalIPAddress>\s*([\d.]+)\s*</NewExternalIPAddress>", re.IGNORECASE)


class Why(Enum):
    """Why nobody can reach the address."""

    NOTHING = ""
    SHARED = "shared"
    BEHIND = "behind"


def why(strRouter: str) -> Why:
    """What the address of the router means. Without one nothing is claimed."""
    try:
        objAddress = ipaddress.IPv4Address(strRouter)
    except ValueError:
        return Why.NOTHING
    if objAddress in SHARED:
        return Why.SHARED
    return Why.BEHIND if any(objAddress in objHome for objHome in _HOMES) else Why.NOTHING


# The three ranges of home networks. Python counts more as private, such as 0.0.0.0 of a router without a connection.
_HOMES = tuple(ipaddress.ip_network(strOne) for strOne in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def outside(tupWhere: tuple[str, int] = EVERYBODY, dblSeconds: float = 3) -> str:
    """The address the router got, or nothing when no router says it in time."""
    dblEnd = time.monotonic() + dblSeconds
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckAsk, contextlib.suppress(OSError):
        if tupWhere == EVERYBODY:
            # A computer can have several networks. The question goes out where the internet is.
            sckAsk.bind((addresses.home(), 0))
        for intNumber in (1, 2):
            sckAsk.sendto(_ASK % intNumber, tupWhere)
        while (dblLeft := dblEnd - time.monotonic()) > 0:
            sckAsk.settimeout(dblLeft)
            bytSaid, (strWho, _intPort) = sckAsk.recvfrom(4096)
            if strFound := _ask(strWho, bytSaid.decode("latin-1")):
                return strFound
    return ""


def _ask(strWho: str, strSaid: str) -> str:
    """Asks one device that answered. It may only point to itself, so nobody can send this app anywhere else."""
    objFound = re.search(r"^location:\s*(\S+)", strSaid, re.IGNORECASE | re.MULTILINE)
    if objFound is None or not ipaddress.ip_address(strWho).is_private:
        return ""
    objPlace = urlsplit(objFound[1])
    if objPlace.scheme != "http" or objPlace.hostname != strWho:
        return ""
    with contextlib.suppress(OSError, http.client.HTTPException, ValueError):
        strList = _talk(strWho, objPlace.port or 80, objPlace.path or "/")
        for objService in _SERVICE.finditer(strList):
            objKind, objControl = _KIND.search(objService[1]), _CONTROL.search(objService[1])
            if objKind is None or objControl is None:
                continue
            objWay = urlsplit(html.unescape(objControl[1]))
            strWay = f"/{objWay.path.lstrip('/')}" + (f"?{objWay.query}" if objWay.query else "")
            if objAddress := _OUTSIDE.search(_talk(strWho, objPlace.port or 80, strWay, objKind[1])):
                return objAddress[1]
    return ""


def _talk(strWho: str, intPort: int, strWay: str, strKind: str = "") -> str:
    """Reads a page of the router, or asks one of its services for the address. It never follows to another place."""
    objLink = http.client.HTTPConnection(strWho, intPort, timeout=3)
    try:
        if strKind:
            strBody = (
                '<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:GetExternalIPAddress xmlns:u="{strKind}"/></s:Body></s:Envelope>'
            )
            dicHeaders = {"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{strKind}#GetExternalIPAddress"'}
            objLink.request("POST", strWay, strBody, dicHeaders)
        else:
            objLink.request("GET", strWay)
        objAnswer = objLink.getresponse()
        return objAnswer.read(_LARGEST).decode("utf-8", "replace") if objAnswer.status == 200 else ""
    finally:
        objLink.close()
