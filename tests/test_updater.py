"""The app's own updater, against a made-up website and a made-up GitHub."""

import base64
import hashlib
import io
import json
import urllib.error
import zipfile

import pytest

from xkpal import HOMEPAGE, NAMES, services
from xkpal.core import download as net
from xkpal.core import proof
from xkpal.core.download import DownloadError
from xkpal.core.parts import updater
from xkpal.core.tasks import Task

# There is no such package for every computer the app runs on, an Intel Mac for example.
Ed25519PrivateKey = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519").Ed25519PrivateKey

# Whoever builds the app, for these tests.
_SIGNER = Ed25519PrivateKey.generate()


def package(bytMarker: bytes = b"new") -> bytes:
    """A zip file like the one of a real release: the version that runs with Python."""
    filData = io.BytesIO()
    with zipfile.ZipFile(filData, "w") as filArchive:
        filArchive.writestr("xKiller Outpost/launch.py", bytMarker)
        filArchive.writestr("xKiller Outpost/src/xkpal/__init__.py", bytMarker)
    return filData.getvalue()


def answer(bytData: bytes, strVersion: str = "9.1.0", **dicChanges) -> dict:
    """What the website answers when it is asked for a new version, signed by the makers of the app."""
    dicAnswer = {
        "version": strVersion,
        "file": f"xKiller-Palworld-Manager-{strVersion}.zip",
        "size": len(bytData),
        "sha256": hashlib.sha256(bytData).hexdigest(),
        "notes": "What's new",
        **dicChanges,
    }
    return {"sign": base64.b64encode(_SIGNER.sign(proof.update_words(dicAnswer))).decode(), **dicAnswer}


class Answer(io.BytesIO):
    """A page as it comes from the web."""

    def __init__(self, bytData: bytes) -> None:
        """Remembers the data and says how long it is."""
        super().__init__(bytData)
        self.headers = {"Content-Length": str(len(bytData))}

    @property
    def status(self) -> int:
        """All of it, not a part."""
        return 200


@pytest.fixture(autouse=True)
def _makers(monkeypatch):
    """The app knows the signer of these tests."""
    monkeypatch.setattr(services, "UPDATE_KEYS", (_SIGNER.public_key().public_bytes_raw().hex(),))


@pytest.fixture
def web(monkeypatch):
    """Addresses and what they answer. Anything else cannot be reached."""
    dicPages: dict[str, bytes] = {}
    lstAsked: list[str] = []

    class Opener:
        """Stands in for the part that opens web addresses."""

        def open(self, objRequest, timeout):
            """Gives the page, or fails like a broken connection."""
            lstAsked.append(objRequest.full_url)
            if objRequest.full_url not in dicPages:
                raise urllib.error.URLError("no such place")
            return Answer(dicPages[objRequest.full_url])

    monkeypatch.setattr(net, "_objOpener", Opener())
    dicPages["asked"] = lstAsked  # type: ignore[assignment]
    return dicPages


def github(bytData: bytes, strVersion: str = "2.0.5") -> bytes:
    """What GitHub answers when it is asked for the newest release, with the files for new people first."""
    lstAssets = [
        {
            "name": f"xKiller-Palworld-Manager-{strVersion}{strKind}.zip",
            "size": len(bytData),
            "digest": "sha256:" + hashlib.sha256(bytData).hexdigest(),
            "browser_download_url": f"{HOMEPAGE}/releases/download/v{strVersion}/a{strKind}.zip",
        }
        for strKind in ("-windows-x64-portable", "-mac-arm64-portable", "")
    ]
    return json.dumps({"tag_name": f"v{strVersion}", "body": "From GitHub", "assets": lstAssets}).encode()


def test_versions_compare_as_numbers():
    assert updater.is_newer("1.10", "1.9")
    assert updater.is_newer("2.0.10", "2.0.9")
    assert not updater.is_newer("1.6.0", "2.0.0")
    assert not updater.is_newer("2.0", "2.0.0")


def test_website_is_asked_first(web):
    bytData = package()
    web[services.UPDATE_CHECK] = json.dumps(answer(bytData)).encode()
    objRelease = updater.latest_release(updater.ask_website())
    assert objRelease.strVersion == "9.1.0"
    assert objRelease.strNotes == "What's new"
    assert objRelease.strUrl == "https://xkillerclan.com/api/apps/file/xKiller-Palworld-Manager-9.1.0.zip"
    assert web["asked"] == [services.UPDATE_CHECK]


