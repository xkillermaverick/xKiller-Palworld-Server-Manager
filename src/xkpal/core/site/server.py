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
import ssl
import threading
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from aiohttp import web

from .. import account, free
from ..access import NotAllowed
from ..actions import TROUBLE
from ..hosting.door import OWN
from ..linked.code import read_key_line
from . import acting, below, certificate, people
from .answering import ADDRESS, answered, said
from .answers import END_LOOK, Route, for_every_server, routes
from .company import CompanyDoor
from .connection import Connection
from .home import Home
from .host import Caller, Host
from .live import Live
from .numbers import Numbers
from .pages import Pages
from .passing import Passing
from .people import SiteError
from .second import WAITS
from .shield import Address, inside, networks, plain
from .shopdoor import PLACE, ShopDoor
from .signing import Signing
from .uploads import Uploads

logApp = logging.getLogger(__name__)

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]

CHECK_EVERY = 5.0  # Seconds until an open page is asked again if its sign-in still counts.
STILL_HERE = 20.0  # Seconds of silence after which an open page hears that it is still connected.
BODY_LIMIT = 256 * 1024
CHUNK = 1024 * 1024
PASSED_ON = ("X-Forwarded-For", "Forwarded", "CF-Connecting-IP", "X-Real-IP")
MARK = "X-Palworld-Site"
# Only files of this site itself are ever loaded, and nothing on another site can show it in a frame.
RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; "
    "connect-src 'self'; frame-src 'self'; manifest-src 'self'; form-action 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; require-trusted-types-for 'script'; trusted-types 'none'"
)


class Once(web.FileResponse):
    """A file that was only made for this answer. It is gone as soon as it was sent."""

    async def prepare(self, objRequest: web.BaseRequest) -> Any:
        """Sends it, and deletes it also when the connection broke off."""
        try:
            return await super().prepare(objRequest)
        finally:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(self._path.unlink, True)


