"""Opens the control panel of a linked server in this computer's browser, already signed in.

The browser only talks to this program. It passes everything on over the checked connection and adds the key, so the
browser never sees the key, and no certificate has to be accepted by hand. The way in is a word that works once.
"""

from __future__ import annotations

import asyncio
import hmac
import secrets
import time
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from .carry import carry
from .line import Line

WORD_FOR = 60.0
STAYS_FOR = 12 * 3600.0


class Gateway:
    """A small site on this computer for one linked server."""

    def __init__(self, objLine: Line) -> None:
        """Nothing is open yet."""
        self._objLine = objLine
        self._objRunner: web.AppRunner | None = None
        self._objSession: aiohttp.ClientSession | None = None
        self._strPass = secrets.token_urlsafe(32)
        self._strCookie = f"linked-{secrets.token_hex(4)}"
        self._dicWords: dict[str, float] = {}
        self._dblUsed = time.monotonic()
        self.intPort = 0

    async def open(self) -> str:
        """Opens it if it is not open yet, and gives the address for the browser."""
        if self._objRunner is None:
            objApp = web.Application(client_max_size=0)
            objApp.router.add_route("*", "/{rest:.*}", self._pass_on)
            self._objRunner = web.AppRunner(objApp, access_log=None, handle_signals=False, shutdown_timeout=1)
            await self._objRunner.setup()
            objDoor = web.TCPSite(self._objRunner, "127.0.0.1", 0)
            await objDoor.start()
            self.intPort = self._objRunner.addresses[0][1]
            self._objSession = aiohttp.ClientSession(auto_decompress=False)
        dblNow = time.monotonic()
        self._dblUsed = dblNow
        self._dicWords = {strWord: dblEnds for strWord, dblEnds in self._dicWords.items() if dblEnds > dblNow}
        strWord = secrets.token_urlsafe(24)
        self._dicWords[strWord] = dblNow + WORD_FOR
        return f"http://127.0.0.1:{self.intPort}/?enter={strWord}"

    @property
    def idle(self) -> bool:
        """Says if nobody used it for so long that it can close."""
        return time.monotonic() - self._dblUsed > STAYS_FOR

    async def close(self) -> None:
        """Closes it."""
        if self._objRunner is not None:
            await self._objRunner.cleanup()
            self._objRunner = None
        if self._objSession is not None:
            await self._objSession.close()
            self._objSession = None

    def _known(self, objRequest: web.Request) -> bool:
        """Says if this browser came in with the word."""
        return hmac.compare_digest(objRequest.cookies.get(self._strCookie, "").encode(), self._strPass.encode())

    async def _pass_on(self, objRequest: web.Request) -> web.StreamResponse:
        """Checks who asks, passes the question on, and brings the answer back piece by piece."""
        # Another site could point a name of its own at this computer. Only the number is right.
        if objRequest.host != f"127.0.0.1:{self.intPort}":
            return web.Response(status=421, text="Wrong address.")
        strWord = objRequest.query.get("enter", "")
        if strWord and objRequest.path == "/" and objRequest.method == "GET":
            return self._enter(strWord)
        # The files of a plug-in come from a closed frame, which sends no cookie. They hold no secrets.
        if not self._known(objRequest) and not objRequest.path.startswith("/plug-ins/"):
            return web.Response(status=403, text="Open this server from the Palworld manager.")
        strOrigin = objRequest.headers.get("Origin", "")
        if objRequest.method not in ("GET", "HEAD") and strOrigin not in ("", f"http://127.0.0.1:{self.intPort}"):
            return web.Response(status=403, text="This was not asked for by this page.")
        self._dblUsed = time.monotonic()
        if self._objLine.objPlace is None or self._objSession is None:
            return web.json_response({"problem": "There is no connection to this server."}, status=502)
        return await carry(
            objRequest, self._objSession, self._objLine, objRequest.rel_url.raw_path_qs, fncReady=self._add_rules
        )

    def _enter(self, strWord: str) -> web.Response:
        """Trades the word for a cookie. The word is worth nothing after that."""
        dblEnds = self._dicWords.pop(strWord, 0.0)
        if dblEnds < time.monotonic():
            return web.Response(status=403, text="This way in was used already. Open the server from the Palworld manager.")
        objAnswer = web.Response(status=303, headers={"Location": "/", "Cache-Control": "no-store"})
        objAnswer.set_cookie(self._strCookie, self._strPass, httponly=True, samesite="Strict", path="/")
        return objAnswer

    def _add_rules(self, objAnswer: web.StreamResponse, objThere: aiohttp.ClientResponse) -> None:
        """Keeps the other side's rules for the browser. The frames of plug-ins name an address, which is this one here."""
        strRules = objThere.headers.get("Content-Security-Policy", "default-src 'none'; sandbox")
        objPlace = self._objLine.objPlace
        strThere = urlsplit(objPlace.strAddress).netloc if objPlace is not None else ""
        for strWay in ("https", "http"):
            strRules = strRules.replace(f"{strWay}://{strThere}/", f"http://127.0.0.1:{self.intPort}/")
        objAnswer.headers["Content-Security-Policy"] = strRules


async def close_all(dicGateways: dict[str, Gateway]) -> None:
    """Closes every one of them."""
    await asyncio.gather(*(objOne.close() for objOne in dicGateways.values()), return_exceptions=True)
    dicGateways.clear()