@pytest.mark.parametrize("finished", [True, False])
def test_every_kind_of_copy_gets_the_same_package(web, monkeypatch, finished):
    monkeypatch.setattr(updater, "is_finished", lambda: finished)
    web[updater.GITHUB] = github(package())
    assert updater.latest_release(None).strUrl.endswith("/a.zip")


def test_the_repository_may_get_its_new_name(web):
    """GitHub answers the old address with files at the new one. Somebody else's repository still does not count."""
    bytOld = HOMEPAGE.encode()
    for strName in NAMES:
        web[updater.GITHUB] = github(package()).replace(bytOld, f"https://github.com/{strName}".encode())
        assert updater.latest_release(None).strUrl.startswith(f"https://github.com/{strName}/")
    web[updater.GITHUB] = github(package()).replace(bytOld, b"https://github.com/somebody/xKiller-Outpost")
    assert updater.latest_release(None).strUrl == ""


@pytest.mark.parametrize("reply", [None, b"<html>Coming soon</html>", b"[]", b'{"version": "soon"}'])
def test_github_is_used_when_the_website_gives_no_answer(web, reply):
    if reply is not None:
        web[services.UPDATE_CHECK] = reply
    web[updater.GITHUB] = github(package())
    objRelease = updater.latest_release(updater.ask_website())
    assert (objRelease.strVersion, objRelease.strNotes) == ("2.0.5", "From GitHub")


@pytest.mark.parametrize(
    "change",
    [
        {"file": "../../evil.zip"},
        {"file": "https://elsewhere.example/a.zip"},
        {"file": "a.exe"},
        {"size": 0},
        {"size": "lots"},
        {"size": 10**12},
        {"sha256": "abc"},
    ],
)
def test_unusable_answers_are_refused(change):
    with pytest.raises(DownloadError):
        updater.from_website(answer(b"x", **change))


@pytest.mark.parametrize("change", [{"sign": ""}, {"sign": "abc"}, {"sha256": "a" * 64}, {"version": "9.9.9"}, {"size": 9}])
def test_a_package_somebody_else_made_is_not_taken_from_the_website(web, change):
    """Not even when the website itself was broken into. The update then comes from GitHub."""
    web[services.UPDATE_CHECK] = json.dumps({**answer(package()), **change}).encode()
    web[updater.GITHUB] = github(package())
    assert updater.latest_release(updater.ask_website()).strNotes == "From GitHub"


def test_package_is_checked_then_unpacked(web, tmp_path):
    bytData = package()
    objRelease = updater.from_website(answer(bytData))
    web[objRelease.strUrl] = bytData
    pthFolder = updater.fetch(objRelease, tmp_path, Task("Update"))
    assert (pthFolder / "launch.py").read_bytes() == b"new"
    assert [varItem.name for varItem in tmp_path.iterdir()] == ["update"]


@pytest.mark.parametrize("sent", [package(b"bad"), package()[:-5], package() + b"extra"])
def test_wrong_size_or_checksum_is_deleted(web, tmp_path, sent):
    objRelease = updater.from_website(answer(package()))
    web[objRelease.strUrl] = sent
    with pytest.raises(DownloadError):
        updater.fetch(objRelease, tmp_path, Task("Update"))
    assert list(tmp_path.iterdir()) == []


def test_package_without_the_app_is_refused(web, tmp_path):
    filData = io.BytesIO()
    with zipfile.ZipFile(filData, "w") as filArchive:
        filArchive.writestr("readme.txt", "hello")
    objRelease = updater.from_website(answer(filData.getvalue()))
    web[objRelease.strUrl] = filData.getvalue()
    with pytest.raises(DownloadError):
        updater.fetch(objRelease, tmp_path, Task("Update"))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "name", ["../evil.txt", "a/../../evil.txt", "/evil.txt", "C:/evil.txt", "..\\evil.txt", "\\\\pc\\evil.txt"]
)
def test_package_may_not_write_outside_its_folder(web, tmp_path, name):
    filData = io.BytesIO(package())
    with zipfile.ZipFile(filData, "a") as filArchive:
        filArchive.writestr(name, "evil")
    objRelease = updater.from_website(answer(filData.getvalue()))
    web[objRelease.strUrl] = filData.getvalue()
    with pytest.raises(DownloadError, match="outside its own folder"):
        updater.fetch(objRelease, tmp_path, Task("Update"))
    assert list(tmp_path.iterdir()) == []


def test_secure_address_may_not_lead_to_an_insecure_one():
    objRequest = net.urllib.request.Request("https://xkillerclan.com/a")
    with pytest.raises(urllib.error.URLError):
        net._SecureRedirects().redirect_request(objRequest, None, 302, "", {}, "http://xkillerclan.com/a")
