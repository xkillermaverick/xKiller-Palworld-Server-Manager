"""Answers browsers. Every request passes the same checks here before anything else sees it.

It runs in a thread of its own. Whatever takes time, such as reading files or asking the game, happens in other threads, so
one slow answer never holds up the rest.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import secrets
import ssl
import threading
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from aiohttp import web

from .. import colors, language, themefile
from ..access import NotAllowed
from ..actions import TROUBLE
from ..colors import Palette
from ..download import Arrival, HeldBack
from ..events import Kind, Level
from ..files import PRIVATE
from ..linked.code import read_key_line
from ..modstore import archive
from ..paths import asset
from ..tasks import Task
from . import certificate, people
from .answers import Route, files, routes, world
from .host import Caller, Host
from .live import Live
from .people import SiteError
from .plugins import TYPES
from .shield import Address, inside, networks, plain

logApp = logging.getLogger(__name__)

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]

MOST_CONNECTIONS = 600
MOST_EACH = 60  # Connections of one address. A browser uses about six for each tab.
PATIENCE = 20.0  # Seconds until a connection has to have asked something.
CHECK_EVERY = 5.0  # Seconds until an open page is asked again if its sign-in still counts.
STILL_HERE = 20.0  # Seconds of silence after which an open page hears that it is still connected.
BODY_LIMIT = 256 * 1024
CHUNK = 1024 * 1024
PASSED_ON = ("X-Forwarded-For", "Forwarded", "CF-Connecting-IP", "X-Real-IP")
MARK = "X-Palworld-Site"
ADDRESS: web.RequestKey[Address] = web.RequestKey("address", object)  # Where a visitor really comes from.
# Only files of this site itself are ever loaded, and nothing on another site can show it in a frame.
RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; "
    "connect-src 'self'; frame-src 'self'; manifest-src 'self'; form-action 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; require-trusted-types-for 'script'; trusted-types 'none'"
)
# A plug-in runs in a closed frame with no access to the rest, and cannot send anything anywhere.
PLUGIN_RULES = (
    "sandbox allow-scripts; default-src 'none'; script-src {0}; style-src {0} 'unsafe-inline'; img-src {0} data:; "
    "font-src {0}; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
)


class _Door(asyncio.Protocol):
    """One connection. Turns away what comes in too large a number, or never says what it wants."""

    def __init__(self, objServer: Server, objInner: Any) -> None:
        """``objInner`` is the part of aiohttp that does the talking."""
        self._objServer, self._objInner = objServer, objInner
        self._strFrom = ""
        self._objPatience: asyncio.TimerHandle | None = None
        self._bytBegin = b""

    def connection_made(self, objTransport: Any) -> None:
        """Counts the connection, and closes it at once when there are too many."""
        self._strFrom = str((objTransport.get_extra_info("peername") or ("",))[0])
        dicCount = self._objServer.dicConnections
        dicCount[self._strFrom] += 1
        # A program that passes visitors on brings all of them from one address.
        blnMany = dicCount[self._strFrom] > MOST_EACH and not self._objServer.trusted(plain(self._strFrom))
        self._objInner.connection_made(objTransport)
        if blnMany or sum(dicCount.values()) > MOST_CONNECTIONS:
            objTransport.abort()
            return
        self._objPatience = asyncio.get_running_loop().call_later(PATIENCE, objTransport.abort)

    def data_received(self, bytData: bytes) -> None:
        """Passes on what arrived. Once the first question is complete, the time is no longer counted."""
        if self._objPatience is not None:
            self._bytBegin = (self._bytBegin + bytData)[-20000:]
            if b"\r\n\r\n" in self._bytBegin:
                self._objPatience.cancel()
                self._objPatience, self._bytBegin = None, b""
        self._objInner.data_received(bytData)

    def eof_received(self) -> bool | None:
        """The other side has nothing more to say."""
        return self._objInner.eof_received()

    def pause_writing(self) -> None:
        """The other side reads slower than this writes."""
        self._objInner.pause_writing()

    def resume_writing(self) -> None:
        """There is room again."""
        self._objInner.resume_writing()

    def connection_lost(self, excError: BaseException | None) -> None:
        """The connection is over."""
        if self._objPatience is not None:
            self._objPatience.cancel()
        dicCount = self._objServer.dicConnections
        dicCount[self._strFrom] -= 1
        if dicCount[self._strFrom] <= 0:
            del dicCount[self._strFrom]
        self._objInner.connection_lost(excError)


def browser_name(strAgent: str) -> str:
    """The browser in words, such as Firefox on Windows. Only for the list of sign-ins."""
    tupBrowsers = ("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")
    tupSystems = (
        ("iPhone", "iPhone"),
        ("iPad", "iPad"),
        ("Android", "Android"),
        ("Windows", "Windows"),
        ("Mac OS", "Mac"),
        ("Linux", "Linux"),
    )
    strBrowser = next((strName for strMark, strName in tupBrowsers if strMark in strAgent), "A program")
    strSystem = next((strName for strMark, strName in tupSystems if strMark in strAgent), "")
    return f"{strBrowser} on {strSystem}" if strSystem else strBrowser


def _said(intStatus: int, strWords: str, **dicMore: Any) -> web.Response:
    """An answer that is an apology."""
    return web.json_response({"problem": strWords, **dicMore}, status=intStatus)


class Server:
    """The site as browsers see it."""

    def __init__(self, objHost: Host) -> None:
        """Nothing is open until start is called."""
        self.objHost = objHost
        self.objEngine = objHost.objEngine
        self.dicConnections: Counter[str] = Counter()
        self.strProblem = ""
        self.pthCertificate: Path | None = None
        self._strSeal = ""
        self.intPort = 0
        self._pthPages = asset("site")
        self._lstProxies = networks(objHost.options.lstProxies)
        self._objLoop: asyncio.AbstractEventLoop | None = None
        self._objEnd: asyncio.Event | None = None
        self._thrWorker: threading.Thread | None = None
        self._objReady = threading.Event()
        self.objLive = Live(objHost)

    # Starting and stopping

    def start(self) -> None:
        """Opens the site. What went wrong is in ``strProblem`` afterwards."""
        self._thrWorker = threading.Thread(target=self._run, name="control-site", daemon=True)
        self._thrWorker.start()
        self._objReady.wait(30)

    def stop(self) -> None:
        """Closes the site and waits until it is closed."""
        if self._objLoop is not None and self._objEnd is not None:
            with contextlib.suppress(RuntimeError):
                self._objLoop.call_soon_threadsafe(self._objEnd.set)
        if self._thrWorker is not None:
            self._thrWorker.join(15)

    @property
    def open(self) -> bool:
        """Says if browsers can reach it now."""
        return self._thrWorker is not None and self._thrWorker.is_alive() and not self.strProblem

    def _run(self) -> None:
        """The thread of the site."""
        try:
            asyncio.run(self._serve())
        except (OSError, certificate.CertificateError) as excError:
            self.strProblem = self._words_for(excError)
            logApp.warning("The control site could not open: %s", excError)
        except Exception:
            self.strProblem = "The site stopped because of a mistake in this app. The app's log says more."
            logApp.exception("The control site failed")
        finally:
            self._objReady.set()

    def _words_for(self, excError: Exception) -> str:
        """Says what is wrong in a way that helps."""
        if isinstance(excError, certificate.CertificateError):
            return str(excError)
        intPort = self.objHost.options.intPort
        if isinstance(excError, PermissionError):
            return f"This system does not let programs use port {intPort}. Choose one above 1024."
        return f"Port {intPort} is used by another program. Choose another one."

    def _context(self) -> ssl.SSLContext | None:
        """The certificate of the user, or the app's own."""
        objOptions = self.objHost.options
        if not objOptions.blnSecure:
            return None
        if objOptions.strCertificate.strip() and objOptions.strCertificateKey.strip():
            self.pthCertificate, pthKey = Path(objOptions.strCertificate), Path(objOptions.strCertificateKey)
        else:
            self.pthCertificate, pthKey = certificate.ours(self.objHost.pthKeep, self.objHost.names())
        self._strSeal = certificate.fingerprint(self.pthCertificate).replace(":", "").lower()
        return certificate.context(self.pthCertificate, pthKey)

    async def _serve(self) -> None:
        """Opens the port and answers until it is time to stop."""
        self._objLoop, self._objEnd = asyncio.get_running_loop(), asyncio.Event()
        objContext = await asyncio.to_thread(self._context)

        @web.middleware
        async def checked(objRequest: web.Request, **dicMore: Handler) -> web.StreamResponse:
            """Sends every request through the checks. aiohttp gives the next step by name."""
            return await self._check(objRequest, dicMore["handler"])

        objApp = web.Application(middlewares=[checked], client_max_size=BODY_LIMIT)
        self._add_routes(objApp)
        objRunner = web.AppRunner(objApp, access_log=None, keepalive_timeout=30, shutdown_timeout=3, handle_signals=False)
        await objRunner.setup()
        objDoor = await self._open_door(objRunner, self.objHost.options.strReach == "here", objContext)
        self.intPort = objDoor.sockets[0].getsockname()[1]
        self.objLive.begin()
        self._objReady.set()
        try:
            await self._objEnd.wait()
        finally:
            self.objLive.end()
            objDoor.close()
            await objRunner.cleanup()

    async def _open_door(self, objRunner: web.AppRunner, blnHere: bool, objContext: ssl.SSLContext | None) -> asyncio.Server:
        """Opens the port. A computer without IPv6 only gets the other one."""
        objLoop, intPort = asyncio.get_running_loop(), self.objHost.options.intPort
        assert objRunner.server is not None
        fncTalk = objRunner.server
        fncOpen = functools.partial(
            objLoop.create_server,
            lambda: _Door(self, fncTalk()),
            port=intPort,
            ssl=objContext,
            ssl_handshake_timeout=15.0 if objContext else None,
        )
        try:
            # Without a fixed number each address would get another one, so then there is only one of them.
            return await fncOpen(host=(["127.0.0.1", "::1"] if intPort else "127.0.0.1") if blnHere else None)
        except OSError:
            return await fncOpen(host="127.0.0.1" if blnHere else "0.0.0.0")

    def _add_routes(self, objApp: web.Application) -> None:
        """Everything that can be asked for."""
        objRouter = objApp.router
        for objRoute in routes():
            objRouter.add_route(objRoute.strWay, objRoute.strPath, self._answer(objRoute))
        objRouter.add_get("/", self._page)
        objRouter.add_get("/site/{name}", self._asset)
        objRouter.add_get("/theme.css", self._theme)
        objRouter.add_get("/site/pages/{name}", self._asset)
        objRouter.add_get("/fonts/{name}", self._shared)
        objRouter.add_get("/icons/{name}", self._shared)
        objRouter.add_get("/images/{name}", self._shared)
        objRouter.add_get("/languages/{name}", self._words)
        objRouter.add_get("/picture", self._picture)
        objRouter.add_get("/site.webmanifest", self._manifest)
        objRouter.add_get("/robots.txt", self._robots)
        objRouter.add_get("/api/hello", self._hello)
        objRouter.add_post("/api/sign-in", self._sign_in)
        objRouter.add_post("/api/sign-out", self._sign_out)
        objRouter.add_post("/api/invitation", self._invitation)
        objRouter.add_post("/api/accept", self._accept)
        objRouter.add_post("/api/prove", self._prove)
        objRouter.add_get("/api/link/proof", self._link_proof)
        objRouter.add_post("/api/link/accept", self._link_accept)
        objRouter.add_get("/api/live", self._live)
        objRouter.add_put("/api/files/upload", functools.partial(self._upload, blnMod=False))
        objRouter.add_put("/api/mods/upload", functools.partial(self._upload, blnMod=True))
        objRouter.add_get("/plug-ins/{id}/{place:.+}", self._plugin)

    # Who asks

    def trusted(self, objAddress: Address | None) -> bool:
        """Says if this is a program that the user lets pass visitors on."""
        return objAddress is not None and inside(objAddress, self._lstProxies)

    def _where_from(self, objRequest: web.Request) -> tuple[Address | None, str]:
        """The address of the visitor and the country, if somebody trustworthy says so."""
        objNear = plain(objRequest.remote or "")
        if not self.trusted(objNear):
            return objNear, ""
        strCountry = objRequest.headers.get("CF-IPCountry", "")[:2].upper()
        # The last address in the line that is not one of ours. Whatever stands before it, anybody can make up.
        for strOne in reversed(objRequest.headers.get("X-Forwarded-For", "").split(",")):
            objOne = plain(strOne.strip())
            if objOne is None:
                break
            if not self.trusted(objOne):
                return objOne, strCountry
        return plain(objRequest.headers.get("X-Real-IP", "").strip()) or objNear, strCountry

    async def _check(self, objRequest: web.Request, fncHandler: Handler) -> web.StreamResponse:
        """The checks for every request, and the headers of every answer."""
        try:
            objAnswer = await self._looked_at(objRequest, fncHandler)
        except web.HTTPException as excError:
            objAnswer = _said(excError.status, "There is nothing here." if excError.status == 404 else excError.reason)
        except (NotAllowed, SiteError) as excError:
            objAnswer = _said(403 if isinstance(excError, NotAllowed) else 400, str(excError))
        except (ConnectionError, asyncio.CancelledError):
            raise
        except TROUBLE as excError:
            objAnswer = _said(409, str(excError) or "That did not work.")
        except Exception:
            logApp.exception("The control site could not answer %s", objRequest.path)
            objAnswer = _said(500, "That did not work. The app's log says more.")
        if not objAnswer.prepared:
            self._add_headers(objRequest, objAnswer)
        return objAnswer

    def _add_headers(self, objRequest: web.Request, objAnswer: web.StreamResponse) -> None:
        """What every answer tells the browser to refuse."""
        dicHeaders = objAnswer.headers
        dicHeaders.setdefault("Content-Security-Policy", RULES)
        dicHeaders.setdefault("Cache-Control", "no-store")
        dicHeaders["X-Content-Type-Options"] = "nosniff"
        dicHeaders["Referrer-Policy"] = "no-referrer"
        dicHeaders["Cross-Origin-Opener-Policy"] = "same-origin"
        dicHeaders["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        dicHeaders["X-Robots-Tag"] = "noindex, nofollow"
        dicHeaders["Server"] = "Palworld"
        if not objRequest.path.startswith("/plug-ins/"):
            dicHeaders["X-Frame-Options"] = "DENY"
            dicHeaders["Cross-Origin-Resource-Policy"] = "same-origin"
        # Only with a certificate that browsers trust. With the app's own it could lock the user out of this address.
        if self.objHost.options.strCertificate.strip() and self.objHost.options.blnSecure:
            dicHeaders["Strict-Transport-Security"] = "max-age=31536000"

    async def _looked_at(self, objRequest: web.Request, fncHandler: Handler) -> web.StreamResponse:
        """Address, name, origin: whoever fails one of these gets no further."""
        objAddress, strCountry = self._where_from(objRequest)
        if objAddress is None:
            return _said(403, "This site does not know where you are.")
        if not self.trusted(plain(objRequest.remote or "")) and any(strOne in objRequest.headers for strOne in PASSED_ON):
            # Otherwise every visitor would count as this computer itself, which is never blocked.
            return _said(
                403,
                f"A program at {objRequest.remote} passes visitors on to this site, but the site was not told to trust it. "
                "Add that address in the app, under Remote control.",
            )
        objVerdict = await asyncio.to_thread(self.objHost.objShield.look, objAddress, objRequest.raw_path, strCountry)
        if objVerdict.intStatus:
            objAnswer = _said(objVerdict.intStatus, objVerdict.strWords, wait=round(objVerdict.dblWait))
            if objVerdict.dblWait:
                objAnswer.headers["Retry-After"] = str(round(objVerdict.dblWait) + 1)
            return objAnswer
        strName = (urlsplit(f"//{objRequest.host}").hostname or "") if objRequest.host else ""
        if not self.objHost.knows(strName):
            return _said(421, f"This site does not know the name {strName[:100]}. Add it in the app, under Remote control.")
        if objRequest.method not in ("GET", "HEAD") and not self._from_our_page(objRequest):
            return _said(403, "This was not asked for by a page of this site.")
        objRequest[ADDRESS] = objAddress
        return await fncHandler(objRequest)

    def _from_our_page(self, objRequest: web.Request) -> bool:
        """Says if a change was asked for by our own page, and not by another site that is open beside it."""
        strOrigin = objRequest.headers.get("Origin", "")
        blnSame = not strOrigin or urlsplit(strOrigin).netloc.lower() == objRequest.host.lower()
        blnFetched = objRequest.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
        return blnSame and blnFetched and objRequest.headers.get(MARK) == "1"

    def _safe(self, objRequest: web.Request) -> bool:
        """Says if the visitor's browser uses https, here or up to a program that passes it on."""
        strWay = objRequest.headers.get("X-Forwarded-Proto", "") if self.trusted(plain(objRequest.remote or "")) else ""
        return self.objHost.options.blnSecure or strWay.lower() == "https"

    def _cookie(self, objRequest: web.Request) -> str:
        """The name of the cookie. The prefix makes the browser guard it more strictly, but only works with https."""
        return "__Host-visit" if self._safe(objRequest) else "visit"

    async def _caller(self, objRequest: web.Request) -> Caller | None:
        """Who is signed in here."""
        objOptions = self.objHost.options
        if strKey := objRequest.headers.get("Authorization", ""):
            return await self._manager(objRequest, strKey)
        tupFound = await asyncio.to_thread(
            self.objHost.objPeople.visit,
            objRequest.cookies.get(self._cookie(objRequest), ""),
            objOptions.intStayDays * 86400.0,
            objOptions.intIdleHours * 3600.0,
        )
        if tupFound is None:
            return None
        objMember, objVisit = tupFound
        return Caller(objMember, objVisit, self.objHost.person(objMember), objRequest[ADDRESS])

    async def _manager(self, objRequest: web.Request, strKey: str) -> Caller | None:
        """Another manager that shows its key. It shows it every time, so nothing has to be proved again."""
        objHost, objAddress = self.objHost, objRequest[ADDRESS]
        if not objHost.options.blnManagers:
            return None
        strId, strSecret = read_key_line(strKey)
        objManager = await asyncio.to_thread(objHost.objManagers.recognize, strId, strSecret, str(objAddress))
        if objManager is None:
            await asyncio.to_thread(objHost.objShield.wrong, objAddress, "")
            return None
        objVisit = people.Visit(
            objManager.strId, objManager.strId, "Another manager", str(objAddress), dblProved=time.time()
        )
        return Caller(objManager, objVisit, objHost.person(objManager), objAddress)

    async def _asked(self, objRequest: web.Request) -> dict[str, Any]:
        """What came along with a question."""
        if objRequest.method in ("GET", "HEAD", "PUT"):
            return dict(objRequest.query)
        if objRequest.content_type != "application/json":
            raise SiteError("That was not understood.")
        try:
            varValue = await asyncio.wait_for(objRequest.json(), 30)
        except (ValueError, RecursionError, TimeoutError) as excError:
            raise SiteError("That was not understood.") from excError
        return varValue if isinstance(varValue, dict) else {}

    def _allowed(self, objCaller: Caller | None, objRoute: Route) -> Caller:
        """Stops here when somebody is not signed in or may not do this."""
        if objCaller is None:
            raise web.HTTPUnauthorized(reason="Sign in first.")
        objOptions = self.objHost.options
        if (
            objOptions.strTwoStep == "needed"
            and not objCaller.linked
            and not objCaller.objMember.two_step
            and not objRoute.strPath.startswith("/api/me")
        ):
            raise NotAllowed("This site needs two-step sign-in. Set it up first.")
        if objRoute.strRight:
            objCaller.objPerson.need(objRoute.strRight)
        if objRoute.strPage in objOptions.lstHidden and objRoute.strPage:
            raise NotAllowed("This page is turned off on this site.")
        return objCaller

    def _answer(self, objRoute: Route) -> Handler:
        """Turns one of the routes into something aiohttp can call."""

        async def handler(objRequest: web.Request) -> web.StreamResponse:
            """Checks who asks, does it in another thread, and answers."""
            objCaller = self._allowed(await self._caller(objRequest), objRoute)
            if objRoute.blnProof and not objCaller.proved:
                return _said(401, "Type your password again.", prove=True)
            dicAsked = await self._asked(objRequest)
            varResult = await asyncio.to_thread(
                self.objHost.do, objCaller, lambda: objRoute.fncAnswer(self.objHost, objCaller, dicAsked)
            )
            if isinstance(varResult, Path):
                return self._to_keep(varResult)
            return web.json_response(varResult if varResult is not None else {})

        return handler

    @staticmethod
    def _to_keep(pthFile: Path) -> web.FileResponse:
        """A file that is saved, never shown. So a page that somebody uploaded cannot run here."""
        objAnswer = web.FileResponse(pthFile, chunk_size=CHUNK)
        objAnswer.headers["Content-Type"] = "application/octet-stream"
        strPlain = pthFile.name.encode("ascii", "replace").decode().replace("?", "_").replace('"', "_")
        strFull = quote(pthFile.name, safe="")
        objAnswer.headers["Content-Disposition"] = f"attachment; filename=\"{strPlain}\"; filename*=UTF-8''{strFull}"
        objAnswer.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return objAnswer

    # Signing in

    async def _hello(self, objRequest: web.Request) -> web.Response:
        """What the first page needs before anybody is signed in. It says as little as it can."""
        objOptions, objNow = self.objHost.options, self.objEngine.objSnapshot
        dicSaid: dict[str, Any] = {
            "title": self.objHost.title,
            "welcome": objOptions.strWelcome,
            "landscape": self.objEngine.settings.objInterface.strLandscape,
            "picture": bool(objOptions.strPicture.strip()),
            "signed": await self._caller(objRequest) is not None,
            "empty": not self.objHost.objPeople.everyone(),
        }
        if objOptions.blnPublic:
            objMetrics = objNow.objMetrics
            dicSaid["public"] = {
                "up": objNow.running and objMetrics is not None,
                "players": objMetrics.intPlayers if objMetrics else 0,
                "most": objMetrics.intMaxPlayers if objMetrics else 0,
                "day": objMetrics.intDays if objMetrics else 0,
            }
        return web.json_response(dicSaid)

    async def _sign_in(self, objRequest: web.Request) -> web.Response:
        """Checks a name and a password, and a code when the account has one."""
        dicAsked, objAddress = await self._asked(objRequest), objRequest[ADDRESS]
        strName, strPassword = str(dicAsked.get("name", ""))[:100], str(dicAsked.get("password", ""))[: people.LONGEST + 1]
        objHost = self.objHost
        blnKnown = objHost.objPeople.knows(strName, objRequest.cookies.get(f"{self._cookie(objRequest)}-known", ""))
        objVerdict = objHost.objShield.may_try(strName, blnKnown)
        if objVerdict.intStatus:
            return _said(objVerdict.intStatus, objVerdict.strWords, wait=round(objVerdict.dblWait))
        strCode = str(dicAsked.get("code", ""))[:20]
        objMember, blnCode = await asyncio.to_thread(objHost.objPeople.check, strName, strPassword, strCode)
        if blnCode:
            return web.json_response({"code": True})
        if objMember is None:
            await asyncio.to_thread(objHost.objShield.wrong, objAddress, strName)
            self.objEngine.announce_event(
                Kind.SIGN_IN, "Wrong sign-in on the control site", f"{strName[:40]!r} from {objAddress}", Level.WARNING
            )
            return _said(403, "The name, the password or the code is not right.")
        return await self._signed_in(objRequest, objMember)

    async def _signed_in(self, objRequest: web.Request, objMember: people.Member) -> web.Response:
        """Gives the browser its cookie."""
        objHost, objAddress = self.objHost, objRequest[ADDRESS]
        strBrowser = browser_name(objRequest.headers.get("User-Agent", ""))
        objHost.objShield.right(objAddress, objMember.strName)
        blnNew = objHost.objPeople.from_new_place(objMember, strBrowser, str(objAddress))
        strSecret = await asyncio.to_thread(objHost.objPeople.sign_in, objMember, strBrowser, str(objAddress))
        self.objEngine.announce_event(
            Kind.SIGN_IN, f"{objMember.strName} signed in on the control site", f"{strBrowser}, from {objAddress}"
        )
        if blnNew and self.objEngine.objFeatures.is_on("protection_watch") and self.objEngine.settings.objWatch.blnPlaces:
            self.objEngine.announce_event(
                Kind.WATCH,
                f"{objMember.strName} signed in from a new place",
                f"{strBrowser}, from {objAddress}. Browser and network are both new. If it was somebody else, stop the "
                "account on the control site's page and set a new password.",
                Level.WARNING,
            )
        objAnswer = web.json_response({"signed": True})
        dicCookie: dict[str, Any] = {
            "secure": self._safe(objRequest),
            "httponly": True,
            "samesite": "Strict",
            "path": "/",
        }
        objAnswer.set_cookie(self._cookie(objRequest), strSecret, max_age=objHost.options.intStayDays * 86400, **dicCookie)
        # Says only that somebody signed in here before, so an attacker cannot keep them from trying.
        strKnown = objHost.objPeople.known_mark(objMember)
        objAnswer.set_cookie(f"{self._cookie(objRequest)}-known", strKnown, max_age=365 * 86400, **dicCookie)
        return objAnswer

    async def _sign_out(self, objRequest: web.Request) -> web.Response:
        """Ends this sign-in."""
        objCaller = await self._caller(objRequest)
        if objCaller is not None:
            await asyncio.to_thread(self.objHost.objPeople.sign_out, objCaller.objVisit.strMark)
        objAnswer = web.json_response({})
        objAnswer.del_cookie(
            self._cookie(objRequest), path="/", secure=self._safe(objRequest), httponly=True, samesite="Strict"
        )
        return objAnswer

    async def _invitation(self, objRequest: web.Request) -> web.Response:
        """Whose invitation this is."""
        strInvite = str((await self._asked(objRequest)).get("invite", ""))[:100]
        try:
            objMember = await asyncio.to_thread(self.objHost.objPeople.invited, strInvite)
        except SiteError:
            await asyncio.to_thread(self.objHost.objShield.wrong, objRequest[ADDRESS], "")
            raise
        return web.json_response({"name": objMember.strName})

    async def _accept(self, objRequest: web.Request) -> web.Response:
        """Somebody answers an invitation with a password, and is signed in."""
        dicAsked = await self._asked(objRequest)
        strInvite, strPassword = str(dicAsked.get("invite", ""))[:100], str(dicAsked.get("password", ""))[:1000]
        objMember = await asyncio.to_thread(self.objHost.objPeople.accept, strInvite, strPassword)
        return await self._signed_in(objRequest, objMember)

    async def _prove(self, objRequest: web.Request) -> web.Response:
        """The password once more, before something important."""
        objCaller = await self._caller(objRequest)
        if objCaller is None:
            raise web.HTTPUnauthorized(reason="Sign in first.")
        strPassword = str((await self._asked(objRequest)).get("password", ""))[: people.LONGEST + 1]
        if not await asyncio.to_thread(self.objHost.objPeople.prove_again, objCaller.objVisit, strPassword):
            await asyncio.to_thread(self.objHost.objShield.wrong, objCaller.objAddress, objCaller.objMember.strName)
            return _said(403, "The password is not right.")
        return web.json_response({})

    # Other managers

    async def _link_proof(self, objRequest: web.Request) -> web.Response:
        """Shows another manager that this is the computer its code came from. It says nothing else."""
        dicAsked = await self._asked(objRequest)
        strId, strNonce = str(dicAsked.get("id", ""))[:40], str(dicAsked.get("nonce", ""))[:100]
        if not self.objHost.options.blnManagers:
            return _said(
                403, "This computer does not let other managers link to it. Turn that on under Remote control there."
            )
        if len(strNonce) < 16:
            raise SiteError("That was not understood.")
        return web.json_response({"proof": self.objHost.objManagers.proof(strId, strNonce, self._strSeal)})

    async def _link_accept(self, objRequest: web.Request) -> web.Response:
        """Links another manager that has a code from this computer."""
        dicAsked, objAddress = await self._asked(objRequest), objRequest[ADDRESS]
        if not self.objHost.options.blnManagers:
            return _said(403, "This computer does not let other managers link to it.")
        strId, strSecret, strName, strVersion = (
            str(dicAsked.get(strOne, ""))[:100] for strOne in ("id", "secret", "name", "version")
        )
        try:
            objManager, strKey = await asyncio.to_thread(
                self.objHost.objManagers.accept, strId, strSecret, strName, str(objAddress), strVersion
            )
        except SiteError:
            await asyncio.to_thread(self.objHost.objShield.wrong, objAddress, "")
            raise
        self.objEngine.announce_event(
            Kind.PERSON,
            f"{objManager.strName} is linked to this manager",
            f"From {objAddress}. It may do: {self.objHost.role_name(objManager.strRole)}",
        )
        return web.json_response({"id": objManager.strId, "key": strKey, "title": self.objHost.title})

    # News

    async def _live(self, objRequest: web.Request) -> web.StreamResponse:
        """A connection that stays open and brings every change."""
        objCaller = self._allowed(await self._caller(objRequest), Route("GET", "/api/live", lambda *_: None))
        objAnswer = web.StreamResponse()
        objAnswer.headers["Content-Type"] = "text/event-stream"
        # Some programs that pass visitors on would otherwise keep everything until the end.
        objAnswer.headers["X-Accel-Buffering"] = "no"
        self._add_headers(objRequest, objAnswer)
        lstPages = self.objHost.pages(objCaller.objPerson)
        blnLog = objRequest.query.get("log") == "1" and "console" in lstPages
        # Somebody who closes the page cuts the connection. That is how it ends, and nothing is wrong then.
        with contextlib.suppress(ConnectionResetError), self.objLive.listen(objCaller, blnLog=blnLog) as objEar:
            await objAnswer.prepare(objRequest)
            dblChecked = dblSent = time.monotonic()
            while not (self._objEnd and self._objEnd.is_set()):
                varNews = None
                with contextlib.suppress(TimeoutError):
                    varNews = await asyncio.wait_for(objEar.objLine.get(), CHECK_EVERY)
                # Also while there is always something new: whoever was signed out or kept out hears nothing more.
                if (dblNow := time.monotonic()) - dblChecked >= CHECK_EVERY:
                    if await self._caller(objRequest) is None:
                        break
                    dblChecked = dblNow
                if varNews:
                    strData = json.dumps(varNews[1], ensure_ascii=False)
                    await objAnswer.write(f"event: {varNews[0]}\ndata: {strData}\n\n".encode())
                elif dblNow - dblSent >= STILL_HERE:
                    await objAnswer.write(b": still here\n\n")  # Shows that the connection still works.
                else:
                    continue
                dblSent = dblNow
        return objAnswer

    # Uploads

    async def _upload(self, objRequest: web.Request, blnMod: bool) -> web.Response:
        """Takes a file in piece by piece. Nothing can use it until all of it arrived and was looked at."""
        strRight, strPage = ("mods", "mods") if blnMod else ("files_add", "files")
        objCaller = self._allowed(await self._caller(objRequest), Route("PUT", "", lambda *_: None, strRight, strPage))
        dicAsked, intSize = await self._asked(objRequest), objRequest.content_length or 0
        if objRequest.content_length is None:
            raise SiteError("The browser did not say how large the file is.")
        strName = Path(str(dicAsked.get("name", ""))).name[:200]
        pthTarget: Path | None = None
        if blnMod:
            if Path(strName).suffix.lower() not in archive.ENDINGS or intSize > 4 * 1024**3:
                raise SiteError("A mod is a .zip, .7z, .rar or .pak file of at most 4 GB.")
        else:
            pthTarget = await asyncio.to_thread(files.begin_upload, self.objHost, objCaller, dicAsked, intSize)
        pthPart = self.objHost.pthArriving / f"{uuid.uuid4().hex}{Path(strName).suffix.lower()[:10]}"
        objTask = Task(strName)
        objMeter = self.objEngine.objTransfers.watch(
            strName, "the control site", objTask, blnUp=True, strBy=objCaller.objPerson.strName
        )
        excProblem: BaseException | None = None
        try:
            await self._receive(objRequest, pthPart, intSize, objMeter, objTask)
            objMeter.checking()
            dicSaid = await asyncio.to_thread(self._arrived, objCaller, dicAsked, pthPart, strName, pthTarget)
            return web.json_response(dicSaid)
        except HeldBack as excError:
            excProblem = excError
            raise SiteError(str(excError)) from excError
        except BaseException as excError:
            excProblem = excError
            raise
        finally:
            self.objEngine.objTransfers.end(objMeter, excProblem)
            with contextlib.suppress(OSError):
                pthPart.unlink(missing_ok=True)

    @staticmethod
    async def _receive(objRequest: web.Request, pthPart: Path, intSize: int, objMeter: Any, objTask: Task) -> None:
        """Writes the bytes down as they come."""
        await asyncio.to_thread(pthPart.parent.mkdir, PRIVATE, True, True)
        objMeter.begin(0, intSize)
        intSeen = 0
        with await asyncio.to_thread(pthPart.open, "xb") as filPart:
            while True:
                bytPiece = await asyncio.wait_for(objRequest.content.read(CHUNK), 120)
                if not bytPiece:
                    break
                intSeen += len(bytPiece)
                if intSeen > intSize:
                    raise SiteError("More arrived than the browser said.")

                def keep(bytPiece: bytes = bytPiece) -> None:
                    """Writes one piece, as fast as the limit for transfers lets it."""
                    objTask.check()
                    objMeter.objGo.wait(600)
                    filPart.write(bytPiece)
                    objMeter.moved(len(bytPiece))

                await asyncio.to_thread(keep)
        if intSeen != intSize:
            raise SiteError("The upload was cut off. Try it again.")

    def _arrived(
        self, objCaller: Caller, dicAsked: dict[str, Any], pthPart: Path, strName: str, pthTarget: Path | None
    ) -> dict[str, str]:
        """Has the file looked at, and puts it where it belongs."""
        strFrom = objCaller.objPerson.strName
        self.objEngine.objTransfers.inspect(
            Arrival(pthPart, strName, strFrom, str(pthTarget) if pthTarget else "", "", strFrom)
        )
        if pthTarget is not None:
            return files.end_upload(self.objHost, objCaller, dicAsked, pthPart)
        # The name of a .pak file is the name of the mod, so it gets its own back in a folder of its own.
        pthFolder = pthPart.with_name(f"{secrets.token_hex(8)}-mod")
        pthNamed = pthFolder / Path(strName).name
        pthFolder.mkdir()
        try:
            pthPart.rename(pthNamed)
            return world.take_mod(self.objHost, objCaller, pthNamed)
        finally:
            pthNamed.unlink(missing_ok=True)
            pthFolder.rmdir()

    # Pages

    def _file(self, pthFolder: Path, strName: str, *, blnKeep: bool) -> web.StreamResponse:
        """One of the app's own files."""
        pthFile = pthFolder / strName
        strType = {**TYPES, ".ttf": "font/ttf"}.get(pthFile.suffix)
        if strName != Path(strName).name or strType is None or not pthFile.is_file():
            raise web.HTTPNotFound
        objAnswer = web.FileResponse(pthFile)
        objAnswer.headers["Content-Type"] = strType + ("; charset=utf-8" if strType.startswith("text/") else "")
        # Pages are asked for each time, so an update of the app counts at once.
        objAnswer.headers["Cache-Control"] = "public, max-age=604800" if blnKeep else "no-cache"
        return objAnswer

    async def _page(self, _objRequest: web.Request) -> web.StreamResponse:
        """The one page there is. Everything else happens inside it."""
        return self._file(self._pthPages, "index.html", blnKeep=False)

    async def _asset(self, objRequest: web.Request) -> web.StreamResponse:
        """The code and the looks of the page."""
        pthFolder = self._pthPages / "pages" if objRequest.path.startswith("/site/pages/") else self._pthPages
        return self._file(pthFolder, objRequest.match_info["name"], blnKeep=False)

    def _looks(self) -> tuple[Palette, Palette, str]:
        """The colors for a device in light and in dark, and "light" or "dark" when the theme has only that one."""
        objOptions, objApp = self.objHost.options, self.objEngine.settings.objInterface
        objFile = themefile.find(objOptions.strThemeFile or objApp.strThemeFile, self.objEngine.objPaths.themes)
        # A theme of its own brings its own color. Otherwise the site is as colorful as the app.
        strAccent = objOptions.strAccent or (colors.THEME if objOptions.strThemeFile else objApp.strAccent)
        objLight, objDark = (colors.look(blnDark, strAccent, objFile) for blnDark in (False, True))
        return objLight, objDark, objFile.only if objFile is not None else ""

    async def _theme(self, _objRequest: web.Request) -> web.Response:
        """The colors of the page. They hold nothing but colors, whatever a theme file says."""
        strSheet = themefile.style_sheet(*await asyncio.to_thread(self._looks))
        objAnswer = web.Response(text=strSheet, content_type="text/css", charset="utf-8")
        objAnswer.headers["Cache-Control"] = "no-cache"
        return objAnswer

    async def _shared(self, objRequest: web.Request) -> web.StreamResponse:
        """Fonts, icons and pictures, which the app itself uses too."""
        return self._file(asset(objRequest.path.split("/")[1]), objRequest.match_info["name"], blnKeep=True)

    async def _words(self, objRequest: web.Request) -> web.StreamResponse:
        """The words of one language. What somebody on this computer put right by hand counts first."""
        strCode = objRequest.match_info["name"].removesuffix(".json")
        if strCode not in language.NAMES:
            raise web.HTTPNotFound
        dicTexts = await asyncio.to_thread(language.texts, strCode, self.objEngine.objPaths.languages)
        objAnswer = web.json_response(dicTexts)
        objAnswer.headers["Cache-Control"] = "no-cache"
        objAnswer.enable_compression()
        return objAnswer

    async def _picture(self, _objRequest: web.Request) -> web.StreamResponse:
        """The picture the user chose for the site."""
        pthPicture = Path(self.objHost.options.strPicture.strip() or "none")
        if pthPicture.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not pthPicture.is_file():
            raise web.HTTPNotFound
        objAnswer = web.FileResponse(pthPicture)
        objAnswer.headers["Content-Type"] = TYPES.get(pthPicture.suffix.lower(), "image/jpeg")
        objAnswer.headers["Cache-Control"] = "no-cache"
        return objAnswer

    async def _manifest(self, _objRequest: web.Request) -> web.Response:
        """Lets a phone keep the site as an app."""
        objLight, objDark, strOnly = await asyncio.to_thread(self._looks)
        strWindow = (objLight if strOnly == "light" else objDark).window
        dicAbout = {
            "name": self.objHost.title,
            "short_name": self.objHost.title[:12],
            "start_url": "/",
            "display": "standalone",
            "background_color": strWindow,
            "theme_color": strWindow,
            "icons": [{"src": "/images/mark.png", "sizes": "any", "type": "image/png"}],
        }
        return web.json_response(dicAbout, content_type="application/manifest+json")

    async def _robots(self, _objRequest: web.Request) -> web.Response:
        """Search engines stay out."""
        return web.Response(text="User-agent: *\nDisallow: /\n")

    async def _plugin(self, objRequest: web.Request) -> web.StreamResponse:
        """A file of a plug-in, which can only run in its closed frame.

        A closed frame sends no cookie, so its files are open to whoever can reach the site. They hold no secrets.
        """
        strId = objRequest.match_info["id"]
        if f"plugin:{strId}" in self.objHost.options.lstHidden:
            raise web.HTTPNotFound
        try:
            pthFile, strType = await asyncio.to_thread(self.objHost.objPlugins.file, strId, objRequest.match_info["place"])
        except SiteError as excError:
            raise web.HTTPNotFound from excError
        objAnswer = web.FileResponse(pthFile)
        objAnswer.headers["Content-Type"] = strType + ("; charset=utf-8" if strType.startswith("text/") else "")
        strPlace = (
            f"{'https' if self.objHost.options.blnSecure else objRequest.scheme}://{objRequest.host}/plug-ins/{strId}/"
        )
        objAnswer.headers["Content-Security-Policy"] = PLUGIN_RULES.format(strPlace)
        objAnswer.headers["Cache-Control"] = "no-cache"
        # The frame has no address of its own, so its code counts as coming from somewhere else.
        objAnswer.headers["Access-Control-Allow-Origin"] = "*"
        return objAnswer
