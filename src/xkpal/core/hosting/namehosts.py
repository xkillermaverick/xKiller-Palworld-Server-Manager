"""The services that keep a name leading to an address that changes, and how each of them wants to be told.

Most follow the old rules of dyn.com, often called "dyndns2". The others have an interface of their own.
"""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from ... import __version__
from ..download import DownloadError, closed
from ..packages import Package

_LARGEST = 1024 * 1024
# No-IP wants to know who asks, and turns away programs that do not say it in this form.
_AGENT = f"xKiller PalworldServerManager/{__version__} support@xkillerclan.com"

FREE, OWN, OTHER = "Free names", "Your own domain", "Others"


class Refused(RuntimeError):
    """The service said no. Asking again without a change would only get the user blocked."""


class Later(RuntimeError):
    """The service has a problem of its own. It wants to be left alone for half an hour."""


@dataclass(frozen=True, slots=True)
class Wish:
    """What the user typed in, and the address the name should lead to."""

    strName: str
    strUser: str
    strKey: str
    strServer: str
    strAddress: str


@dataclass(frozen=True, slots=True)
class NameHost:
    """One service."""

    strId: str
    strName: str
    strGroup: str
    # The page where people make a name or find the key.
    strPage: str
    fncTell: Callable[[NameHost, Wish], None]
    # What the service calls the two things it wants. Without a word, it does not want it.
    strUser: str = "User name"
    strKey: str = "Password"
    # What people should know before they choose it.
    strNote: str = ""
    # Where it is told, for the ones that follow the common rules.
    strServer: str = ""
    # Its own program, and a page for systems whose store does not have it.
    strProgram: str = ""
    strProgramPage: str = ""
    objPackage: Package | None = field(default=None, compare=False)


def _ask(strUrl: str, dicHeaders: dict[str, str] | None = None, varBody: Any = None, strHow: str = "") -> tuple[int, str]:
    """Asks and gives back the number and the words, also when the answer is no: the reason is in the words."""
    if not strUrl.startswith("https://"):
        raise Refused("The address has to start with https, because your password goes along.")
    if strWhy := closed(strUrl):
        raise DownloadError(strWhy)
    dicAll = {"User-Agent": _AGENT, **(dicHeaders or {})}
    bytBody = None
    if varBody is not None:
        bytBody, dicAll["Content-Type"] = json.dumps(varBody).encode(), "application/json"
    objRequest = urllib.request.Request(strUrl, bytBody, dicAll, method=strHow or None)
    try:
        with urllib.request.build_opener(_NoMoving).open(objRequest, timeout=30) as objAnswer:
            return int(objAnswer.status), objAnswer.read(_LARGEST).decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as excError:
        with excError:
            return excError.code, excError.read(_LARGEST).decode("utf-8", "replace").strip()
    except (OSError, ValueError) as excError:
        raise DownloadError(f"Could not reach {urlsplit(strUrl).hostname}. Check the internet connection.") from excError


class _NoMoving(urllib.request.HTTPRedirectHandler):
    """Never follows to another address, because the password would go there too."""

    def redirect_request(self, *_varAny: Any) -> None:
        """Says no."""
        return


def _json(tupAnswer: tuple[int, str]) -> tuple[int, dict[str, Any]]:
    """Reads an answer that should be JSON."""
    try:
        varRaw = json.loads(tupAnswer[1])
    except ValueError:
        varRaw = None
    if tupAnswer[0] >= 500:
        raise Later("It has a problem of its own at the moment.")
    return tupAnswer[0], varRaw if isinstance(varRaw, dict) else {}


# The common rules

_WORDS = {
    "badauth": "It does not know this user name and password.",
    "!yours": "This name belongs to somebody else.",
    "nohost": "There is no such name in your account.",
    "notfqdn": "This is not a complete name.",
    "numhost": "It cannot change this many names at once.",
    "abuse": "It has blocked this name, because it was asked too often. Its website says more.",
    "!donator": "This is not part of your plan there.",
    "badagent": "It does not accept this app at the moment.",
    "good 127.0.0.1": "It ignored the change, because it was asked in a way it does not like.",
}


