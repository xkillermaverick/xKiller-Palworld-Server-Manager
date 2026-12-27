"""Downloads over HTTPS with a size limit and an optional checksum."""

from __future__ import annotations

import contextlib
import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .. import __version__
from .files import replace_with_retry
from .tasks import Task

USER_AGENT = f"xKiller-Palworld-Server-Manager/{__version__}"


class DownloadError(RuntimeError):
    """A download that did not work, in words the user can read."""

    pass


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


def _open(strUrl: str, dblTimeout: float = 30, dicHeaders: dict[str, str] | None = None) -> Any:
    """Opens a secure address and turns every failure into plain words."""
    if not strUrl.lower().startswith("https://"):
        raise DownloadError("Downloads must use a secure https address.")
    objRequest = urllib.request.Request(strUrl, headers={"User-Agent": USER_AGENT, **(dicHeaders or {})})
    try:
        return _objOpener.open(objRequest, timeout=dblTimeout)
    except urllib.error.HTTPError as excError:
        excError.close()
        raise DownloadError(f"{objRequest.host} answered with error {excError.code}.") from excError
    except (OSError, ValueError) as excError:
        raise DownloadError(f"Could not reach {objRequest.host}. Check the internet connection.") from excError


def fetch_json(
    strUrl: str, *, intLimit: int = 4 * 1024 * 1024, dicHeaders: dict[str, str] | None = None, dblTimeout: float = 30
) -> Any:
    """Reads a JSON answer, up to a size limit."""
    try:
        with _open(strUrl, dblTimeout, dicHeaders) as objResponse:
            bytData = objResponse.read(intLimit + 1)
    except OSError as excError:
        raise DownloadError("The download was interrupted.") from excError
    if len(bytData) > intLimit:
        raise DownloadError("The answer was larger than expected.")
    try:
        return json.loads(bytData)
    except ValueError as excError:
        raise DownloadError("The answer could not be read.") from excError


def download(
    strUrl: str, pthTarget: Path, objTask: Task, *, strSha256: str = "", intSize: int = 0, intLimit: int = 1024**3
) -> Path:
    """Save to ``target`` only after the whole file arrived and its size and checksum matched."""
    intLimit = intSize or intLimit
    pthTarget.parent.mkdir(parents=True, exist_ok=True)
    pthPartial = pthTarget.with_name(pthTarget.name + ".part")
    objDigest = hashlib.sha256()
    intReceived = 0
    try:
        with _open(strUrl) as objResponse, pthPartial.open("wb") as filOutput:
            intExpected = int(objResponse.headers.get("Content-Length") or 0)
            if intExpected > intLimit:
                raise DownloadError("The download is larger than expected.")
            while bytChunk := objResponse.read(256 * 1024):
                objTask.check()
                intReceived += len(bytChunk)
                if intReceived > intLimit:
                    raise DownloadError("The download is larger than expected.")
                objDigest.update(bytChunk)
                filOutput.write(bytChunk)
                objTask.update(dblPercent=intReceived * 100 / intExpected if intExpected else None)
        if intExpected and intReceived != intExpected:
            raise DownloadError("The download stopped early. Try again.")
        if intSize and intReceived != intSize:
            raise DownloadError("The download is not the size it should be, so it was deleted.")
        if strSha256 and objDigest.hexdigest().lower() != strSha256.lower():
            raise DownloadError("The download does not match its published checksum, so it was deleted.")
        replace_with_retry(pthPartial, pthTarget)
        return pthTarget
    except OSError as excError:
        raise DownloadError("The download was interrupted.") from excError
    finally:
        with contextlib.suppress(OSError):
            pthPartial.unlink()
