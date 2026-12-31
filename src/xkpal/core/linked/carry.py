"""Passes a question of a browser on to a linked server, and brings the answer back piece by piece.

The browser never sees the key of the other server, and its own cookies never leave this computer.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping

import aiohttp
from aiohttp import web

from .line import SITE_MARK, Line, words_for

logApp = logging.getLogger(__name__)

# What a browser may send along, and what it gets to see. Cookies and keys stay on their own side.
_IN = ("Accept", "Accept-Encoding", "Content-Type", "Range", "If-None-Match", "If-Modified-Since", "Sec-Fetch-Site")
_OUT = (
    *("Content-Type", "Content-Disposition", "Content-Range", "Accept-Ranges", "Cache-Control", "ETag", "Last-Modified"),
    *("X-Content-Type-Options", "Referrer-Policy", "X-Frame-Options", "Cross-Origin-Resource-Policy", "Retry-After"),
    *("Cross-Origin-Opener-Policy", "Permissions-Policy", "Access-Control-Allow-Origin", "X-Accel-Buffering"),
    *("Content-Encoding", "Vary"),
)
_LOOK_EVERY = 5.0

type Ready = Callable[[web.StreamResponse, aiohttp.ClientResponse], None]


def _headers(objRequest: web.Request, dicKey: Mapping[str, str]) -> dict[str, str]:
    """What the other server gets to see: a few things of the browser, and the key."""
    dicHeaders = {strName: objRequest.headers[strName] for strName in _IN if strName in objRequest.headers}
    # Answers are passed on as they arrive, so they may only be packed in a way this browser can unpack.
    dicHeaders.setdefault("Accept-Encoding", "identity")
    dicHeaders |= {strName: strValue for strName, strValue in dicKey.items() if strName not in SITE_MARK}
    for strName in SITE_MARK:
        # Whether a page of the site asked is for the other side to judge, so its mark is passed on and never added.
        if strName in objRequest.headers:
            dicHeaders[strName] = objRequest.headers[strName]
    return dicHeaders


async def carry(
    objRequest: web.Request,
    objSession: aiohttp.ClientSession,
    objLine: Line,
    strWhat: str,
    *,
    fncReady: Ready,
    dicMore: Mapping[str, str] | None = None,
    fncStill: Callable[[], Awaitable[bool]] | None = None,
    bytBody: bytes | None = None,
) -> web.StreamResponse:
    """Asks the other server for ``strWhat`` in the name of this manager.

    ``fncReady`` adds the headers this side wants. ``fncStill`` is asked every few seconds if the answer may go on, which
    matters for the news, because that answer never ends by itself.
    ``bytBody`` is what the browser sent, when this side has read it already.
    """
    objPlace = objLine.objPlace
    # Anything else could turn the address in front of it into a name, and send the key to another computer.
    if not strWhat.startswith("/"):
        return web.json_response({"problem": "There is nothing here."}, status=404)
    if objPlace is None:
        return web.json_response({"problem": "There is no connection to this server."}, status=502)
    dicHeaders = {**_headers(objRequest, objPlace.headers), **(dicMore or {})}
    varBody: AsyncIterator[bytes] | bytes | None = bytBody
    if bytBody is None and objRequest.can_read_body:
        varBody = objRequest.content.iter_chunked(256 * 1024)
        if objRequest.content_length is not None:
            dicHeaders["Content-Length"] = str(objRequest.content_length)
    try:
        async with objSession.request(
            objRequest.method,
            f"{objPlace.strAddress}{strWhat}",
            headers=dicHeaders,
            data=varBody,
            ssl=objLine.varPin,
            allow_redirects=False,
            timeout=aiohttp.ClientTimeout(total=None, sock_connect=8, sock_read=600),
        ) as objThere:
            objAnswer = web.StreamResponse(status=objThere.status)
            for strName in _OUT:
                if strName in objThere.headers:
                    objAnswer.headers[strName] = objThere.headers[strName]
            fncReady(objAnswer, objThere)
            if objThere.content_length is not None:
                objAnswer.content_length = objThere.content_length
            with contextlib.suppress(ConnectionResetError):
                await objAnswer.prepare(objRequest)
                await _bring(objAnswer, objThere.content, fncStill)
                await objAnswer.write_eof()
            return objAnswer
    except (aiohttp.ClientError, TimeoutError, OSError) as excError:
        logApp.info("A linked server could not be shown: %s", type(excError).__name__)
        return web.json_response({"problem": words_for(excError)}, status=502)


async def _bring(
    objAnswer: web.StreamResponse, objFrom: aiohttp.StreamReader, fncStill: Callable[[], Awaitable[bool]] | None
) -> None:
    """Brings every piece as it comes, for as long as that is allowed."""
    if fncStill is None:
        async for bytPiece in objFrom.iter_any():
            await objAnswer.write(bytPiece)
        return
    objClock = asyncio.get_running_loop()
    dblLooked = objClock.time()
    objNext = asyncio.ensure_future(objFrom.readany())
    try:
        while True:
            await asyncio.wait({objNext}, timeout=_LOOK_EVERY)
            if objClock.time() - dblLooked >= _LOOK_EVERY:
                dblLooked = objClock.time()
                if not await fncStill():
                    return
            if not objNext.done():
                continue
            bytPiece = objNext.result()
            if not bytPiece:
                return
            await objAnswer.write(bytPiece)
            objNext = asyncio.ensure_future(objFrom.readany())
    finally:
        objNext.cancel()
