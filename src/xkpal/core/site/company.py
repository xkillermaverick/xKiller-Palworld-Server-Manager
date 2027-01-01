"""Signing in with the accounts of a company: Google Workspace, Microsoft Entra, Okta, Keycloak and everything else that
speaks OpenID Connect.

The browser goes to the company and comes back with a code. This app itself changes the code for the answer, over an
encrypted connection of its own, so nobody in between can make one up. It never sees a password of the company.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode

from aiohttp import web

from .. import access, download
from ..download import DownloadError
from ..events import Kind, Level
from .people import NAME_LIMIT, Member, SiteError

if TYPE_CHECKING:
    from .host import Host
    from .server import Server

logApp = logging.getLogger(__name__)

PLACE = "/control/company"
KEPT_AS = "company_sign_in"
# So long somebody has to sign in at the company, and so long what it says about itself is believed.
WAITS = 600.0
KNOWN_FOR = 3600.0
MOST_WAITING = 300
# Everybody in the world can have an account there, so the addresses that count have to be named.
OPEN_TO_ALL = ("accounts.google.com",)


class CompanyError(Exception):
    """Why somebody could not come in, as a word the sign-in page has a sentence for."""


@dataclass(slots=True)
class Journey:
    """One browser on its way to the company and back."""

    strNonce: str
    strVerifier: str
    dblEnds: float
    # Somebody who is signed in already and connects the account.
    strMember: str = ""


def _plain(bytRaw: bytes) -> str:
    """Bytes in the letters an address can hold."""
    return base64.urlsafe_b64encode(bytRaw).rstrip(b"=").decode()


class Company:
    """Knows the company, and who is on the way there."""

    def __init__(self, objHost: Host) -> None:
        """Nobody is on the way."""
        self._objHost = objHost
        self._lckGuard = threading.Lock()
        self._dicJourneys: dict[str, Journey] = {}
        self._dicConnecting: dict[str, tuple[str, float]] = {}
        self._tupKnown: tuple[str, float, dict[str, Any]] = ("", 0.0, {})

    @property
    def on(self) -> bool:
        """Says if the button is there."""
        objOptions = self._objHost.options
        return objOptions.blnCompanyOn and bool(objOptions.strCompany.strip() and objOptions.strCompanyId.strip())

    @property
    def name(self) -> str:
        """What the button calls it."""
        return self._objHost.options.strCompanyName.strip()

    def _about(self) -> dict[str, Any]:
        """Where the company's sign-in page is, as it says itself."""
        strIssuer = self._objHost.options.strCompany.strip().rstrip("/")
        strKnown, dblAt, dicKnown = self._tupKnown
        if strKnown == strIssuer and time.time() - dblAt < KNOWN_FOR:
            return dicKnown
        dicSaid = download.fetch_json(f"{strIssuer}/.well-known/openid-configuration", intLimit=256 * 1024)
        if not isinstance(dicSaid, dict) or str(dicSaid.get("issuer", "")).rstrip("/") != strIssuer:
            raise DownloadError("This is not the address of a company sign-in.")
        for strName in ("authorization_endpoint", "token_endpoint"):
            if not str(dicSaid.get(strName, "")).startswith("https://"):
                raise DownloadError("This is not the address of a company sign-in.")
        self._tupKnown = strIssuer, time.time(), dicSaid
        return dicSaid

    def test(self) -> str:
        """Asks the company about itself. Gives the address of its sign-in page, or raises DownloadError."""
        self._tupKnown = ("", 0.0, {})
        return str(self._about()["authorization_endpoint"])

    def connecting(self, strMember: str) -> str:
        """A key that works once, for somebody who is signed in and wants to connect the account."""
        strKey, dblNow = secrets.token_urlsafe(24), time.time()
        with self._lckGuard:
            self._dicConnecting = {strOld: tupOld for strOld, tupOld in self._dicConnecting.items() if tupOld[1] > dblNow}
            self._dicConnecting[strKey] = strMember, dblNow + 60
        return strKey

    def begin(self, strBack: str, strConnect: str = "") -> tuple[str, str]:
        """Where the browser goes, and what it has to bring back."""
        dicAbout, strState, dblNow = self._about(), secrets.token_urlsafe(24), time.time()
        objJourney = Journey(secrets.token_urlsafe(24), secrets.token_urlsafe(48), dblNow + WAITS)
        with self._lckGuard:
            if strConnect:
                objJourney.strMember, dblEnds = self._dicConnecting.pop(strConnect, ("", 0.0))
                if dblEnds < dblNow:
                    raise CompanyError("failed")
            self._dicJourneys = {strOld: objOld for strOld, objOld in self._dicJourneys.items() if objOld.dblEnds > dblNow}
            while len(self._dicJourneys) >= MOST_WAITING:
                self._dicJourneys.pop(next(iter(self._dicJourneys)))
            self._dicJourneys[strState] = objJourney
        dicAsk = {
            "response_type": "code",
            "client_id": self._objHost.options.strCompanyId.strip(),
            "redirect_uri": strBack,
            "scope": "openid email profile",
            "state": strState,
            "nonce": objJourney.strNonce,
            "code_challenge": _plain(hashlib.sha256(objJourney.strVerifier.encode()).digest()),
            "code_challenge_method": "S256",
        }
        strGo = str(dicAbout["authorization_endpoint"])
        return f"{strGo}{'&' if '?' in strGo else '?'}{urlencode(dicAsk)}", strState

    def finish(self, strState: str, strCode: str, strBack: str) -> Member:
        """Somebody came back. Gives the account, or raises CompanyError."""
        with self._lckGuard:
            objJourney = self._dicJourneys.pop(strState, None)
        if objJourney is None or objJourney.dblEnds < time.time() or not strCode:
            raise CompanyError("failed")
        try:
            dicWho = self._ask(objJourney, strCode, strBack)
        except DownloadError as excError:
            self._objHost.objEngine.announce_event(
                Kind.SIGN_IN, "The company sign-in did not work", str(excError), Level.WARNING
            )
            raise CompanyError("failed") from excError
        strWho = f"{self._objHost.options.strCompany.strip().rstrip('/')}|{dicWho['sub']}"
        if objJourney.strMember:
            return self._objHost.objPeople.connect(objJourney.strMember, strWho)
        objMember = self._objHost.objPeople.from_company(strWho) or self._newcomer(strWho, dicWho)
        if objMember.out:
            raise CompanyError("unknown")
        return objMember

    def _ask(self, objJourney: Journey, strCode: str, strBack: str) -> dict[str, Any]:
        """Changes the code for who it is. The answer counts only when it is from the company, for this app, and new."""
        objOptions, dicAbout = self._objHost.options, self._about()
        strId, strSecret = objOptions.strCompanyId.strip(), self._objHost.objEngine.objSecrets.get(KEPT_AS)
        dicAsk = {
            "grant_type": "authorization_code",
            "code": strCode,
            "redirect_uri": strBack,
            "code_verifier": objJourney.strVerifier,
        }
        dicHeaders = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        if "client_secret_post" in dicAbout.get("token_endpoint_auth_methods_supported", ()) or not strSecret:
            dicAsk |= {"client_id": strId} | ({"client_secret": strSecret} if strSecret else {})
        else:
            strPair = f"{quote(strId, safe='')}:{quote(strSecret, safe='')}"
            dicHeaders["Authorization"] = f"Basic {base64.b64encode(strPair.encode()).decode()}"
        bytSaid = download.fetch_bytes(
            str(dicAbout["token_endpoint"]),
            intLimit=256 * 1024,
            dicHeaders=dicHeaders,
            bytBody=urlencode(dicAsk).encode(),
        )
        try:
            strMiddle = str(json.loads(bytSaid)["id_token"]).split(".")[1]
            dicWho = json.loads(base64.urlsafe_b64decode(strMiddle + "=" * (-len(strMiddle) % 4)))
            varFor = dicWho["aud"]
            blnFits = (
                dicWho["iss"] == dicAbout["issuer"]
                and strId in (varFor if isinstance(varFor, list) else [varFor])
                and dicWho.get("azp", strId) == strId
                and float(dicWho["exp"]) > time.time() - 60
                and secrets.compare_digest(str(dicWho["nonce"]), objJourney.strNonce)
                and bool(str(dicWho["sub"]))
            )
        except (KeyError, IndexError, TypeError, ValueError) as excError:
            raise DownloadError("The answer of the company could not be read.") from excError
        if not blnFits:
            raise DownloadError("The answer of the company was not meant for this sign-in.")
        return dicWho

    def _newcomer(self, strWho: str, dicWho: dict[str, Any]) -> Member:
        """Makes an account for somebody from the company, when the owner wants that."""
        objOptions, objHost = self._objHost.options, self._objHost
        setRoles = {objRole.strId for objRole in access.roles(objHost.objEngine.settings.objAccess.lstRoles)}
        lstDomains = [strOne.strip().lstrip("@").lower() for strOne in objOptions.lstCompanyDomains if strOne.strip()]
        strMail = str(dicWho.get("email", "")).lower()
        blnNamed = strMail.rpartition("@")[2] in lstDomains and dicWho.get("email_verified") is not False
        blnOpen = any(f"//{strOne}" in objOptions.strCompany for strOne in OPEN_TO_ALL)
        if objOptions.strCompanyRole not in setRoles - {"owner"} or not (blnNamed if lstDomains or blnOpen else True):
            raise CompanyError("unknown")
        strName = str(dicWho.get("name") or dicWho.get("preferred_username") or strMail.partition("@")[0])[:NAME_LIMIT]
        try:
            objMember, _strInvite = objHost.objPeople.add(strName, objOptions.strCompanyRole)
        except SiteError as excError:
            raise CompanyError("taken") from excError
        objHost.objEngine.announce_event(
            Kind.PERSON, f"New account: {objMember.strName}", f"Through the company sign-in. {strMail}".strip()
        )
        return objHost.objPeople.connect(objMember.strId, strWho)


