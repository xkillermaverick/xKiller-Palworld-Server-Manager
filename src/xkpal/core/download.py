"""Downloads over HTTPS with a size limit and an optional checksum."""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import math
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .. import __version__
from .files import replace_with_retry
from .tasks import Cancelled, Task

CHUNK = 256 * 1024
TRIES = 5  # How often in a row nothing may arrive before a download is given up.
PAUSE = 1.0  # Seconds before the first new try. Each next one waits twice as long.
USER_AGENT = f"xKiller-Outpost/{__version__}"


# Hosts this app stays away from, each with the reason. Offline mode puts the website here, and so does ``Website`` when it
# looks hacked.
dicClosed: dict[str, str] = {}


class DownloadError(RuntimeError):
    """A download that did not work, in words the user can read."""

    pass


class HeldBack(DownloadError):
    """A file that arrived but was put in the closed folder, because a virus scanner warns about it."""


class _SecureRedirects(urllib.request.HTTPRedirectHandler):
    """A secure address may only lead to another secure address."""

    def redirect_request(
        self, objRequest: Any, filStream: Any, intCode: int, strMessage: str, objHeaders: Any, strNewurl: str
    ) -> Any:
        """Refuses to be sent from a secure address to an insecure one."""
        if not strNewurl.lower().startswith("https://"):
            raise urllib.error.URLError("The address led to an insecure one.")
        return super().redirect_request(objRequest, filStream, intCode, strMessage, objHeaders, strNewurl)


_objOpener = urllib.request.build_opener(_SecureRedirects)
_strProxy = ""


def use_proxy(strProxy: str) -> None:
    """Sends every download through this address. Without one, it goes the way the system says."""
    global _objOpener, _strProxy
    strProxy = strProxy.strip()
    if strProxy and "://" not in strProxy:
        strProxy = f"http://{strProxy}"
    if strProxy == _strProxy:
        return
    dicBoth = {"http": strProxy, "https": strProxy}
    lstWay = [urllib.request.ProxyHandler(dicBoth)] if strProxy else []
    _objOpener, _strProxy = urllib.request.build_opener(_SecureRedirects, *lstWay), strProxy


def with_proxy() -> dict[str, str]:
    """The environment for another program that downloads, so that it goes the same way."""
    dicProxy = dict.fromkeys(("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"), _strProxy)
    return {**os.environ, **(dicProxy if _strProxy else {})}


def closed(strUrl: str) -> str:
    """Why this app stays away from the host of this address. Empty when it does not."""
    return dicClosed.get(urlsplit(strUrl).hostname or "", "")


def _too_often(excError: urllib.error.HTTPError) -> str:
    """Explains the answer of a website that got too many questions, or returns nothing when it is something else."""
    dicAnswer = excError.headers or {}
    if excError.code != 429 and not (excError.code == 403 and dicAnswer.get("X-RateLimit-Remaining") == "0"):
        return ""
    strWait = "later"
    with contextlib.suppress(TypeError, ValueError):
        strReset = dicAnswer.get("X-RateLimit-Reset")
        dblSeconds = float(strReset) - time.time() if strReset else float(dicAnswer.get("Retry-After"))
        intMinutes = max(1, math.ceil(dblSeconds / 60))
        if intMinutes <= 24 * 60:
            strWait = f"in {intMinutes} minute{'s' if intMinutes != 1 else ''}"
    return f"{urlsplit(excError.url).hostname} got too many questions from your network. Try again {strWait}."


