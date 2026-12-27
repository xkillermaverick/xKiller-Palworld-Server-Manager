"""The app's own updater, against a made-up website and a made-up GitHub."""

import hashlib
import io
import json
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

from xkpal import HOMEPAGE, services
from xkpal.core import download as net
from xkpal.core import swap
from xkpal.core.download import DownloadError
from xkpal.core.parts import updater
from xkpal.core.tasks import Task

PROGRAM = Path(sys.executable).name


def package(bytMarker: bytes = b"new") -> bytes:
    """A zip file like the one of a real release: the version that runs with Python."""
    filData = io.BytesIO()
    with zipfile.ZipFile(filData, "w") as filArchive:
        filArchive.writestr("xKiller Palworld Server Manager/launch.py", bytMarker)
        filArchive.writestr("xKiller Palworld Server Manager/src/xkpal/__init__.py", bytMarker)
    return filData.getvalue()


def program_package(bytMarker: bytes = b"new") -> bytes:
    """A zip file like the one of a real release: the finished Windows program."""
    filData = io.BytesIO()
    with zipfile.ZipFile(filData, "w") as filArchive:
        filArchive.writestr(f"xKiller Palworld Server Manager/{PROGRAM}", bytMarker)
        filArchive.writestr("xKiller Palworld Server Manager/_internal/library.txt", bytMarker)
    return filData.getvalue()


def answer(bytData: bytes, strVersion: str = "2.1.0", **dicChanges) -> dict:
    """What the website answers when it is asked for a new version."""
    return {
        "version": strVersion,
        "file": f"xKiller-Palworld-Manager-{strVersion}.zip",
        "size": len(bytData),
        "sha256": hashlib.sha256(bytData).hexdigest(),
        "sign": "abc",
        "notes": "What is new",
        **dicChanges,
    }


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
    monkeypatch.setattr(updater, "WINDOWS", True)
    dicPages["asked"] = lstAsked  # type: ignore[assignment]
    return dicPages


def github(bytData: bytes, strVersion: str = "2.0.5") -> bytes:
    """What GitHub answers when it is asked for the newest release, with a package for each kind of copy."""
    lstAssets = [
        {
            "name": f"xKiller-Palworld-Server-Manager-{strVersion}{strKind}.zip",
            "size": len(bytData),
            "digest": "sha256:" + hashlib.sha256(bytData).hexdigest(),
            "browser_download_url": f"{HOMEPAGE}/releases/download/v{strVersion}/a{strKind}.zip",
        }
        for strKind in ("-windows", "")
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
    assert objRelease.strVersion == "2.1.0"
    assert objRelease.strNotes == "What is new"
    assert objRelease.strUrl == "https://xkillerclan.com/api/apps/file/xKiller-Palworld-Manager-2.1.0.zip"
    assert web["asked"] == [services.UPDATE_CHECK]


def test_a_finished_program_outside_windows_updates_from_github_only(web, monkeypatch):
    monkeypatch.setattr(updater, "WINDOWS", False)
    monkeypatch.setattr(updater, "is_frozen", lambda: True)
    web[services.UPDATE_CHECK] = json.dumps(answer(package())).encode()
    web[updater.GITHUB] = github(package())
    objRelease = updater.latest_release(updater.ask_website())
    assert objRelease.strVersion == "2.0.5"
    assert web["asked"] == [services.UPDATE_CHECK, updater.GITHUB]


@pytest.mark.parametrize(("frozen", "file"), [(True, "a-windows.zip"), (False, "a.zip")])
def test_github_gives_the_package_for_this_kind_of_copy(web, monkeypatch, frozen, file):
    monkeypatch.setattr(updater, "is_frozen", lambda: frozen)
    web[updater.GITHUB] = github(package())
    assert updater.latest_release(None).strUrl.endswith("/" + file)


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


def test_package_is_checked_then_unpacked(web, tmp_path):
    bytData = package()
    objRelease = updater.from_website(answer(bytData))
    web[objRelease.strUrl] = bytData
    pthFolder = updater.fetch(objRelease, tmp_path, Task("Update"))
    assert (pthFolder / "launch.py").read_bytes() == b"new"
    assert [varItem.name for varItem in tmp_path.iterdir()] == ["update"]


def test_finished_program_wants_a_finished_program(web, tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "is_frozen", lambda: True)
    for bytData, blnRight in ((program_package(), True), (package(), False)):
        objRelease = updater.from_website(answer(bytData))
        web[objRelease.strUrl] = bytData
        if blnRight:
            assert (updater.fetch(objRelease, tmp_path, Task("Update")) / PROGRAM).read_bytes() == b"new"
        else:
            with pytest.raises(DownloadError):
                updater.fetch(objRelease, tmp_path, Task("Update"))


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


def installed(pthFolder: Path, strMarker: str) -> Path:
    """Lays out an installed app."""
    (pthFolder / "_internal").mkdir(parents=True)
    (pthFolder / "app.exe").write_text(strMarker)
    (pthFolder / "_internal" / "library.txt").write_text(strMarker)
    return pthFolder


def test_swap_replaces_only_the_program(tmp_path):
    pthTarget = installed(tmp_path / "old", "old")
    (pthTarget / "portable.txt").touch()
    (pthTarget / "data").mkdir()
    (pthTarget / "data" / "settings.json").write_text("mine")
    swap.replace_program(installed(tmp_path / "new", "new"), pthTarget, "app.exe")
    assert (pthTarget / "app.exe").read_text() == "new"
    assert (pthTarget / "_internal" / "library.txt").read_text() == "new"
    assert (pthTarget / "data" / "settings.json").read_text() == "mine"


def test_failed_swap_puts_the_old_version_back(tmp_path, monkeypatch):
    pthTarget = installed(tmp_path / "old", "old")
    pthNew = installed(tmp_path / "new", "new")

    def no_space(*_tupArguments, **_dicOptions):
        raise OSError("disk full")

    monkeypatch.setattr(swap.shutil, "copytree", no_space)
    with pytest.raises(OSError, match="disk full"):
        swap.replace_program(pthNew, pthTarget, "app.exe")
    assert (pthTarget / "app.exe").read_text() == "old"
    assert (pthTarget / "_internal" / "library.txt").read_text() == "old"
    assert sorted(pthItem.name for pthItem in pthTarget.iterdir()) == ["_internal", "app.exe"]
