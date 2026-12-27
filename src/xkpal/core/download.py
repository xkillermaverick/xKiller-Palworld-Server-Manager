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
    pass


class _SecureRedirects(urllib.request.HTTPRedirectHandler):
    """A secure address may only lead to another secure address."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("The address led to an insecure one.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SecureRedirects)


def _open(url: str, timeout: float = 30, headers: dict[str, str] | None = None) -> Any:
    if not url.lower().startswith("https://"):
        raise DownloadError("Downloads must use a secure https address.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        return _opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        error.close()
        raise DownloadError(f"{request.host} answered with error {error.code}.") from error
    except (OSError, ValueError) as error:
        raise DownloadError(f"Could not reach {request.host}. Check the internet connection.") from error


def fetch_json(url: str, *, limit: int = 4 * 1024 * 1024, headers: dict[str, str] | None = None, timeout: float = 30) -> Any:
    try:
        with _open(url, timeout, headers) as response:
            data = response.read(limit + 1)
    except OSError as error:
        raise DownloadError("The download was interrupted.") from error
    if len(data) > limit:
        raise DownloadError("The answer was larger than expected.")
    try:
        return json.loads(data)
    except ValueError as error:
        raise DownloadError("The answer could not be read.") from error


def download(url: str, target: Path, task: Task, *, sha256: str = "", size: int = 0, limit: int = 1024**3) -> Path:
    """Save to ``target`` only after the whole file arrived and its size and checksum matched."""
    limit = size or limit
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    received = 0
    try:
        with _open(url) as response, partial.open("wb") as output:
            expected = int(response.headers.get("Content-Length") or 0)
            if expected > limit:
                raise DownloadError("The download is larger than expected.")
            while chunk := response.read(256 * 1024):
                task.check()
                received += len(chunk)
                if received > limit:
                    raise DownloadError("The download is larger than expected.")
                digest.update(chunk)
                output.write(chunk)
                task.update(percent=received * 100 / expected if expected else None)
        if expected and received != expected:
            raise DownloadError("The download stopped early. Try again.")
        if size and received != size:
            raise DownloadError("The download is not the size it should be, so it was deleted.")
        if sha256 and digest.hexdigest().lower() != sha256.lower():
            raise DownloadError("The download does not match its published checksum, so it was deleted.")
        replace_with_retry(partial, target)
        return target
    except OSError as error:
        raise DownloadError("The download was interrupted.") from error
    finally:
        with contextlib.suppress(OSError):
            partial.unlink()
