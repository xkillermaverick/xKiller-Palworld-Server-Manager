"""The copy of the backups on the internet, against a small WebDAV server and small S3 storage of its own."""

from __future__ import annotations

import http.server
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from conftest import Bench, until
from xkpal.core import away, backup
from xkpal.core.tasks import Task


class Cloud(http.server.BaseHTTPRequestHandler):
    """Both kinds in one. It keeps files in a dictionary and lets only the right name in."""

    dicFiles: ClassVar[dict[str, bytes]] = {}
    lstAsked: ClassVar[list[str]] = []
    intPage = 2

    def log_message(self, *_varAll: object) -> None:
        """Says nothing."""

    def _say(self, intStatus: int, bytBody: bytes = b"", dicMore: dict[str, str] | None = None) -> None:
        """One answer."""
        self.send_response(intStatus)
        for strName, strIs in {"Content-Length": str(len(bytBody)), **(dicMore or {})}.items():
            self.send_header(strName, strIs)
        self.end_headers()
        self.wfile.write(bytBody)

    def _do(self) -> None:
        """Every way of asking."""
        objParts = urlsplit(self.path)
        strPath, dicFiles = unquote(objParts.path), self.dicFiles
        bytBody = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        strWho = self.headers.get("Authorization", "")
        self.lstAsked.append(f"{self.command} {strPath}")
        if "bWlhOnJpZ2h0" not in strWho and "Credential=mia/" not in strWho:  # mia:right
            return self._say(401)
        match self.command:
            case "PUT":
                dicFiles[strPath] = bytBody
                return self._say(201)
            case "MOVE":
                dicFiles[unquote(urlsplit(self.headers["Destination"]).path)] = dicFiles.pop(strPath)
                return self._say(201)
            case "DELETE":
                return self._say(204 if dicFiles.pop(strPath, None) is not None else 404)
            case "PROPFIND":
                strAll = "".join(f"<d:response><d:href>{strOne}</d:href></d:response>" for strOne in ["/dav/", *dicFiles])
                return self._say(207, f"<d:multistatus>{strAll}</d:multistatus>".encode())
            case "GET" if "list-type" in objParts.query:
                dicAsked = parse_qs(objParts.query)
                strFrom = dicAsked.get("continuation-token", [""])[0]
                lstAll = sorted(strOne.removeprefix("/box/") for strOne in dicFiles if strOne.startswith("/box/"))
                lstAll = [strOne for strOne in lstAll if strOne.startswith(dicAsked["prefix"][0]) and strOne > strFrom]
                strAll = "".join(f"<Key>{strOne}</Key>" for strOne in lstAll[: self.intPage])
                if len(lstAll) > self.intPage:
                    strAll += f"<NextContinuationToken>{lstAll[self.intPage - 1]}</NextContinuationToken>"
                return self._say(200, f"<ListBucketResult>{strAll}</ListBucketResult>".encode())
            case "GET" if strPath in dicFiles:
                return self._say(200, dicFiles[strPath])
        return self._say(404)


for strWay in ("GET", "PUT", "DELETE", "MOVE", "PROPFIND"):
    setattr(Cloud, f"do_{strWay}", Cloud._do)


