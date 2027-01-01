"""Signing in to the site: passwords, codes, invitations, and the codes that link another manager.

Checking a password takes time and memory on purpose. So it has threads of its own, and nobody may ask for many checks at
once: neither can a flood of tries hold up the rest of the site, nor can tries that arrive together slip past the limit.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from aiohttp import web

from ..events import Kind, Level
from . import people
from .answering import ADDRESS, said
from .people import SiteError
from .shield import Address, Network, group

if TYPE_CHECKING:
    from .server import Server

TRIES_EACH = 2  # Checks that one address can have running at once.
TRIES_ALL = 16  # The same for everybody together.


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


class Signing:
    """Everything a visitor can ask before the site knows who it is."""

    def __init__(self, objServer: Server) -> None:
        """Nobody is trying yet."""
        self._objServer, self._objHost, self._objEngine = objServer, objServer.objHost, objServer.objEngine
        self._objThreads = ThreadPoolExecutor(2, "site-password")
        self._dicTrying: Counter[Network] = Counter()

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What can be asked for here."""
        objRouter.add_get("/api/hello", self._hello)
        objRouter.add_post("/api/sign-in", self._sign_in)
        objRouter.add_post("/api/sign-out", self._sign_out)
        objRouter.add_post("/api/here", self._here)
        objRouter.add_post("/api/invitation", self._invitation)
        objRouter.add_post("/api/accept", self._accept)
        objRouter.add_post("/api/prove", self._prove)
        objRouter.add_get("/api/link/proof", self._link_proof)
        objRouter.add_post("/api/link/accept", self._link_accept)

    def end(self) -> None:
        """Lets the threads go. A check that still waits is dropped."""
        self._objThreads.shutdown(wait=False, cancel_futures=True)

    @contextlib.contextmanager
    def _turn(self, objAddress: Address) -> Iterator[None]:
        """Keeps one place for a check, or refuses when this address or the whole site has too many running."""
        objGroup = group(objAddress)
        if self._dicTrying[objGroup] >= TRIES_EACH or self._dicTrying.total() >= TRIES_ALL:
            raise web.HTTPTooManyRequests(reason="Too many requests. Wait a moment.")
        self._dicTrying[objGroup] += 1
        try:
            yield
        finally:
            self._dicTrying[objGroup] -= 1
            if not self._dicTrying[objGroup]:
                del self._dicTrying[objGroup]

    async def _slow[T](self, fncCheck: Callable[..., T], *lstWith: Any) -> T:
        """Checks a password in one of the threads for that."""
        return await asyncio.get_running_loop().run_in_executor(self._objThreads, functools.partial(fncCheck, *lstWith))

    async def _hello(self, objRequest: web.Request) -> web.Response:
        """What the first page needs before anybody is signed in. It says as little as it can."""
        objOptions, objNow = self._objHost.options, self._objEngine.objSnapshot
        dicSaid: dict[str, Any] = {
            "title": self._objHost.sign,
            "welcome": objOptions.strWelcome,
            **await asyncio.to_thread(self._objHost.scenery),
            "picture": bool(objOptions.strPicture.strip()),
            "signed": await self._objServer.caller(objRequest) is not None,
            "empty": not self._objHost.objPeople.everyone(),
        }
        if self._objHost.objCompany.on:
            # The button for the accounts of a company, and what stands on it.
            dicSaid["company"] = {"name": self._objHost.objCompany.name}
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
        dicAsked, objAddress = await self._objServer.asked(objRequest), objRequest[ADDRESS]
        strName, strPassword = str(dicAsked.get("name", ""))[:100], str(dicAsked.get("password", ""))[: people.LONGEST + 1]
        objHost = self._objHost
        blnKnown = objHost.objPeople.knows(
            strName, objRequest.cookies.get(f"{self._objServer.cookie(objRequest)}-known", "")
        )
        objVerdict = objHost.objShield.may_try(strName, blnKnown)
        if objVerdict.intStatus:
            return said(objVerdict.intStatus, objVerdict.strWords, wait=round(objVerdict.dblWait))
        strCode = str(dicAsked.get("code", ""))[:20]
        with self._turn(objAddress):
            objMember, blnCode = await self._slow(objHost.objPeople.check, strName, strPassword, strCode)
            if objMember is None and not blnCode:
                await asyncio.to_thread(objHost.objShield.wrong, objAddress, strName)
        if blnCode:
            return web.json_response({"code": True})
        if objMember is None:
            self._objEngine.announce_event(
                Kind.SIGN_IN, "Wrong sign-in on the control panel", f"{strName[:40]!r} from {objAddress}", Level.WARNING
            )
            return said(403, "The name, the password or the code is not right.")
        return await self.let_in(objRequest, objMember)

    async def let_in(self, objRequest: web.Request, objMember: people.Member, *, blnCompany: bool = False) -> web.Response:
        """Gives the browser its cookie."""
        objHost, objAddress = self._objHost, objRequest[ADDRESS]
        strBrowser = browser_name(objRequest.headers.get("User-Agent", ""))
        objHost.objShield.right(objAddress, objMember.strName)
        blnNew = objHost.objPeople.from_new_place(objMember, strBrowser, str(objAddress))
        strSecret = await asyncio.to_thread(
            functools.partial(objHost.objPeople.sign_in, objMember, strBrowser, str(objAddress), blnCompany=blnCompany)
        )
        self._objEngine.announce_event(
            Kind.SIGN_IN, f"{objMember.strName} signed in on the control panel", f"{strBrowser}, from {objAddress}"
        )
        if blnNew and self._objEngine.objFeatures.is_on("protection_watch") and self._objEngine.settings.objWatch.blnPlaces:
            self._objEngine.announce_event(
                Kind.WATCH,
                f"{objMember.strName} signed in from a new place",
                f"{strBrowser}, from {objAddress}. Browser and network are both new. If it was somebody else, stop the "
                "account on the control panel's page and set a new password.",
                Level.WARNING,
            )
        objAnswer = web.json_response({"signed": True})
        dicCookie = self._cookie(objRequest)
        objAnswer.set_cookie(
            self._objServer.cookie(objRequest), strSecret, max_age=objHost.options.intStayDays * 86400, **dicCookie
        )
        # Says only that somebody signed in here before, so an attacker cannot keep them from trying.
        strKnown = objHost.objPeople.known_mark(objMember)
        objAnswer.set_cookie(f"{self._objServer.cookie(objRequest)}-known", strKnown, max_age=365 * 86400, **dicCookie)
        return objAnswer

    def _cookie(self, objRequest: web.Request) -> dict[str, Any]:
        """How a browser has to keep a cookie: for this site alone, and out of the reach of scripts."""
        return {"secure": self._objServer.safe(objRequest), "httponly": True, "samesite": "Strict", "path": "/"}

    async def _here(self, objRequest: web.Request) -> web.Response:
        """The app on this computer opened the browser, with a key that works once."""
        strKey, objAddress = str((await self._objServer.asked(objRequest)).get("key", ""))[:100], objRequest[ADDRESS]
        if not self._objServer.near(objRequest):
            raise SiteError("This link only works on the app's computer.")
        strBrowser = browser_name(objRequest.headers.get("User-Agent", ""))
        strSecret = self._objHost.objHere.sign_in(strKey, strBrowser, str(objAddress))
        objAnswer = web.json_response({"signed": True})
        # Without an age it ends with the browser.
        objAnswer.set_cookie(self._objServer.cookie(objRequest), strSecret, **self._cookie(objRequest))
        return objAnswer

    async def _sign_out(self, objRequest: web.Request) -> web.Response:
        """Ends this sign-in."""
        objCaller = await self._objServer.caller(objRequest)
        if objCaller is not None:
            self._objHost.objHere.sign_out(objCaller.objVisit.strMark)
            await asyncio.to_thread(self._objHost.objPeople.sign_out, objCaller.objVisit.strMark)
        objAnswer = web.json_response({})
        objAnswer.del_cookie(
            self._objServer.cookie(objRequest),
            path="/",
            secure=self._objServer.safe(objRequest),
            httponly=True,
            samesite="Strict",
        )
        return objAnswer

    async def _whose(self, objRequest: web.Request, strInvite: str) -> people.Member:
        """Whose invitation this is. A wrong one counts like a wrong sign-in."""
        try:
            return await asyncio.to_thread(self._objHost.objPeople.invited, strInvite)
        except SiteError:
            await asyncio.to_thread(self._objHost.objShield.wrong, objRequest[ADDRESS], "")
            raise

    async def _invitation(self, objRequest: web.Request) -> web.Response:
        """Greets somebody who opened an invitation."""
        strInvite = str((await self._objServer.asked(objRequest)).get("invite", ""))[:100]
        return web.json_response({"name": (await self._whose(objRequest, strInvite)).strName})

    async def _accept(self, objRequest: web.Request) -> web.Response:
        """Somebody answers an invitation with a password, and is signed in."""
        dicAsked = await self._objServer.asked(objRequest)
        strInvite, strPassword = str(dicAsked.get("invite", ""))[:100], str(dicAsked.get("password", ""))[:1000]
        await self._whose(objRequest, strInvite)
        with self._turn(objRequest[ADDRESS]):
            objMember = await self._slow(self._objHost.objPeople.accept, strInvite, strPassword)
        return await self.let_in(objRequest, objMember)

    async def _prove(self, objRequest: web.Request) -> web.Response:
        """The password once more, before something important."""
        objCaller = await self._objServer.caller(objRequest)
        if objCaller is None:
            raise web.HTTPUnauthorized(reason="Sign in first.")
        strPassword = str((await self._objServer.asked(objRequest)).get("password", ""))[: people.LONGEST + 1]
        with self._turn(objCaller.objAddress):
            blnRight = await self._slow(self._objHost.objPeople.prove_again, objCaller.objVisit, strPassword)
            if not blnRight:
                await asyncio.to_thread(self._objHost.objShield.wrong, objCaller.objAddress, objCaller.objMember.strName)
        if not blnRight:
            return said(403, "The password is not right.")
        return web.json_response({})

    # Other managers

    async def _link_proof(self, objRequest: web.Request) -> web.Response:
        """Shows another manager that this is the computer its code came from. It says nothing else."""
        dicAsked = await self._objServer.asked(objRequest)
        strId, strNonce = str(dicAsked.get("id", ""))[:40], str(dicAsked.get("nonce", ""))[:100]
        if not self._objHost.options.blnManagers:
            return said(
                403, "This computer does not let other managers link to it. Turn that on under Remote control there."
            )
        if len(strNonce) < 16:
            raise SiteError("That was not understood.")
        return web.json_response({"proof": self._objHost.objManagers.proof(strId, strNonce, self._objServer.strSeal)})

    async def _link_accept(self, objRequest: web.Request) -> web.Response:
        """Links another manager that has a code from this computer."""
        dicAsked, objAddress = await self._objServer.asked(objRequest), objRequest[ADDRESS]
        if not self._objHost.options.blnManagers:
            return said(403, "This computer does not let other managers link to it.")
        strId, strSecret, strName, strVersion = (
            str(dicAsked.get(strOne, ""))[:100] for strOne in ("id", "secret", "name", "version")
        )
        try:
            objManager, strKey = await asyncio.to_thread(
                self._objHost.objManagers.accept, strId, strSecret, strName, str(objAddress), strVersion
            )
        except SiteError:
            await asyncio.to_thread(self._objHost.objShield.wrong, objAddress, "")
            raise
        self._objEngine.announce_event(
            Kind.PERSON,
            f"{objManager.strName} is linked to this manager",
            f"From {objAddress}. Role: {self._objHost.role_name(objManager.strRole)}",
        )
        return web.json_response({"id": objManager.strId, "key": strKey, "title": self._objHost.title})