def _open(
    strUrl: str,
    dblTimeout: float = 30,
    dicHeaders: dict[str, str] | None = None,
    bytBody: bytes | None = None,
    *,
    blnEven: bool = False,
) -> Any:
    """Opens a secure address and turns every failure into plain words. ``blnEven`` also opens one that is closed."""
    if not strUrl.lower().startswith("https://"):
        raise DownloadError("Downloads must use a secure https address.")
    if (strWhy := closed(strUrl)) and not blnEven:
        raise DownloadError(strWhy)
    objRequest = urllib.request.Request(strUrl, bytBody, {"User-Agent": USER_AGENT, **(dicHeaders or {})})
    strHost = objRequest.host  # A proxy puts its own name there.
    # GitHub answers a stranger only sixty times an hour. Many programs share this name for a key that lifts that.
    if strHost == "api.github.com" and (strKey := os.environ.get("GITHUB_TOKEN")):
        objRequest.add_unredirected_header("Authorization", f"Bearer {strKey}")
    try:
        return _objOpener.open(objRequest, timeout=dblTimeout)
    except urllib.error.HTTPError as excError:
        strWords = _too_often(excError) or f"{strHost} answered with error {excError.code}."
        excError.close()
        raise DownloadError(strWords) from excError
    except (OSError, ValueError) as excError:
        if _strProxy:
            strWords = f"Could not reach {strHost} through your proxy. Look at its address under Downloads."
            raise DownloadError(strWords) from excError
        raise DownloadError(f"Could not reach {strHost}. Check the internet connection.") from excError


def fetch_bytes(
    strUrl: str,
    *,
    intLimit: int = 4 * 1024 * 1024,
    dicHeaders: dict[str, str] | None = None,
    dblTimeout: float = 30,
    bytBody: bytes | None = None,
) -> bytes:
    """Reads a small answer into memory, up to a size limit."""
    try:
        with _open(strUrl, dblTimeout, dicHeaders, bytBody) as objResponse:
            bytData = objResponse.read(intLimit + 1)
    except OSError as excError:
        raise DownloadError("The download was interrupted.") from excError
    if len(bytData) > intLimit:
        raise DownloadError("The answer was larger than expected.")
    return bytData


def peek(strUrl: str) -> tuple[str, Mapping[str, str]]:
    """Where an address leads in the end, and what is said about the file there. Nothing of it is fetched."""
    with _open(strUrl) as objResponse:
        return str(objResponse.geturl()), dict(objResponse.headers.items())


def fetch_json(
    strUrl: str,
    *,
    intLimit: int = 4 * 1024 * 1024,
    dicHeaders: dict[str, str] | None = None,
    dblTimeout: float = 30,
    varBody: Any = None,
) -> Any:
    """Reads a JSON answer, up to a size limit. varBody is sent along as JSON, for services that want a question."""
    bytBody = None
    if varBody is not None:
        bytBody = json.dumps(varBody).encode("utf-8")
        dicHeaders = {"Content-Type": "application/json", **(dicHeaders or {})}
    bytData = fetch_bytes(strUrl, intLimit=intLimit, dicHeaders=dicHeaders, dblTimeout=dblTimeout, bytBody=bytBody)
    try:
        return json.loads(bytData)
    except ValueError as excError:
        raise DownloadError("The answer could not be read.") from excError


def fetch_changed(
    strUrl: str, strMark: str, *, intLimit: int, dblTimeout: float = 30, blnEven: bool = False
) -> tuple[Any, str]:
    """Reads a JSON answer only when it is another one than last time, and gives its mark for the next time.

    Without a change there is nothing to read, so the answer is None. That costs the other side almost nothing.
    """
    try:
        with _open(strUrl, dblTimeout, {"If-None-Match": strMark} if strMark else None, blnEven=blnEven) as objResponse:
            bytData, strNew = objResponse.read(intLimit + 1), objResponse.headers.get("ETag") or ""
    except DownloadError as excError:
        if isinstance(excError.__cause__, urllib.error.HTTPError) and excError.__cause__.code == 304:
            return None, strMark
        raise
    except OSError as excError:
        raise DownloadError("The download was interrupted.") from excError
    if len(bytData) > intLimit:
        raise DownloadError("The answer was larger than expected.")
    try:
        return json.loads(bytData), strNew
    except ValueError as excError:
        raise DownloadError("The answer could not be read.") from excError


@dataclass(frozen=True, slots=True)
class Arrival:
    """A file that just arrived, and what should happen with it when nothing is wrong with it."""

    pthFile: Path
    strName: str
    strFrom: str = ""
    # Nothing here means that a running job wants to use the file, and has to be started again later.
    strTarget: str = ""
    strThen: str = ""
    strBy: str = ""