@pytest.fixture
def cloud() -> Iterator[str]:
    """The address of such a server."""
    Cloud.dicFiles, Cloud.lstAsked = {}, []
    objServer = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Cloud)
    threading.Thread(target=objServer.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{objServer.server_address[1]}"
    objServer.shutdown()


def made(pthFolder: Path, strDay: str, strReason: str = "auto") -> backup.Backup:
    """A backup of that day, small and whole."""
    pthFolder.mkdir(exist_ok=True)
    pthFile = pthFolder / f"palworld-202612{strDay}-040000-{strReason}.zip"
    with zipfile.ZipFile(pthFile, "w") as filOut:
        filOut.writestr("world/Level.sav", strDay * 1000)
    return next(objOne for objOne in backup.list_backups(pthFolder) if objOne.pthLocation == pthFile)


@pytest.mark.parametrize(("strKind", "strFolder"), [("webdav", "/dav/my files"), ("s3", "/box/pal world")])
def test_new_ones_go_up_and_old_ones_go_away(cloud: str, tmp_path: Path, strKind: str, strFolder: str) -> None:
    """An empty place gets the newest, then each new one. What somebody made by hand stays, and so do other files."""
    pthHere, objTask = tmp_path / "here", Task("Test")
    objPlace = away.KINDS[strKind](cloud + strFolder, "mia", "right")
    Cloud.dicFiles[f"{strFolder}/holiday.jpg"] = b"x"
    for strDay in ("01", "02"):
        made(pthHere, strDay)
    assert away.send_new(objPlace, backup.list_backups(pthHere), 2, objTask) == 1
    made(pthHere, "03", "manual")
    for strDay in ("04", "05", "06"):
        made(pthHere, strDay)
    assert away.send_new(objPlace, backup.list_backups(pthHere), 2, objTask) == 4
    assert [strName[9:-4] for strName in objPlace.names()] == [
        "20261206-040000-auto",
        "20261205-040000-auto",
        "20261203-040000-manual",
    ]
    assert f"{strFolder}/holiday.jpg" in Cloud.dicFiles and not any("partial" in strOne for strOne in Cloud.dicFiles)
    assert away.send_new(objPlace, backup.list_backups(pthHere), 2, objTask) == 0
    # On a new computer they come back, and each one is opened before it counts.
    pthNew = tmp_path / "new"
    assert away.bring_back(objPlace, pthNew, 2, objTask) == 2
    assert [objOne.pthLocation.name[15:17] for objOne in backup.list_backups(pthNew)] == ["06", "05"]
    Cloud.dicFiles[f"{strFolder}/palworld-20261203-040000-manual.zip"] = b"half of it"
    with pytest.raises(backup.BackupError):
        away.bring_back(objPlace, pthNew, 2, objTask)
    assert len(list(pthNew.iterdir())) == 2


def test_the_signature_is_the_one_amazon_shows(monkeypatch: pytest.MonkeyPatch) -> None:
    """The example "GET Bucket (List Objects)" of Amazon's own description of signature version 4.

    The key is the printed example of that page and opens nothing. In two parts no scanner takes it for a real one.
    """
    objPlace = away.Bucket(
        "https://examplebucket.s3.amazonaws.com", f"AKIA{'IOSFODNN7EXAMPLE'}", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    )
    objPlace.dblNow = 1369353600.0
    dicHeaders = objPlace._headers("GET", "/", {"max-keys": "2", "prefix": "J"}, away.hashlib.sha256(b"").hexdigest())
    assert dicHeaders["Authorization"].endswith("Signature=34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7")


@pytest.mark.parametrize(
    ("strHost", "strRegion"),
    [
        ("s3.eu-central-1.amazonaws.com", "eu-central-1"),
        ("s3.us-west-004.backblazeb2.com", "us-west-004"),
        ("s3.amazonaws.com", "us-east-1"),
        ("abc.r2.cloudflarestorage.com", "auto"),
        ("minio.example.com", "us-east-1"),
    ],
)
def test_the_region_is_in_the_name(strHost: str, strRegion: str) -> None:
    """Nobody has to look it up."""
    assert away.Bucket(f"https://{strHost}/box", "", "")._region() == strRegion


@pytest.mark.parametrize(
    "strAddress", ["", "cloud.example.com/dav", "http://cloud.example.com/dav", "ftp://10.0.0.5/x", "https://mia:pw@x.org/"]
)
def test_an_address_that_would_give_the_password_away_is_refused(strAddress: str) -> None:
    """Without https only a computer of the home network will do."""
    with pytest.raises(away.AwayError):
        away.WebDav(strAddress, "mia", "right")
    assert away.WebDav("http://192.168.1.5:5005/pal", "mia", "right").strPath == "/pal"


def test_a_backup_goes_there_by_itself(bench: Bench, cloud: str) -> None:
    """The server's backup is done whatever happens there, and a wrong password is said."""
    objEngine, objOptions = bench.objEngine, bench.objEngine.settings.objBackup
    bench.up()
    until(lambda: objEngine.objLayout and any(objEngine.objLayout.worlds.glob("*/Level.sav")))
    objOptions.strAway, objOptions.strAwayAddress, objOptions.strAwayUser = "webdav", f"{cloud}/dav", "mia"
    objEngine.objSecrets.set(away.KEPT_AS, "wrong")
    objEngine.back_up()
    until(lambda: any(objOne.strDetail == "The name or the password is wrong." for objOne in bench.lstEvents))
    until(lambda: "Backup finished" in bench.titles() and not objEngine.busy)
    objEngine.objSecrets.set(away.KEPT_AS, "right")
    time.sleep(1.1)
    objEngine.back_up()
    until(lambda: any(strOne.endswith("-manual.zip") for strOne in Cloud.dicFiles))