class CompanyDoor:
    """The two addresses a browser comes by: on the way out, and on the way back."""

    def __init__(self, objServer: Server) -> None:
        """Keeps what it needs."""
        self._objServer, self._objHost = objServer, objServer.objHost

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What can be asked for here."""
        objRouter.add_get(PLACE, self._go)
        objRouter.add_get(f"{PLACE}/back", self._back)

    def _here(self, objRequest: web.Request) -> str:
        """The address the company sends the browser back to. The name in it was checked before."""
        return f"{'https' if self._objServer.safe(objRequest) else 'http'}://{objRequest.host}{PLACE}/back"

    def _cookie(self, objRequest: web.Request) -> dict[str, Any]:
        """The mark of the way. It has to come along from the page of the company, and opens nothing by itself."""
        return {"secure": self._objServer.safe(objRequest), "httponly": True, "samesite": "Lax", "path": PLACE}

    def _sorry(self, objRequest: web.Request, strWhy: str) -> web.Response:
        """Back to the sign-in page, which says what was wrong."""
        objAnswer = web.Response(status=303, headers={"Location": f"/control#company={strWhy}"})
        objAnswer.del_cookie("company", **self._cookie(objRequest))
        return objAnswer

    async def _go(self, objRequest: web.Request) -> web.Response:
        """Sends the browser to the company."""
        objCompany = self._objHost.objCompany
        if not objCompany.on:
            raise web.HTTPNotFound
        try:
            strGo, strState = await asyncio.to_thread(
                objCompany.begin, self._here(objRequest), objRequest.query.get("connect", "")[:100]
            )
        except (CompanyError, DownloadError) as excError:
            logApp.warning("The company sign-in could not begin: %s", excError)
            return self._sorry(objRequest, "failed")
        objAnswer = web.Response(status=303, headers={"Location": strGo})
        objAnswer.set_cookie("company", strState, max_age=int(WAITS), **self._cookie(objRequest))
        return objAnswer

    async def _back(self, objRequest: web.Request) -> web.StreamResponse:
        """Lets somebody in who comes back. Only the browser that went there can do that."""
        objCompany, strState = self._objHost.objCompany, objRequest.query.get("state", "")[:100]
        if not objCompany.on:
            raise web.HTTPNotFound
        if not strState or not secrets.compare_digest(strState, objRequest.cookies.get("company", "")):
            return self._sorry(objRequest, "failed")
        strCode = objRequest.query.get("code", "")[:4096]
        try:
            objMember = await asyncio.to_thread(objCompany.finish, strState, strCode, self._here(objRequest))
        except CompanyError as excError:
            return self._sorry(objRequest, str(excError))
        except SiteError:
            return self._sorry(objRequest, "failed")
        objAnswer = await self._objServer.objSigning.let_in(objRequest, objMember, blnCompany=True)
        objAnswer.set_status(303)
        objAnswer.headers["Location"] = "/control"
        objAnswer.del_cookie("company", **self._cookie(objRequest))
        return objAnswer
