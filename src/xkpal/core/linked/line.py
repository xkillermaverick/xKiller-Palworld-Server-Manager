"""One connection to a server's manager. It stays open, brings every change, and comes back by itself after a break."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import secrets
import ssl
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import urlsplit

import aiohttp

from ... import __version__ as VERSION
from .code import LinkError, key_line, mark, proof

logApp = logging.getLogger(__name__)

MOST_WAIT = 60.0
FILE_WAIT = 900.0  # A large file is looked at by the virus scanner before the answer comes.
NEWS_LIMIT = 4 * 1024 * 1024  # A single message is never larger than this.
SITE_MARK = {"X-Palworld-Site": "1", "User-Agent": f"Palworld manager {VERSION}"}
AT_HOME = ("127.0.0.1", "::1", "localhost")

type Pin = aiohttp.Fingerprint | bool


class Reach(StrEnum):
    """How the connection is doing."""

    LOOKING = "looking"
    HERE = "here"
    CLOSED = "closed"  # The app is not open for that server, so there is nobody to ask.
    AWAY = "away"
    REFUSED = "refused"


class Shut(LinkError):
    """The app is not open for that server."""


class Refused(LinkError):
    """The other side does not accept the key any more."""


@dataclass(frozen=True, slots=True)
class Place:
    """Where a manager answers, and the key for it."""

    strAddress: str
    strId: str
    strSecret: str

    @property
    def headers(self) -> dict[str, str]:
        """What goes along with every question."""
        return {**SITE_MARK, "Authorization": key_line(self.strId, self.strSecret)}


def timeouts(dblRead: float = 30.0) -> aiohttp.ClientTimeout:
    """How long to wait: for a connection never long, for an answer as long as it may take."""
    return aiohttp.ClientTimeout(total=None, sock_connect=8.0, sock_read=dblRead)


async def _seal_of(strHost: str, intPort: int) -> bytes:
    """The certificate that answers at an address, without believing anything about it yet."""
    objContext = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    objContext.check_hostname, objContext.verify_mode = False, ssl.CERT_NONE
    async with asyncio.timeout(10):
        _objReader, objWriter = await asyncio.open_connection(strHost, intPort, ssl=objContext)
        try:
            bytCertificate = objWriter.get_extra_info("ssl_object").getpeercert(binary_form=True)
        finally:
            objWriter.close()
            with contextlib.suppress(OSError, ssl.SSLError):
                await objWriter.wait_closed()
    if not bytCertificate:
        raise LinkError("The other computer showed no certificate.")
    return hashlib.sha256(bytCertificate).digest()


async def pin(objSession: aiohttp.ClientSession, strAddress: str, strId: str, strSecret: str) -> Pin:
    """Makes sure the right computer answers before it gets to see the key. Gives how to recognize it from then on.

    A certificate from a certificate office is enough. The app's own one counts when the other side can prove that it
    knows the same secret and shows exactly this certificate.
    """
    objParts = urlsplit(strAddress)
    strHost = objParts.hostname or ""
    if objParts.scheme == "http" and strHost not in AT_HOME:
        raise LinkError("Without encryption, a manager can only be linked on the same computer.")
    strNonce = secrets.token_hex(16)
    dicAsked = {"id": strId, "nonce": strNonce}
    varPin: Pin = True
    strSeal = ""
    try:
        dicSaid = await fetch(objSession, "GET", f"{strAddress}/api/link/proof", dicAsked, varPin)
        if objParts.scheme == "https":
            return True
    except aiohttp.ClientSSLError:
        bytSeal = await _seal_of(strHost, objParts.port or 443)
        varPin, strSeal = aiohttp.Fingerprint(bytSeal), bytSeal.hex()
        dicSaid = await fetch(objSession, "GET", f"{strAddress}/api/link/proof", dicAsked, varPin)
    if not hmac.compare_digest(str(dicSaid.get("proof", "")), proof(mark(strSecret), strNonce, strSeal)):
        raise Refused("The other computer does not know this link any more, or another one answers at its address.")
    return varPin


async def fetch(
    objSession: aiohttp.ClientSession,
    strWay: str,
    strAddress: str,
    dicWith: dict[str, Any] | None,
    varPin: Pin,
    **dicMore: Any,
) -> Any:
    """Asks one thing and gives the answer. A refusal comes as LinkError, in the words of the other side."""
    dicBody: dict[str, Any] = {"params": dicWith or {}} if strWay == "GET" else {"json": dicWith or {}}
    # Never follows to another address, because the key would go along.
    async with objSession.request(
        strWay, strAddress, ssl=varPin, allow_redirects=False, timeout=timeouts(), **dicBody, **dicMore
    ) as objAnswer:
        if objAnswer.status != 200:
            await _refusal(objAnswer)
        try:
            return await objAnswer.json(content_type=None)
        except ValueError as excError:
            raise LinkError("What answers there is not this app.") from excError


async def _refusal(objAnswer: aiohttp.ClientResponse) -> NoReturn:
    """Says why the other side did not do it, in its own words when it gave any."""
    try:
        varSaid = await objAnswer.json(content_type=None)
    except ValueError as excError:
        raise LinkError("What answers there is not this app.") from excError
    strProblem = str(varSaid.get("problem", "")) if isinstance(varSaid, dict) else ""
    if objAnswer.status == 401:
        raise Refused("The other computer removed or suspended this link.")
    if objAnswer.status == 404 and strProblem in ("", "There is nothing here."):
        raise LinkError("The app there is too old for this. Update it first.")
    raise LinkError(strProblem or f"The other computer answered with error {objAnswer.status}.")


def words_for(excError: BaseException) -> str:
    """Says why there is no connection, in a way that helps."""
    if isinstance(excError, LinkError):
        return str(excError)
    if isinstance(excError, TimeoutError):
        return "The other computer does not answer. It may be off, or a firewall is in between."
    if isinstance(excError, aiohttp.ServerFingerprintMismatch):
        return "The other computer shows another certificate than a moment ago."
    if isinstance(excError, aiohttp.ClientConnectorDNSError):
        return "There is no computer with that name."
    if isinstance(excError, (aiohttp.ClientConnectorError, ConnectionError)):
        return "Nothing answers at that address. The other computer or its control panel may be off."
    return "The connection broke off."


class Line:
    """The connection to one manager, and the newest it said."""

    def __init__(self, fncPlace: Callable[[], Awaitable[Place]], fncNews: Callable[[Line, str, Any], None]) -> None:
        """``fncPlace`` finds out where to connect. ``fncNews`` hears every change."""
        self._fncPlace, self._fncNews = fncPlace, fncNews
        # Opens the app for that server when it is closed. Only possible on this computer.
        self.fncWake: Callable[[], None] | None = None
        self.enmReach = Reach.LOOKING
        self.strProblem = ""
        self.dblChanged = time.time()  # Since when the connection is as it is.
        self.dicState: dict[str, Any] = {}
        self.dicMe: dict[str, Any] = {}
        self.lstPlayers: list[dict[str, Any]] = []
        self._objNudge = asyncio.Event()
        self._objSession: aiohttp.ClientSession | None = None
        self.objPlace: Place | None = None
        self.varPin: Pin = True

    # Keeping it open

    async def run(self) -> None:
        """Connects, listens, and tries again after a break. Waits longer each time, up to a minute."""
        dblWait = 2.0
        while True:
            enmNext = Reach.AWAY
            dblBegan = time.monotonic()
            try:
                await self._talk()
                strProblem = "The connection broke off."
            except Shut as excError:
                enmNext, strProblem = Reach.CLOSED, str(excError)
            except Refused as excError:
                enmNext, strProblem = Reach.REFUSED, str(excError)
            except (LinkError, aiohttp.ClientError, OSError, TimeoutError, ValueError) as excError:
                logApp.info("No connection to a linked server: %s", excError or type(excError).__name__)
                strProblem = words_for(excError)
            if time.monotonic() - dblBegan > 30:
                dblWait = 2.0
            self._to(enmNext, strProblem)
            self._objNudge.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._objNudge.wait(), 4.0 if enmNext is Reach.CLOSED else dblWait)
            dblWait = min(MOST_WAIT, dblWait * 2)

    def nudge(self) -> None:
        """Tries again now instead of in a while."""
        self._objNudge.set()

    def _to(self, enmReach: Reach, strProblem: str = "") -> None:
        """Remembers how the connection is, and says so when that is new."""
        if enmReach is not Reach.HERE:
            self._objSession = None
        if (enmReach, strProblem) != (self.enmReach, self.strProblem):
            self.enmReach, self.strProblem, self.dblChanged = enmReach, strProblem, time.time()
            self._fncNews(self, "reach", enmReach)

    async def _talk(self) -> None:
        """One connection, from the first word to the last."""
        objPlace = await self._fncPlace()
        async with aiohttp.ClientSession(headers=SITE_MARK, timeout=timeouts()) as objFirst:
            varPin = await pin(objFirst, objPlace.strAddress, objPlace.strId, objPlace.strSecret)
        # Only this one carries the key, so it cannot have gone anywhere before the check was over.
        async with aiohttp.ClientSession(headers=objPlace.headers, timeout=timeouts()) as objSession:
            self.objPlace, self.varPin = objPlace, varPin
            self.dicMe = await fetch(objSession, "GET", f"{objPlace.strAddress}/api/me", None, varPin)
            async with objSession.get(
                f"{objPlace.strAddress}/api/live", ssl=varPin, allow_redirects=False, timeout=timeouts(50.0)
            ) as objNews:
                if objNews.status != 200:
                    raise LinkError("The other computer did not let this one listen.")
                self._objSession = objSession
                self._to(Reach.HERE)
                async for strKind, varWhat in _messages(objNews.content):
                    self._heard(strKind, varWhat)

    def _heard(self, strKind: str, varWhat: Any) -> None:
        """Keeps what was said, and passes it on."""
        if strKind == "state" and isinstance(varWhat, dict):
            self.dicState = varWhat
        elif strKind == "players" and isinstance(varWhat, list):
            self.lstPlayers = varWhat
        self._fncNews(self, strKind, varWhat)

    # Asking

    def _open(self, strPath: str) -> tuple[aiohttp.ClientSession, str]:
        """The connection as it is now, and the whole address of what is asked for."""
        objSession, objPlace = self._objSession, self.objPlace
        if objSession is None or objPlace is None or objSession.closed:
            raise LinkError(self.strProblem or "There is no connection to this server yet.")
        return objSession, f"{objPlace.strAddress}{strPath}"

    async def call(self, strWay: str, strPath: str, dicWith: dict[str, Any] | None = None) -> Any:
        """Asks something, or has something done. Raises LinkError with words for the user when that fails."""
        objSession, strAddress = self._open(strPath)
        try:
            return await fetch(objSession, strWay, strAddress, dicWith, self.varPin)
        except (aiohttp.ClientError, OSError, TimeoutError) as excError:
            raise LinkError(words_for(excError)) from excError

    async def act(self, strAction: str, dicWith: dict[str, Any] | None = None) -> dict[str, Any]:
        """Has one of the actions done."""
        return await self.call("POST", "/api/act", {"action": strAction, "with": dicWith or {}})

    async def take(self, strPath: str, dicWith: dict[str, str], pthTo: Path) -> None:
        """Brings a file from there."""
        objSession, strAddress = self._open(strPath)
        try:
            async with objSession.get(
                strAddress, params=dicWith, ssl=self.varPin, allow_redirects=False, timeout=timeouts(FILE_WAIT)
            ) as objAnswer:
                if objAnswer.status != 200:
                    await _refusal(objAnswer)
                with await asyncio.to_thread(pthTo.open, "wb") as filTo:
                    async for bytPiece in objAnswer.content.iter_chunked(1024 * 1024):
                        await asyncio.to_thread(filTo.write, bytPiece)
        except (aiohttp.ClientError, OSError, TimeoutError) as excError:
            raise LinkError(words_for(excError)) from excError

    async def give(self, strPath: str, dicWith: dict[str, str], pthFrom: Path) -> Any:
        """Sends a file there, and gives the answer."""
        objSession, strAddress = self._open(strPath)
        try:
            with await asyncio.to_thread(pthFrom.open, "rb") as filFrom:
                async with objSession.put(
                    strAddress,
                    params=dicWith,
                    data=filFrom,
                    ssl=self.varPin,
                    allow_redirects=False,
                    timeout=timeouts(FILE_WAIT),
                ) as objAnswer:
                    if objAnswer.status != 200:
                        await _refusal(objAnswer)
                    return await objAnswer.json(content_type=None)
        except (aiohttp.ClientError, OSError, TimeoutError) as excError:
            raise LinkError(words_for(excError)) from excError

    def may(self, strRight: str) -> bool:
        """Says if this side was given a right there."""
        return strRight in self.dicMe.get("rights", ())


async def _messages(objStream: aiohttp.StreamReader) -> AsyncIterator[tuple[str, Any]]:
    """The messages of an open connection, one after the other."""
    bytLeft = b""
    async for bytPiece in objStream.iter_any():
        bytLeft += bytPiece
        while b"\n\n" in bytLeft:
            bytOne, bytLeft = bytLeft.split(b"\n\n", 1)
            strKind, strData = "", ""
            for strLine in bytOne.decode("utf-8", "replace").split("\n"):
                strWord, _, strRest = strLine.partition(": ")
                strKind = strRest if strWord == "event" else strKind
                strData = strRest if strWord == "data" else strData
            if strKind:
                yield strKind, json.loads(strData or "null")
        if len(bytLeft) > NEWS_LIMIT:
            raise LinkError("The other computer sent something that is far too large.")