class Meter:
    """Counts the bytes of a download and can hold them back. This plain one only counts."""

    def __init__(self) -> None:
        """Starts without holding anything back."""
        self.objGo = threading.Event()
        self.objGo.set()

    def begin(self, intDone: int, intTotal: int) -> None:
        """The other side answered."""

    def moved(self, intBytes: int) -> None:
        """More bytes arrived."""

    def checking(self) -> None:
        """All bytes are here."""


class _Broken(Exception):
    """The connection was lost, or closed for a pause. What arrived stays, and the rest is asked for again."""


class _Part:
    """The piece of a file that is here already, with its checksum so far."""

    def __init__(self, pthFile: Path, *, blnKeep: bool) -> None:
        """Takes over what an earlier try left, when that is wanted."""
        self.pthFile, self.strMark = pthFile, ""
        self.start_over()
        self._pthMark = pthFile.with_name(pthFile.name + ".mark")
        if blnKeep and pthFile.is_file() and self._pthMark.is_file():
            self.strMark = self._pthMark.read_text(encoding="utf-8")[:300]
            with pthFile.open("rb") as filStream:
                while bytChunk := filStream.read(CHUNK):
                    self.objDigest.update(bytChunk)
                    self.intHere += len(bytChunk)

    def start_over(self) -> None:
        """Counts from the beginning again."""
        self.intHere, self.objDigest = 0, hashlib.sha256()

    def remember(self, strMark: str) -> None:
        """Keeps the name the other side gave this version of the file. Without one, a rest cannot be trusted to fit."""
        self.strMark = strMark
        if strMark:
            self._pthMark.write_text(strMark, encoding="utf-8")


def forget_part(pthTarget: Path) -> None:
    """Deletes what an unfinished download left behind."""
    for strEnd in (".part", ".part.mark"):
        with contextlib.suppress(OSError):
            pthTarget.with_name(pthTarget.name + strEnd).unlink()


def _receive(
    strUrl: str, objPart: _Part, objTask: Task, objMeter: Meter, intLimit: int, dicHeaders: dict[str, str] | None
) -> None:
    """Asks for what is still missing and adds it to the piece that is here."""
    dicAsk = dict(dicHeaders or {})
    if objPart.intHere and objPart.strMark:
        # If-Range: the rest when it is still the same file, else all of it.
        dicAsk |= {"Range": f"bytes={objPart.intHere}-", "If-Range": objPart.strMark}
    try:
        objResponse = _open(strUrl, dicHeaders=dicAsk)
    except DownloadError as excError:
        if isinstance(excError.__cause__, urllib.error.HTTPError) and excError.__cause__.code == 416:
            objPart.start_over()
            objPart.strMark = ""
        elif isinstance(excError.__cause__, urllib.error.HTTPError) and excError.__cause__.code < 500:
            raise
        raise _Broken(str(excError)) from excError
    with objResponse:
        blnRest = objResponse.status == 206
        if not blnRest:
            objPart.start_over()
            strMark = objResponse.headers.get("ETag") or ""
            # A weak mark (W/) only says that a file is alike, which is not enough for putting two halves together.
            objPart.remember("" if strMark.startswith("W/") else strMark)
        intComing = int(objResponse.headers.get("Content-Length") or 0)
        intExpected = objPart.intHere + intComing if intComing else 0
        if intExpected > intLimit:
            raise DownloadError("The download is larger than expected.")
        objMeter.begin(objPart.intHere, intExpected)
        with objPart.pthFile.open("ab" if blnRest else "wb") as filOutput:
            while True:
                objTask.check()
                if not objMeter.objGo.is_set():
                    raise _Broken("It is paused.")
                try:
                    bytChunk = objResponse.read(CHUNK)
                except (OSError, http.client.HTTPException) as excError:
                    raise _Broken("The download was interrupted.") from excError
                if not bytChunk:
                    break
                objPart.intHere += len(bytChunk)
                if objPart.intHere > intLimit:
                    raise DownloadError("The download is larger than expected.")
                objPart.objDigest.update(bytChunk)
                filOutput.write(bytChunk)
                objMeter.moved(len(bytChunk))
                objTask.update(dblPercent=objPart.intHere * 100 / intExpected if intExpected else None)
        if intExpected and objPart.intHere < intExpected:
            raise _Broken("The download stopped early. Try again.")