def _common(objHost: NameHost, objWish: Wish) -> None:
    """Tells a service that follows the rules of dyn.com."""
    strServer = objWish.strServer if not objHost.strServer else objHost.strServer
    strUrl = strServer if "://" in strServer else f"https://{strServer}"
    if not urlsplit(strUrl).path.strip("/") and not objHost.strServer:
        strUrl = f"{strUrl.rstrip('/')}/nic/update"
    # Hurricane Electric wants the name instead of a user.
    strUser = objWish.strUser if objHost.strUser else objWish.strName
    strPair = base64.b64encode(f"{strUser}:{objWish.strKey}".encode()).decode()
    strUrl += ("&" if "?" in strUrl else "?") + urlencode({"hostname": objWish.strName, "myip": objWish.strAddress})
    intCode, strSaid = _ask(strUrl, {"Authorization": f"Basic {strPair}"})
    strLine = (strSaid.splitlines() or [""])[0].strip().lower()
    if re.match(r"(good|nochg)\b", strLine) and not strLine.startswith("good 127.0.0.1"):
        return
    # FreeDNS says it in its own words.
    if strLine.startswith("updated ") or "has not changed" in strLine:
        return
    if strLine.startswith(("911", "dnserr", "servererror")) or intCode >= 500 or intCode == 429:
        raise Later("It has a problem of its own at the moment.")
    for strWord, strWords in _WORDS.items():
        if strLine.startswith(strWord):
            raise Refused(strWords)
    if intCode in (401, 403):
        raise Refused(_WORDS["badauth"])
    raise Refused(f"It said: {strSaid[:120] or intCode}")


# The others


def _duckdns(_objHost: NameHost, objWish: Wish) -> None:
    """DuckDNS only says OK or KO."""
    strName = objWish.strName.removesuffix(".duckdns.org").rpartition(".")[2]
    dicWords = {"domains": strName, "token": objWish.strKey, "ip": objWish.strAddress}
    intCode, strSaid = _ask(f"https://www.duckdns.org/update?{urlencode(dicWords)}")
    if intCode >= 500:
        raise Later("It has a problem of its own at the moment.")
    if not strSaid.startswith("OK"):
        raise Refused("It does not know this name and token together.")


def _dynv6(_objHost: NameHost, objWish: Wish) -> None:
    """Tells dynv6, which answers with whole words."""
    dicWords = {"zone": objWish.strName, "token": objWish.strKey, "ipv4": objWish.strAddress}
    intCode, strSaid = _ask(f"https://dynv6.com/api/update?{urlencode(dicWords)}")
    if intCode >= 500:
        raise Later("It has a problem of its own at the moment.")
    if intCode != 200:
        raise Refused(f"It said: {strSaid[:120] or intCode}")


def _splits(strName: str) -> Iterator[tuple[str, str]]:
    """Every way to split a name into what is in front and the domain, the longest domain first."""
    lstParts = strName.split(".")
    for intAt in range(len(lstParts) - 1):
        yield ".".join(lstParts[:intAt]) or "@", ".".join(lstParts[intAt:])


def _namecheap(_objHost: NameHost, objWish: Wish) -> None:
    """Namecheap wants the domain and what is in front of it apart. Only it knows which domain is the user's."""
    strWhy = ""
    for strFront, strDomain in reversed(list(_splits(objWish.strName))):
        dicWords = {"host": strFront, "domain": strDomain, "password": objWish.strKey, "ip": objWish.strAddress}
        intCode, strSaid = _ask(f"https://dynamicdns.park-your-domain.com/update?{urlencode(dicWords)}")
        if intCode >= 500:
            raise Later("It has a problem of its own at the moment.")
        if "<ErrCount>0</ErrCount>" in strSaid:
            return
        objWhy = re.search(r"<Err1>([^<]*)</Err1>", strSaid)
        strNew = objWhy[1] if objWhy else ""
        # The first try is example.com. The next one is only needed for domains such as example.co.uk.
        strWhy = strWhy or strNew
        if not re.search(r"domain name not (found|active)", strNew, re.IGNORECASE):
            strWhy = strNew or strWhy
            break
    if "password" in strWhy.lower():
        raise Refused("It does not know this password. It is the one under Advanced DNS, not the one you sign in with.")
    raise Refused(f"It said: {strWhy[:120] or 'nothing'}")