class Server:
    """The site as browsers see it."""

    def __init__(self, objHost: Host) -> None:
        """Nothing is open until start is called."""
        self.objHost = objHost
        self.objEngine = objHost.objEngine
        self.dicConnections: Counter[str] = Counter()
        self.strProblem = ""
        self.pthCertificate: Path | None = None
        self.strSeal = ""
        self.intPort = 0
        # A second way in, only for the program behind the address on the internet. Visitors who come here are told apart
        # from everybody else for certain, and no other setting is needed for it.
        self.intDoorPort = 0
        # The port that is being opened besides the main one, so that the words about a problem name the right one.
        self._intTrying = 0
        self._lstProxies = networks(objHost.options.lstProxies)
        self._objLoop: asyncio.AbstractEventLoop | None = None
        self._objEnd: asyncio.Event | None = None
        self._thrWorker: threading.Thread | None = None
        self._objReady = threading.Event()
        self.objLive = Live(objHost)
        self.objPages, self.objHome = Pages(self), Home(self)
        # What is about a server, and not about this website.
        self._lstServerRoutes = for_every_server()
        self.objSigning, self._objUploads, self._objPassing = Signing(self), Uploads(self), Passing(self)
        self._objShopDoor, self._objCompanyDoor = ShopDoor(self), CompanyDoor(self)
        self._objNumbers = Numbers(self)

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
            logApp.warning("The control panel could not open: %s", excError)
        except Exception:
            self.strProblem = "The site stopped because of a mistake in this app. The app's log says more."
            logApp.exception("The control panel failed")
        finally:
            self._objReady.set()

    def _words_for(self, excError: Exception) -> str:
        """Says what is wrong in a way that helps."""
        if isinstance(excError, certificate.CertificateError):
            return str(excError)
        intPort = self._intTrying or self.objHost.options.intPort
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
        self.strSeal = certificate.fingerprint(self.pthCertificate).replace(":", "").lower()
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
        objSide: asyncio.Server | None = None
        if self.objHost.options.strDoor:
            fncTalk = objRunner.server
            assert fncTalk is not None
            # A web server of the user has the port in its settings, so that one stays the same.
            self._intTrying = self.objHost.options.intOwnPort if self.objHost.options.strDoor == OWN else 0
            objSide = await self._objLoop.create_server(
                lambda: Connection(self, fncTalk()), host="127.0.0.1", port=self._intTrying
            )
            self.intDoorPort = objSide.sockets[0].getsockname()[1]
        self.objLive.begin()
        self._objReady.set()
        try:
            await self._objEnd.wait()
        finally:
            self.objLive.end()
            self.objHome.objValues.end()
            self.objSigning.end()
            await self._objPassing.end()
            objDoor.close()
            if objSide is not None:
                objSide.close()
            await objRunner.cleanup()

    async def _open_door(self, objRunner: web.AppRunner, blnHere: bool, objContext: ssl.SSLContext | None) -> asyncio.Server:
        """Opens the port. A computer without IPv6 only gets the other one."""
        objLoop, intPort = asyncio.get_running_loop(), self.objHost.options.intPort
        assert objRunner.server is not None
        fncTalk = objRunner.server
        fncOpen = functools.partial(
            objLoop.create_server,
            lambda: Connection(self, fncTalk()),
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
        objRouter.add_get("/api/live", self._live)
        for objPart in (
            self.objPages,
            self.objHome,
            self.objSigning,
            self._objUploads,
            self._objPassing,
            self._objShopDoor,
            self._objCompanyDoor,
            self._objNumbers,
        ):
            objPart.add_routes(objRouter)

    # Who asks

    def trusted(self, objAddress: Address | None) -> bool:
        """Says if this is a program that the user lets pass visitors on."""
        return objAddress is not None and inside(objAddress, self._lstProxies)

    def at_door(self, objTransport: asyncio.BaseTransport | None) -> bool:
        """Says if a connection comes from the program behind the address on the internet."""
        tupHere = objTransport.get_extra_info("sockname") if objTransport is not None and self.intDoorPort else None
        return bool(tupHere) and tupHere[1] == self.intDoorPort

    def passed_on(self, objRequest: web.Request) -> bool:
        """Says if somebody trustworthy passes this visitor on."""
        return self.at_door(objRequest.transport) or self.trusted(plain(objRequest.remote or ""))

    def below(self, objRequest: web.Request) -> str:
        """The path of another web server that the visitor sees this site under. Usually there is none."""
        return below.path(objRequest.headers.get(below.HEADER, "")) if self.passed_on(objRequest) else ""

    def _where_from(self, objRequest: web.Request) -> tuple[Address | None, str]:
        """The address of the visitor and the country, if somebody trustworthy says so."""
        objNear, blnDoor = plain(objRequest.remote or ""), self.at_door(objRequest.transport)
        if not blnDoor and not self.trusted(objNear):
            return objNear, ""
        strCountry = objRequest.headers.get("CF-IPCountry", "")[:2].upper()
        # The last address in the line that is not one of ours. Whatever stands before it, anybody can make up.
        for strOne in reversed(objRequest.headers.get("X-Forwarded-For", "").split(",")):
            objOne = plain(strOne.strip())
            if objOne is None:
                break
            if not self.trusted(objOne) and not (blnDoor and objOne.is_loopback):
                return objOne, strCountry
        if blnDoor:
            return None, ""  # It always says who it is for. Another program on this computer does not get in here.
        return plain(objRequest.headers.get("X-Real-IP", "").strip()) or objNear, strCountry

    async def _check(self, objRequest: web.Request, fncHandler: Handler) -> web.StreamResponse:
        """The checks for every request, and the headers of every answer."""
        try:
            objAnswer = await self._looked_at(objRequest, fncHandler)
        except web.HTTPException as excError:
            objAnswer = said(excError.status, "There is nothing here." if excError.status == 404 else excError.reason)
        except (NotAllowed, SiteError) as excError:
            objAnswer = said(403 if isinstance(excError, NotAllowed) else 400, str(excError))
        except (ConnectionError, asyncio.CancelledError):
            raise
        except TROUBLE as excError:
            objAnswer = said(409, str(excError) or "That did not work.")
        except Exception:
            # Written with quotes, so that an address with a line break in it cannot make up a line of the log.
            logApp.exception("The control panel could not answer %r", objRequest.path)
            objAnswer = said(500, "That did not work. The app's log says more.")
        if not objAnswer.prepared:
            self.add_headers(objRequest, objAnswer)
            if strPath := self.below(objRequest):
                below.give_back(objAnswer, strPath)
        return objAnswer

    def add_headers(self, objRequest: web.Request, objAnswer: web.StreamResponse) -> None:
        """What every answer tells the browser to refuse."""
        dicHeaders = objAnswer.headers
        dicHeaders.setdefault("Content-Security-Policy", RULES)
        dicHeaders.setdefault("Cache-Control", "no-store")
        dicHeaders["X-Content-Type-Options"] = "nosniff"
        dicHeaders["Referrer-Policy"] = "no-referrer"
        dicHeaders["Cross-Origin-Opener-Policy"] = "same-origin"
        dicHeaders["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        dicHeaders.setdefault("X-Robots-Tag", "noindex, nofollow")
        dicHeaders["Server"] = "Palworld"
        if not objRequest.path.startswith("/plug-ins/"):
            dicHeaders.setdefault("X-Frame-Options", "DENY")
            dicHeaders["Cross-Origin-Resource-Policy"] = "same-origin"
        # Only with a certificate that browsers trust. With the app's own it could lock the user out of this address.
        if self.objHost.options.strCertificate.strip() and self.objHost.options.blnSecure:
            dicHeaders["Strict-Transport-Security"] = "max-age=31536000"

    async def _looked_at(self, objRequest: web.Request, fncHandler: Handler) -> web.StreamResponse:
        """Address, name, origin: whoever fails one of these gets no further."""
        objAddress, strCountry = self._where_from(objRequest)
        if objAddress is None:
            return said(403, "This site does not know where you are.")
        if not self.passed_on(objRequest) and any(strOne in objRequest.headers for strOne in PASSED_ON):
            # Otherwise every visitor would count as this computer itself, which is never blocked.
            return said(
                403,
                f"A program at {objRequest.remote} passes visitors on to this site, but the site was not told to trust it. "
                "Add that address in the app, under Remote control.",
            )
        objVerdict = await asyncio.to_thread(
            self.objHost.objShield.look,
            objAddress,
            objRequest.raw_path,
            strCountry,
            blnDoor=self.at_door(objRequest.transport),
        )
        if objVerdict.intStatus:
            objAnswer = said(objVerdict.intStatus, objVerdict.strWords, wait=round(objVerdict.dblWait))
            if objVerdict.dblWait:
                objAnswer.headers["Retry-After"] = str(round(objVerdict.dblWait) + 1)
            return objAnswer
        strName = (urlsplit(f"//{objRequest.host}").hostname or "") if objRequest.host else ""
        if not self.objHost.knows(strName):
            return said(421, f"This site does not know the name {strName[:100]}. Add it in the app, under Remote control.")
        # A shop has no page of ours. It signs every message instead, and gets nothing without that.
        blnShop = objRequest.path.startswith(PLACE)
        if objRequest.method not in ("GET", "HEAD") and not blnShop and not self._from_our_page(objRequest):
            return said(403, "This was not asked for by a page of this site.")
        objRequest[ADDRESS] = objAddress
        return await fncHandler(objRequest)

    def _from_our_page(self, objRequest: web.Request) -> bool:
        """Says if a change was asked for by our own page, and not by another site that is open beside it."""
        strOrigin = objRequest.headers.get("Origin", "")
        blnSame = not strOrigin or urlsplit(strOrigin).netloc.lower() == objRequest.host.lower()
        blnFetched = objRequest.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
        return blnSame and blnFetched and objRequest.headers.get(MARK) == "1"

    def safe(self, objRequest: web.Request) -> bool:
        """Says if the visitor's browser uses https, here or up to a program that passes it on."""
        strWay = objRequest.headers.get("X-Forwarded-Proto", "") if self.passed_on(objRequest) else ""
        return strWay.lower() == "https" or (self.objHost.options.blnSecure and not self.at_door(objRequest.transport))

    def near(self, objRequest: web.Request) -> bool:
        """Says if the browser is on this computer. A program that passes visitors on is here too, but it says so."""
        objNear = plain(objRequest.remote or "")
        blnPassed = any(strName in objRequest.headers for strName in ("X-Forwarded-For", "X-Real-IP", "Forwarded", "Via"))
        blnPassed = blnPassed or "CF-Ray" in objRequest.headers or self.at_door(objRequest.transport)
        return objNear is not None and objNear.is_loopback and not blnPassed

    def cookie(self, objRequest: web.Request) -> str:
        """The name of the cookie. The prefix makes the browser guard it more strictly, but only works with https."""
        return "__Host-visit" if self.safe(objRequest) else "visit"

    async def caller(self, objRequest: web.Request) -> Caller | None:
        """Who is signed in here."""
        objOptions = self.objHost.options
        if strKey := objRequest.headers.get("Authorization", ""):
            return await self._manager(objRequest, strKey)
        strSecret = objRequest.cookies.get(self.cookie(objRequest), "")
        if self.near(objRequest) and (objVisit := self.objHost.objHere.visit(strSecret)):
            objMember = self._shown_as(self.objHost.objHere.objMember, objVisit)
            return Caller(objMember, objVisit, self.objHost.person(objMember), objRequest[ADDRESS])
        tupFound = await asyncio.to_thread(
            self.objHost.objPeople.visit,
            strSecret,
            objOptions.intStayDays * 86400.0,
            objOptions.intIdleHours * 3600.0,
        )
        if tupFound is None:
            return None
        objMember, objVisit = self._shown_as(*tupFound), tupFound[1]
        return Caller(objMember, objVisit, self.objHost.person(objMember), objRequest[ADDRESS])

    def _shown_as(self, objMember: people.Member, objVisit: people.Visit) -> people.Member:
        """The customer whose view is shown, as long as both are still there and the other one may manage people."""
        if not objVisit.strAs:
            return objMember
        objShown = next((objOne for objOne in self.objHost.objPeople.everyone() if objOne.strId == objVisit.strAs), None)
        if objShown is not None and objShown.strCustomer and self.objHost.person(objMember).may("people"):
            return objShown
        objVisit.strAs = ""
        return objMember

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
        objHost.objShield.uncount(objAddress)
        if strNote := objRequest.headers.get(acting.HEADER, ""):
            objManager = acting.read(objManager, strNote)
            if objManager is None:
                return None
        objVisit = people.Visit(
            objManager.strId, objManager.strId, "Another manager", str(objAddress), dblProved=time.time()
        )
        return Caller(objManager, objVisit, objHost.person(objManager), objAddress)

    async def asked(self, objRequest: web.Request) -> dict[str, Any]:
        """What came along with a question."""
        if objRequest.method in ("GET", "HEAD", "PUT"):
            return dict(objRequest.query)
        if objRequest.content_type != "application/json":
            raise SiteError("That was not understood.")
        try:
            bytAsked = await asyncio.wait_for(objRequest.read(), 30)
            varValue = json.loads(below.take_away(bytAsked, strPath) if (strPath := self.below(objRequest)) else bytAsked)
        except (ValueError, RecursionError, TimeoutError) as excError:
            raise SiteError("That was not understood.") from excError
        return varValue if isinstance(varValue, dict) else {}

    def allowed(self, objCaller: Caller | None, objRoute: Route) -> Caller:
        """Stops here when somebody is not signed in or may not do this."""
        if objCaller is None:
            raise web.HTTPUnauthorized(reason="Sign in first.")
        objOptions = self.objHost.options
        if objCaller.looking and objRoute.strPath != END_LOOK:
            # The customer's password, devices and friends are nobody else's business.
            if objRoute.strWay != "GET" or objRoute.strPath.startswith("/api/me/"):
                raise NotAllowed("You only look at this as a customer. Nothing can be changed.")
        elif (
            objOptions.strTwoStep == "needed"
            and not objCaller.linked
            and not objCaller.here
            and not objCaller.objMember.two_step
            and not objCaller.objVisit.blnCompany
            and not objRoute.strPath.startswith("/api/me")
        ):
            raise NotAllowed("This site needs two-step sign-in. Set it up first.")
        if objRoute.strRight:
            objCaller.objPerson.need(objRoute.strRight)
        if objRoute.strPage in objOptions.lstHidden and objRoute.strPage:
            raise NotAllowed("This page is turned off on this site.")
        strSwitch = free.switch_of(objRoute.strPage)
        if strSwitch and (strRefusal := account.refusal(self.objEngine, strSwitch)):
            raise NotAllowed(strRefusal)
        return objCaller

    def _answer(self, objRoute: Route) -> Handler:
        """Turns one of the routes into something aiohttp can call."""
        blnServer = objRoute in self._lstServerRoutes

        async def handler(objRequest: web.Request) -> web.StreamResponse:
            """Checks who asks, does it in another thread, and answers."""
            objCaller = self.allowed(await self.caller(objRequest), objRoute)
            strOwn = self.objHost.objShares.strOwn
            blnChange = bool(objCaller.objMember.strCustomer) and blnServer and objRoute.strWay != "GET"
            if blnChange and self.objHost.objShares.on(objCaller.objMember, strOwn).strPaused:
                raise NotAllowed("This server is paused.")
            if objRoute.blnProof and not objCaller.proved:
                return said(401, "Type your password again.", prove=True, company=objCaller.objVisit.blnCompany)
            dicAsked = await self.asked(objRequest)
            if await asyncio.to_thread(self.objHost.objSecond.waits, objCaller, objRoute, strOwn, dicAsked):
                return answered({"waits": True, "said": WAITS})
            varResult = await asyncio.to_thread(
                self.objHost.do, objCaller, lambda: objRoute.fncAnswer(self.objHost, objCaller, dicAsked)
            )
            if isinstance(varResult, Path):
                return self._to_keep(varResult, blnOnce=varResult.parent == self.objHost.pthArriving)
            return answered(varResult if varResult is not None else {})

        return handler

    @staticmethod
    def _to_keep(pthFile: Path, *, blnOnce: bool = False) -> web.FileResponse:
        """A file that is saved, never shown. So a page that somebody uploaded cannot run here."""
        objAnswer = (Once if blnOnce else web.FileResponse)(pthFile, chunk_size=CHUNK)
        objAnswer.headers["Content-Type"] = "application/octet-stream"
        strPlain = pthFile.name.encode("ascii", "replace").decode().replace("?", "_").replace('"', "_")
        strFull = quote(pthFile.name, safe="")
        objAnswer.headers["Content-Disposition"] = f"attachment; filename=\"{strPlain}\"; filename*=UTF-8''{strFull}"
        objAnswer.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return objAnswer

    # News

    async def _live(self, objRequest: web.Request) -> web.StreamResponse:
        """A connection that stays open and brings every change."""
        objCaller = self.allowed(await self.caller(objRequest), Route("GET", "/api/live", lambda *_: None))
        objAnswer = web.StreamResponse()
        objAnswer.headers["Content-Type"] = "text/event-stream"
        # Some programs that pass visitors on would otherwise keep everything until the end.
        objAnswer.headers["X-Accel-Buffering"] = "no"
        self.add_headers(objRequest, objAnswer)
        lstPages = self.objHost.pages(objCaller.objPerson)
        blnLog = objRequest.query.get("log") == "1" and "console" in lstPages
        if objRequest.query.get("once") == "1":
            return self._live_once(objRequest, objCaller)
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
                    if await self.caller(objRequest) is None:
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

    def _live_once(self, objRequest: web.Request, objCaller: Caller) -> web.StreamResponse:
        """How things are now, for a browser behind a program that does not let an open connection through."""
        objAnswer = web.json_response(self.objLive.now(objCaller))
        self.add_headers(objRequest, objAnswer)
        return objAnswer
