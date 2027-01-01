"""The way from this website to the other servers. Whoever signed in here can use each server they may, on one page.

Every question is checked here first: who asks, if the server is theirs, and if they may do this. Then it goes on with a
note that says for whom. The other side checks the same again, so a mistake on one side alone lets nobody in.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import TYPE_CHECKING

import aiohttp
from aiohttp import web

from ..access import NotAllowed, Person
from ..linked.carry import carry
from ..linked.line import Reach
from . import acting
from .answering import answered, said
from .answers import Route, for_every_server
from .people import SiteError
from .second import WAITS

if TYPE_CHECKING:
    from .host import Caller
    from .server import Server


class Passing:
    """Passes questions on to the server they are about."""

    def __init__(self, objServer: Server) -> None:
        """Nothing is connected yet."""
        self._objServer, self._objShares = objServer, objServer.objHost.objShares
        # Accounts, files and the website are not in here. They stay where they are.
        self._dicKnown = {(objRoute.strWay, objRoute.strPath): objRoute for objRoute in for_every_server()}
        self._objSession: aiohttp.ClientSession | None = None

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """One address for each server. Behind it everything is called what it is called on that server."""
        objRouter.add_route("*", "/at/{server}/api/{rest:.*}", self._pass_on)

    async def end(self) -> None:
        """Closes what is still open."""
        if self._objSession is not None:
            await self._objSession.close()

    def _may(self, objCaller: Caller | None, strServer: str, objRoute: Route) -> Caller:
        """Stops here when somebody may not do this on that server. Gives the caller with the rights they have there."""
        if objCaller is not None:
            # A manager asks each of its servers itself. Passing its questions on would only make the way longer.
            if objCaller.linked:
                raise NotAllowed("You do not have permission to do that.")
            objShare = self._objShares.on(objCaller.objMember, strServer)
            if not objShare.setRights:
                raise NotAllowed("You cannot use this server.")
            if objShare.strPaused and objRoute.strWay != "GET":
                raise NotAllowed("This server is paused.")
            setRights = objShare.setRights
            if "console" in self._objServer.objHost.options.lstHidden:
                setRights -= {"command"}
            strName = self._objServer.objHost.who(objCaller.objMember)
            objCaller = replace(objCaller, objPerson=Person(strName, setRights, objShare.intPlayers))
        return self._objServer.allowed(objCaller, objRoute)

    async def _pass_on(self, objRequest: web.Request) -> web.StreamResponse:
        """Checks one question, and lets the right server answer it."""
        strServer, strPath = objRequest.match_info["server"], f"/api/{objRequest.match_info['rest']}"
        objRoute = self._dicKnown.get((objRequest.method, strPath))
        if objRoute is None:
            raise web.HTTPNotFound
        objCaller = self._may(await self._objServer.caller(objRequest), strServer, objRoute)
        if objRoute.blnProof and not objCaller.proved:
            return said(401, "Type your password again.", prove=True, company=objCaller.objVisit.blnCompany)
        if objRoute.fncSecond is not None:
            dicAsked = await self._objServer.asked(objRequest)
            if await asyncio.to_thread(self._objServer.objHost.objSecond.waits, objCaller, objRoute, strServer, dicAsked):
                return answered({"waits": True, "said": WAITS})
        objLine = self._objShares.line(strServer)
        if objLine is None or objLine.enmReach is not Reach.HERE:
            raise SiteError("This server cannot be reached now.")
        # An older version would not read the note, and take the question for one of the owner.
        if not objLine.dicMe.get("as"):
            raise SiteError("Update the app on the other computer first.")
        if self._objSession is None:
            self._objSession = aiohttp.ClientSession(auto_decompress=False)

        async def still() -> bool:
            """Says if the news may go on: still signed in, and still with the same rights."""
            try:
                objNow = self._may(await self._objServer.caller(objRequest), strServer, objRoute)
            except (NotAllowed, web.HTTPUnauthorized):
                return False
            return objNow.objPerson == objCaller.objPerson

        def ready(objAnswer: web.StreamResponse, objThere: aiohttp.ClientResponse) -> None:
            """The answer gets the headers of this site. A file keeps the stricter rule it came with."""
            if strRules := objThere.headers.get("Content-Security-Policy", ""):
                objAnswer.headers["Content-Security-Policy"] = strRules
            self._objServer.add_headers(objRequest, objAnswer)

        strAsked = f"?{objRequest.rel_url.raw_query_string}" if objRequest.rel_url.raw_query_string else ""
        return await carry(
            objRequest,
            self._objSession,
            objLine,
            f"{objRoute.strPath}{strAsked}",
            fncReady=ready,
            dicMore={acting.HEADER: acting.note(objCaller.objMember.strId, objCaller.objPerson)},
            # A question that was read above cannot be read a second time.
            bytBody=await objRequest.read() if objRoute.fncSecond is not None else None,
            fncStill=still if objRoute.strPath == "/api/live" else None,
        )