def _cloudflare(_objHost: NameHost, objWish: Wish) -> None:
    """Cloudflare: finds the domain, then changes the record or makes it."""
    strTop, dicHeaders = "https://api.cloudflare.com/client/v4/zones", {"Authorization": f"Bearer {objWish.strKey}"}
    for _strFront, strDomain in _splits(objWish.strName):
        intCode, dicSaid = _json(_ask(f"{strTop}?name={strDomain}", dicHeaders))
        if intCode in (400, 401, 403):
            raise Refused("It does not accept this token. It needs the right to edit DNS for your domain.")
        if lstZones := dicSaid.get("result") or []:
            break
    else:
        raise Refused("This token does not lead to a domain with this name.")
    strRecords = f"{strTop}/{lstZones[0]['id']}/dns_records"
    _intCode, dicSaid = _json(_ask(f"{strRecords}?type=A&name={objWish.strName}", dicHeaders))
    lstRecords = dicSaid.get("result") or []
    if lstRecords and lstRecords[0].get("content") == objWish.strAddress:
        return
    if lstRecords:
        strUrl, strHow, dicBody = f"{strRecords}/{lstRecords[0]['id']}", "PATCH", {"content": objWish.strAddress}
    else:
        dicNew = {"type": "A", "name": objWish.strName, "content": objWish.strAddress, "ttl": 60, "proxied": False}
        strUrl, strHow, dicBody = strRecords, "POST", dicNew
    intCode, dicSaid = _json(_ask(strUrl, dicHeaders, dicBody, strHow))
    if not dicSaid.get("success"):
        raise Refused("It does not accept this token. It needs the right to edit DNS for your domain.")


def _porkbun(_objHost: NameHost, objWish: Wish) -> None:
    """Porkbun: has one order that changes a record by its name."""
    strTop = "https://api.porkbun.com/api/json/v3/dns"
    dicKeys = {"apikey": objWish.strUser, "secretapikey": objWish.strKey}
    strWhy = ""
    for strFront, strDomain in _splits(objWish.strName):
        strPart = "" if strFront == "@" else f"/{quote(strFront)}"
        intCode, dicSaid = _json(_ask(f"{strTop}/retrieveByNameType/{strDomain}/A{strPart}", None, dicKeys))
        if intCode == 200 and dicSaid.get("status") == "SUCCESS":
            break
        strWhy = str(dicSaid.get("message") or "")
        if str(dicSaid.get("code") or "").startswith("INVALID_API_KEYS"):
            raise Refused("It does not accept these keys.")
    else:
        raise Refused(f"It said: {strWhy[:120]}. The domain needs the switch for API access.")
    lstRecords = dicSaid.get("records") or []
    if lstRecords and lstRecords[0].get("content") == objWish.strAddress:
        return
    if lstRecords:
        strUrl, dicBody = f"{strTop}/editByNameType/{strDomain}/A{strPart}", {"content": objWish.strAddress, "ttl": "600"}
    else:
        strUrl = f"{strTop}/create/{strDomain}"
        dicBody = {"name": strPart.strip("/"), "type": "A", "content": objWish.strAddress, "ttl": "600"}
    intCode, dicSaid = _json(_ask(strUrl, None, {**dicKeys, **dicBody}))
    if dicSaid.get("status") != "SUCCESS":
        raise Refused(f"It said: {str(dicSaid.get('message') or intCode)[:120]}")


def _gandi(_objHost: NameHost, objWish: Wish) -> None:
    """Gandi: writes the record, whether there is one or not."""
    dicHeaders = {"Authorization": f"Bearer {objWish.strKey}"}
    for strFront, strDomain in _splits(objWish.strName):
        strUrl = f"https://api.gandi.net/v5/livedns/domains/{strDomain}/records/{quote(strFront)}/A"
        dicBody = {"rrset_values": [objWish.strAddress], "rrset_ttl": 300}
        intCode, dicSaid = _json(_ask(strUrl, dicHeaders, dicBody, "PUT"))
        if intCode in (200, 201):
            return
        if intCode in (401, 403):
            raise Refused("It does not accept this token.")
        if intCode != 404:
            raise Refused(f"It said: {str(dicSaid.get('message') or intCode)[:120]}")
    raise Refused("This token does not lead to a domain with this name.")


