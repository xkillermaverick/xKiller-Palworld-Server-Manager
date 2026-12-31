"""A copy of the backups on the internet: in a WebDAV folder, such as Nextcloud, or in S3 storage, such as Backblaze B2.

It works after each backup, beside everything else. What is newer here than the newest one there goes up, and old
scheduled ones there go away. Files with other names are never touched. A backup holds the passwords of the server too,
so the way there is secure, and only a computer of the home network may do without.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import html
import ipaddress
import re
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, unquote, urlsplit

from . import backup
from .download import USER_AGENT, closed
from .files import replace_with_retry
from .tasks import Task

if TYPE_CHECKING:
    from .engine import Engine

KEPT_AS = "away"  # What the password is called among the app's passwords.
CHUNK = 256 * 1024
MOST_WORDS = 8 * 1024 * 1024  # A longer list than this is none.


class AwayError(backup.BackupError):
    """The place on the internet did not do what was asked, in words the user can read."""


class _NoDetours(urllib.request.HTTPRedirectHandler):
    """Goes nowhere else: the password must not follow to another address."""

    def redirect_request(self, *_varAll: Any) -> None:
        """Refuses."""
        return


_objOpener = urllib.request.build_opener(_NoDetours)


def _at_home(strHost: str) -> bool:
    """Says if this is a computer of the home network, where a plain address will do."""
    with contextlib.suppress(ValueError):
        return ipaddress.ip_address(strHost).is_private
    return strHost == "localhost"


class Place:
    """A folder somewhere else. What the two kinds have in common."""

    def __init__(self, strAddress: str, strUser: str, strSecret: str) -> None:
        """Looks at the address before anything is sent."""
        objParts = urlsplit(strAddress.strip().rstrip("/"))
        strHost = objParts.hostname or ""
        if not strHost or objParts.scheme not in ("http", "https") or objParts.username or objParts.query:
            raise AwayError("That is not the address of a folder.")
        if objParts.scheme != "https" and not _at_home(strHost):
            raise AwayError("Without https, anybody on the way could read the password.")
        self.strBase, self.strPath = f"{objParts.scheme}://{objParts.netloc}", unquote(objParts.path)
        self.strHost, self.strUser, self.strSecret = objParts.netloc, strUser.strip(), strSecret

    def _headers(self, strWay: str, strPath: str, dicQuery: Mapping[str, str], strSum: str) -> dict[str, str]:
        """What proves who asks."""
        raise NotImplementedError

    def _ask(
        self,
        strWay: str,
        strPath: str,
        *,
        dicQuery: Mapping[str, str] | None = None,
        dicMore: Mapping[str, str] | None = None,
        pthFile: Path | None = None,
        objTask: Task | None = None,
    ) -> Any:
        """One question. Gives the open answer."""
        if strWhy := closed(self.strBase):
            raise AwayError(strWhy)
        dicQuery, strSum = dicQuery or {}, hashlib.sha256(b"").hexdigest()
        varBody: Iterator[bytes] | None = None
        dicAll = dict(dicMore or {})
        if pthFile is not None:
            with pthFile.open("rb") as filInput:
                strSum = hashlib.file_digest(filInput, "sha256").hexdigest()
            dicAll |= {"Content-Length": str(pthFile.stat().st_size), "Content-Type": "application/zip"}
            varBody = _pieces(pthFile, objTask or Task("Copy"))
        dicAll |= self._headers(strWay, strPath, dicQuery, strSum)
        strQuery = "&".join(
            f"{quote(strOne, safe='')}={quote(strIs, safe='')}" for strOne, strIs in sorted(dicQuery.items())
        )
        objRequest = urllib.request.Request(
            f"{self.strBase}{quote(strPath)}{'?' if strQuery else ''}{strQuery}",
            varBody,  # type: ignore[arg-type]
            {"User-Agent": USER_AGENT, **dicAll},
            method=strWay,
        )
        try:
            return _objOpener.open(objRequest, timeout=60)
        except urllib.error.HTTPError as excError:
            excError.close()
            strWords = {
                401: "The name or the password is wrong.",
                403: "The name or the password is wrong, or they may not write there.",
                404: "That folder is not there.",
                507: "There is no room left at that place.",
            }.get(excError.code, f"{self.strHost} answered with error {excError.code}.")
            raise AwayError(strWords) from excError
        except (OSError, ValueError) as excError:
            raise AwayError(f"Could not reach {self.strHost}. Check the internet connection.") from excError

    def _words(self, objAnswer: Any) -> str:
        """A short answer as text."""
        with objAnswer:
            return objAnswer.read(MOST_WORDS).decode("utf-8", "replace")

    def names(self) -> list[str]:
        """The backups that are there, newest first."""
        dicFound = {strName: tupIs for strName in set(self._list()) if (tupIs := backup.read_name(strName))}
        return sorted(dicFound, key=lambda strName: dicFound[strName][0], reverse=True)

    def _list(self) -> list[str]:
        """The names of all files."""
        raise NotImplementedError

    def put(self, pthFile: Path, objTask: Task) -> None:
        """Takes one file there."""
        self._ask("PUT", f"{self.strPath}/{pthFile.name}", pthFile=pthFile, objTask=objTask).close()

    def get(self, strName: str, pthFolder: Path, objTask: Task) -> Path:
        """Brings one back. It only gets its name when it is whole."""
        pthTarget = pthFolder / strName
        pthPart = pthTarget.with_suffix(".partial")
        try:
            with self._ask("GET", f"{self.strPath}/{strName}") as objAnswer, pthPart.open("wb") as filOutput:
                while bytChunk := objAnswer.read(CHUNK):
                    objTask.check()
                    filOutput.write(bytChunk)
            backup.check(pthPart)
            replace_with_retry(pthPart, pthTarget)
        except OSError as excError:
            raise AwayError(f"{strName} could not be brought back: {excError}") from excError
        finally:
            with contextlib.suppress(OSError):
                pthPart.unlink()
        return pthTarget

    def remove(self, strName: str) -> None:
        """Deletes one."""
        self._ask("DELETE", f"{self.strPath}/{strName}").close()


def _pieces(pthFile: Path, objTask: Task) -> Iterator[bytes]:
    """A file in pieces, so that a large one never fills the memory."""
    with pthFile.open("rb") as filInput:
        while bytChunk := filInput.read(CHUNK):
            objTask.check()
            yield bytChunk


class WebDav(Place):
    """A folder of Nextcloud, ownCloud, Synology, Koofr and everything else that knows WebDAV."""

    def _headers(self, strWay: str, strPath: str, dicQuery: Mapping[str, str], strSum: str) -> dict[str, str]:
        """The name and the password. The way there is secure."""
        return {"Authorization": "Basic " + base64.b64encode(f"{self.strUser}:{self.strSecret}".encode()).decode("ascii")}

    def _list(self) -> list[str]:
        """The last part of every address in the answer."""
        strSaid = self._words(self._ask("PROPFIND", self.strPath + "/", dicMore={"Depth": "1"}))
        lstPlaces = re.findall(r"<(?:\w+:)?href[^>]*>([^<]+)</", strSaid)
        return [unquote(html.unescape(strOne)).rstrip("/").rsplit("/", 1)[-1] for strOne in lstPlaces]

    def put(self, pthFile: Path, objTask: Task) -> None:
        """Takes one file there under another name first, so that half of one never looks like a backup."""
        strPart = f"{self.strPath}/{pthFile.name}.partial"
        self._ask("PUT", strPart, pthFile=pthFile, objTask=objTask).close()
        strTo = f"{self.strBase}{quote(f'{self.strPath}/{pthFile.name}')}"
        self._ask("MOVE", strPart, dicMore={"Destination": strTo, "Overwrite": "T"}).close()


class Bucket(Place):
    """S3 storage of Amazon, Backblaze, Cloudflare, Wasabi, MinIO and others. The first part of the path is the bucket."""

    dblNow: float | None = None  # Only the test has a time of its own.

    def _region(self) -> str:
        """The region out of the name of the server, such as s3.eu-central-1.amazonaws.com."""
        if self.strHost.endswith(".r2.cloudflarestorage.com"):
            return "auto"
        mchFound = re.search(r"(?:^|\.)s3[.-]([a-z]{2,}-[a-z0-9-]*\d)\.", self.strHost)
        return mchFound[1] if mchFound else "us-east-1"

    def _headers(self, strWay: str, strPath: str, dicQuery: Mapping[str, str], strSum: str) -> dict[str, str]:
        """The signature of Amazon, version 4. The key itself is never sent."""
        strAt = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(self.dblNow))
        dicSigned = {"host": self.strHost, "x-amz-content-sha256": strSum, "x-amz-date": strAt}
        strNames = ";".join(dicSigned)
        strAsked = "\n".join(
            (
                strWay,
                quote(strPath),
                "&".join(f"{quote(strOne, safe='')}={quote(strIs, safe='')}" for strOne, strIs in sorted(dicQuery.items())),
                *(f"{strOne}:{strIs}" for strOne, strIs in dicSigned.items()),
                "",
                strNames,
                strSum,
            )
        )
        lstScope = [strAt[:8], self._region(), "s3", "aws4_request"]
        bytKey = f"AWS4{self.strSecret}".encode()
        for strOne in lstScope:
            bytKey = hmac.digest(bytKey, strOne.encode(), "sha256")
        strScope = "/".join(lstScope)
        strOrder = f"AWS4-HMAC-SHA256\n{strAt}\n{strScope}\n{hashlib.sha256(strAsked.encode()).hexdigest()}"
        strSign = hmac.new(bytKey, strOrder.encode(), "sha256").hexdigest()
        return {
            "x-amz-content-sha256": strSum,
            "x-amz-date": strAt,
            "Authorization": f"AWS4-HMAC-SHA256 Credential={self.strUser}/{strScope},"
            f"SignedHeaders={strNames},Signature={strSign}",
        }

    def _list(self) -> list[str]:
        """Every file of the folder. Long lists come in parts."""
        strBucket, _, strFolder = self.strPath.strip("/").partition("/")
        if not strBucket:
            raise AwayError("The address has no bucket in it.")
        dicQuery = {"list-type": "2", "prefix": f"{strFolder}/" if strFolder else ""}
        lstAll: list[str] = []
        while True:
            strSaid = self._words(self._ask("GET", f"/{strBucket}", dicQuery=dicQuery))
            lstAll += [html.unescape(strOne) for strOne in re.findall(r"<Key>([^<]+)</Key>", strSaid)]
            mchMore = re.search(r"<NextContinuationToken>([^<]+)</", strSaid)
            if not mchMore:
                return [strOne.removeprefix(dicQuery["prefix"]) for strOne in lstAll]
            dicQuery["continuation-token"] = html.unescape(mchMore[1])


KINDS: Mapping[str, type[Place]] = {"webdav": WebDav, "s3": Bucket}


def place_of(objEngine: Engine) -> Place | None:
    """The place the user chose, or None while there is none."""
    objOptions = objEngine.settings.objBackup
    if objOptions.strAway not in KINDS or not objOptions.strAwayAddress.strip():
        return None
    strSecret = objEngine.objSecrets.get(KEPT_AS)
    return KINDS[objOptions.strAway](objOptions.strAwayAddress, objOptions.strAwayUser, strSecret)


def send_new(objPlace: Place, lstHere: Sequence[backup.Backup], intKeep: int, objTask: Task) -> int:
    """Takes what is new there, oldest first, and thins what was made on a timer. Says how many went up."""
    lstThere = objPlace.names()
    dblNewest = made_at(lstThere[0]) if lstThere else 0.0
    # Into an empty place only the newest goes. All of them at once could take a day.
    lstNew = [objOne for objOne in lstHere if objOne.dblMadeAt > dblNewest] if lstThere else list(lstHere[:1])
    for objOne in sorted(lstNew, key=lambda objOne: objOne.dblMadeAt):
        objPlace.put(objOne.pthLocation, objTask)
        lstThere.insert(0, objOne.pthLocation.name)
    lstTimed = [strName for strName in lstThere if (tupIs := backup.read_name(strName)) and tupIs[1] not in backup.WANTED]
    for strName in lstTimed[intKeep:]:
        objPlace.remove(strName)
    return len(lstNew)


def made_at(strName: str) -> float:
    """When a backup was made, by its name."""
    tupIs = backup.read_name(strName)
    return tupIs[0] if tupIs else 0.0


def bring_back(objPlace: Place, pthFolder: Path, intMost: int, objTask: Task) -> int:
    """Brings the newest ones back that are not here, such as on a new computer. Each one is opened. Says how many."""
    pthFolder.mkdir(parents=True, exist_ok=True)
    lstMissing = [strName for strName in objPlace.names() if not (pthFolder / strName).exists()][:intMost]
    for strName in lstMissing:
        objTask.update(f"Bringing back {strName}")
        objPlace.get(strName, pthFolder, objTask)
    return len(lstMissing)