def _fetch_all(
    strUrl: str, objPart: _Part, objTask: Task, objMeter: Meter, intLimit: int, dicHeaders: dict[str, str] | None
) -> None:
    """Receives the whole file. After a lost connection it carries on, unless nothing arrives any more."""
    intTry = 0
    while True:
        while not objMeter.objGo.wait(0.5):
            objTask.check()
        intBefore = objPart.intHere
        try:
            _receive(strUrl, objPart, objTask, objMeter, intLimit, dicHeaders)
            return
        except _Broken as excError:
            if not objMeter.objGo.is_set():
                continue
            intTry = 0 if objPart.intHere > intBefore else intTry + 1
            if intTry >= TRIES:
                raise DownloadError(str(excError)) from excError
            objTask.sleep(PAUSE * 2**intTry)


def download(
    strUrl: str,
    pthTarget: Path,
    objTask: Task,
    *,
    strSha256: str = "",
    intSize: int = 0,
    intLimit: int = 1024**3,
    dicHeaders: dict[str, str] | None = None,
    objMeter: Meter | None = None,
    blnKeepPart: bool = False,
    fncInspect: Callable[[Path, Path], None] | None = None,
    strName: str = "",
) -> Path:
    """Save to ``target`` only after the whole file arrived and its size and checksum matched.

    A task of the engine shows its downloads in the list of transfers by itself. blnKeepPart leaves a
    half-finished file for the next try, and fncInspect may refuse a file by raising DownloadError.
    """
    objList = objTask.objTransfers if objMeter is None else None
    if objList is not None:
        strPlace = urlsplit(strUrl).hostname or ""
        objItem = objList.watch(strName or objTask.strName, strPlace, objTask)

        def inspect(pthFile: Path, _pthTarget: Path) -> None:
            """Has the file looked at under the name people know it by."""
            objList.inspect(Arrival(pthFile, objItem.objRecord.strName, strPlace))

        try:
            pthDone = download(
                strUrl,
                pthTarget,
                objTask,
                strSha256=strSha256,
                intSize=intSize,
                intLimit=intLimit,
                dicHeaders=dicHeaders,
                objMeter=objItem,
                fncInspect=fncInspect or inspect,
            )
        except BaseException as excError:
            objList.end(objItem, excError)
            raise
        objList.end(objItem)
        return pthDone
    objMeter = objMeter or Meter()
    intLimit = intSize or intLimit
    pthTarget.parent.mkdir(parents=True, exist_ok=True)
    blnKeep = False
    objPart = _Part(pthTarget.with_name(pthTarget.name + ".part"), blnKeep=blnKeepPart)
    try:
        try:
            _fetch_all(strUrl, objPart, objTask, objMeter, intLimit, dicHeaders)
        except (Cancelled, DownloadError) as excError:
            # After a lost connection the part that is here is fine, so the next try can go on from it.
            blnFine = isinstance(excError, Cancelled) or isinstance(excError.__cause__, _Broken)
            blnKeep = blnKeepPart and blnFine and bool(objPart.strMark)
            raise
        objMeter.checking()
        if intSize and objPart.intHere != intSize:
            raise DownloadError("The download is not the size it should be, so it was deleted.")
        if strSha256 and objPart.objDigest.hexdigest().lower() != strSha256.lower():
            raise DownloadError("The download does not match its published checksum, so it was deleted.")
        if fncInspect is not None:
            fncInspect(objPart.pthFile, pthTarget)
        replace_with_retry(objPart.pthFile, pthTarget)
        return pthTarget
    except OSError as excError:
        if getattr(excError, "winerror", 0) in (225, 226):
            raise DownloadError("The antivirus of this computer took the file away. Its own window says why.") from excError
        raise DownloadError(f"The download could not be saved: {excError.strerror or excError}.") from excError
    finally:
        if not blnKeep:
            forget_part(pthTarget)