def _digitalocean(_objHost: NameHost, objWish: Wish) -> None:
    """DigitalOcean: finds the record, then changes it or makes it."""
    strTop, dicHeaders = "https://api.digitalocean.com/v2/domains", {"Authorization": f"Bearer {objWish.strKey}"}
    for strFront, strDomain in _splits(objWish.strName):  # noqa: B007 - the one it stops at is used below
        strRecords = f"{strTop}/{strDomain}/records"
        intCode, dicSaid = _json(_ask(f"{strRecords}?type=A&name={objWish.strName}", dicHeaders))
        if intCode in (401, 403):
            raise Refused("It does not accept this token.")
        if intCode == 200:
            break
    else:
        raise Refused("This token does not lead to a domain with this name.")
    lstRecords = dicSaid.get("domain_records") or []
    if lstRecords and lstRecords[0].get("data") == objWish.strAddress:
        return
    if lstRecords:
        tupAsk = (f"{strRecords}/{lstRecords[0]['id']}", {"type": "A", "data": objWish.strAddress}, "PATCH")
    else:
        dicNew = {"type": "A", "name": strFront, "data": objWish.strAddress, "ttl": 300}
        tupAsk = (strRecords, dicNew, "POST")
    intCode, dicSaid = _json(_ask(tupAsk[0], dicHeaders, tupAsk[1], tupAsk[2]))
    if intCode not in (200, 201):
        raise Refused(f"It said: {str(dicSaid.get('message') or intCode)[:120]}")


# A program that knows most of the services. Linux and Homebrew have it in their stores.
_DDCLIENT = Package("ddclient", "https://ddclient.net", "ddclient", strMac="ddclient")
_NOIP = Package("No-IP's own program", "https://www.noip.com/download", strWindows="NoIP.DUC")
_GENERAL = ("ddclient", "https://ddclient.net")

