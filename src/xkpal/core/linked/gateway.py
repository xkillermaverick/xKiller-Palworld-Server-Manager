"""Opens the control panel of a linked server in this computer's browser, already signed in.

The browser only talks to this program. It passes everything on over the checked connection and adds the key, so the
browser never sees the key, and no certificate has to be accepted by hand. The way in is a word that works once.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import secrets
import time
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from .line import SITE_MARK, Line, words_for

if TYPE_CHECKING:
    from yarl import URL

logApp = logging.getLogger(__name__)

WORD_FOR = 60.0
STAYS_FOR = 12 * 3600.0
# What a browser may send along, and what it gets to see. Cookies and keys stay on their own side.
_IN = ("Accept", "Accept-Encoding", "Content-Type", "Range", "If-None-Match", "If-Modified-Since", "Sec-Fetch-Site")
_OUT = (
    *("Content-Type", "Content-Disposition", "Content-Range", "Accept-Ranges", "Cache-Control", "ETag", "Last-Modified"),
    *("X-Content-Type-Options", "Referrer-Policy", "X-Frame-Options", "Cross-Origin-Resource-Policy", "Retry-After"),
    *("Cross-Origin-Opener-Policy", "Permissions-Policy", "Access-Control-Allow-Origin", "X-Accel-Buffering"),
    *("Content-Encoding", "Vary"),
)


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
        objPlace = self._objLine.objPlace
        if objPlace is None or self._objSession is None:
            return web.json_response({"problem": "There is no connection to this server."}, status=502)
        return await self._fetch(objRequest, objRequest.rel_url, objPlace.strAddress, objPlace.headers)

    def _enter(self, strWord: str) -> web.Response:
        """Trades the word for a cookie. The word is worth nothing after that."""
        dblEnds = self._dicWords.pop(strWord, 0.0)
        if dblEnds < time.monotonic():
            return web.Response(status=403, text="This way in was used already. Open the server from the Palworld manager.")
        objAnswer = web.Response(status=303, headers={"Location": "/", "Cache-Control": "no-store"})
        objAnswer.set_cookie(self._strCookie, self._strPass, httponly=True, samesite="Strict", path="/")
        return objAnswer

    async def _fetch(
        self, objRequest: web.Request, objWhat: URL, strAddress: str, dicKey: dict[str, str]
    ) -> web.StreamResponse:
        """One question to the other computer."""
        assert self._objSession is not None
        dicHeaders = {strName: objRequest.headers[strName] for strName in _IN if strName in objRequest.headers}
        # Answers are passed on as they arrive, so they may only be packed in a way this browser can unpack.
        dicHeaders.setdefault("Accept-Encoding", "identity")
        dicHeaders |= {strName: strValue for strName, strValue in dicKey.items() if strName not in SITE_MARK}
        for strName in SITE_MARK:
            # Whether a page of the site asked is for the other side to judge, so its mark is passed on and never added.
            if strName in objRequest.headers:
                dicHeaders[strName] = objRequest.headers[strName]
        varBody: AsyncIterator[bytes] | None = None
        if objRequest.can_read_body:
            varBody = objRequest.content.iter_chunked(256 * 1024)
            if objRequest.content_length is not None:
                dicHeaders["Content-Length"] = str(objRequest.content_length)
        try:
            async with self._objSession.request(
                objRequest.method,
                f"{strAddress}{objWhat.raw_path_qs}",
                headers=dicHeaders,
                data=varBody,
                ssl=self._objLine.varPin,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=None, sock_connect=8, sock_read=600),
            ) as objThere:
                objAnswer = web.StreamResponse(status=objThere.status)
                for strName in _OUT:
                    if strName in objThere.headers:
                        objAnswer.headers[strName] = objThere.headers[strName]
                self._add_rules(objAnswer, objThere, strAddress)
                if objThere.content_length is not None:
                    objAnswer.content_length = objThere.content_length
                with contextlib.suppress(ConnectionResetError):
                    await objAnswer.prepare(objRequest)
                    async for bytPiece in objThere.content.iter_any():
                        await objAnswer.write(bytPiece)
                    await objAnswer.write_eof()
                return objAnswer
        except (aiohttp.ClientError, TimeoutError, OSError) as excError:
            logApp.info("A linked server could not be shown: %s", type(excError).__name__)
            return web.json_response({"problem": words_for(excError)}, status=502)

    def _add_rules(self, objAnswer: web.StreamResponse, objThere: aiohttp.ClientResponse, strAddress: str) -> None:
        """Keeps the other side's rules for the browser. The frames of plug-ins name an address, which is this one here."""
        strRules = objThere.headers.get("Content-Security-Policy", "default-src 'none'; sandbox")
        strThere = urlsplit(strAddress).netloc
        for strWay in ("https", "http"):
            strRules = strRules.replace(f"{strWay}://{strThere}/", f"http://127.0.0.1:{self.intPort}/")
        objAnswer.headers["Content-Security-Policy"] = strRules


async def close_all(dicGateways: dict[str, Gateway]) -> None:
    """Closes every one of them."""
    await asyncio.gather(*(objOne.close() for objOne in dicGateways.values()), return_exceptions=True)
    dicGateways.clear()