HOSTS: tuple[NameHost, ...] = (
    NameHost(
        "duckdns", "DuckDNS", FREE, "https://www.duckdns.org", _duckdns, "", "Token",
        "Up to five free names.",
        strProgram="DuckDNS's own guide", strProgramPage="https://www.duckdns.org/install.jsp",
    ),
    NameHost(
        "dynu", "Dynu", FREE, "https://www.dynu.com/en-US/ControlPanel/DDNS", _common,
        strNote="Free names, and your own domain works too.", strServer="https://api.dynu.com/nic/update",
        strProgram="Dynu's own program", strProgramPage="https://www.dynu.com/DynamicDNS/IPUpdateClient",
    ),
    NameHost(
        "noip", "No-IP", FREE, "https://my.noip.com/dynamic-dns", _common,
        strNote="One free name. No-IP deletes it unless you confirm it every 30 days.",
        strServer="https://dynupdate.no-ip.com/nic/update",
        strProgram="No-IP's own program", strProgramPage="https://www.noip.com/download", objPackage=_NOIP,
    ),
    NameHost(
        "dynv6", "dynv6", FREE, "https://dynv6.com/keys", _dynv6, "", "HTTP token",
        strProgram="dynv6's own script", strProgramPage="https://dynv6.com/docs/apis",
    ),
    NameHost(
        "freedns", "FreeDNS", FREE, "https://freedns.afraid.org/dynamic/", _common,
        strServer="https://freedns.afraid.org/nic/update",
        strProgram="Programs for FreeDNS", strProgramPage="https://freedns.afraid.org/scripts/freedns.clients.php",
    ),
    NameHost(
        "goip", "GoIP", FREE, "https://www.goip.de", _common, strServer="https://www.goip.de/nic/update",
    ),
    NameHost(
        "namecheap", "Namecheap", OWN, "https://ap.www.namecheap.com/domains/list/", _namecheap, "",
        "Dynamic DNS password", "Turn on Dynamic DNS under Advanced DNS and add an \"A + Dynamic DNS\" record first.",
        strProgram="Namecheap's own program",
        strProgramPage="https://www.namecheap.com/support/knowledgebase/article.aspx/28/11/do-you-provide-any-dynamic-dns-clients/",
    ),
    NameHost(
        "cloudflare", "Cloudflare", OWN, "https://dash.cloudflare.com/profile/api-tokens", _cloudflare, "", "API token",
        "Make a token with the template \"Edit zone DNS\".",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
    NameHost(
        "porkbun", "Porkbun", OWN, "https://porkbun.com/account/api", _porkbun, "API key", "Secret key",
        "Turn on API access for the domain first.",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
    NameHost("gandi", "Gandi", OWN, "https://admin.gandi.net", _gandi, "", "Personal access token"),
    NameHost(
        "digitalocean", "DigitalOcean", OWN, "https://cloud.digitalocean.com/account/api/tokens", _digitalocean, "", "Token",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
    NameHost(
        "he", "Hurricane Electric", OWN, "https://dns.he.net", _common, "", "Key of the record",
        strServer="https://dyn.dns.he.net/nic/update",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
    NameHost(
        "ovh", "OVHcloud", OWN, "https://www.ovh.com/manager/", _common, "DynHost user", "DynHost password",
        strServer="https://www.ovh.com/nic/update?system=dyndns",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
    NameHost("desec", "deSEC", OWN, "https://desec.io", _common, "Domain", "Token", "", "https://update.dedyn.io/"),
    NameHost(
        "inwx", "INWX", OWN, "https://www.inwx.com", _common, "DynDNS user", "DynDNS password",
        strServer="https://dyndns.inwx.com/nic/update",
    ),
    NameHost(
        "infomaniak", "Infomaniak", OWN, "https://manager.infomaniak.com", _common, "DynDNS user", "DynDNS password",
        strServer="https://infomaniak.com/nic/update",
    ),
    NameHost("strato", "STRATO", OWN, "https://www.strato.de/apps/CustomerService", _common, "Domain", "DynDNS password",
             strServer="https://dyndns.strato.com/nic/update"),
    NameHost("loopia", "Loopia", OWN, "https://customerzone.loopia.com", _common, strServer="https://dyndns.loopia.se/"),
    NameHost(
        "variomedia", "Variomedia", OWN, "https://my.variomedia.de", _common,
        strServer="https://dyndns.variomedia.de/nic/update",
    ),
    NameHost("dode", "Domain-Offensive", OWN, "https://my.do.de", _common, strServer="https://ddns.do.de/nic/update"),
    NameHost(
        "dyn", "Dyn", OWN, "https://account.dyn.com", _common, "User name", "Updater client key",
        strServer="https://members.dyndns.org/nic/update",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
    NameHost(
        "changeip", "ChangeIP", OWN, "https://www.changeip.com", _common,
        strServer="https://nic.changeip.com/nic/update",
    ),
    NameHost(
        "other", "Another service", OTHER, "", _common,
        strNote="For any service that works with \"dyndns2\". Routers call it DynDNS or custom.",
        strProgram=_GENERAL[0], strProgramPage=_GENERAL[1], objPackage=_DDCLIENT,
    ),
)  # fmt: skip
BY_ID = {objHost.strId: objHost for objHost in HOSTS}


@dataclass(frozen=True, slots=True)
class Seller:
    """A place that gives or sells names."""

    strName: str
    strPage: str
    strText: str


# Prices change all the time, so none are named here. What is said has to stay true for years.
GIVERS = (
    Seller("DuckDNS", "https://www.duckdns.org", "Free. Up to five names."),
    Seller("Dynu", "https://www.dynu.com/en-US/DynamicDNS", "Free. Names that never expire."),
    Seller("dynv6", "https://dynv6.com", "Free."),
    Seller("No-IP", "https://www.noip.com/free", "Free. One name, and you confirm it every 30 days."),
    Seller(
        "EU.org", "https://nic.eu.org", "Free, a domain of your own. People check each one, which can take weeks or months."
    ),
    Seller("Porkbun", "https://porkbun.com", "Paid. No discount that ends after a year."),
    Seller("Cloudflare", "https://www.cloudflare.com/products/registrar/", "Paid. Sold at cost, and it has to stay there."),
    Seller("Spaceship", "https://www.spaceship.com", "Paid. Low prices."),
    Seller("Namecheap", "https://www.namecheap.com", "Paid. The first year costs less than the ones after it."),
)
