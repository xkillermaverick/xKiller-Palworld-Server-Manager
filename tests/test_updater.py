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


def package(marker: bytes = b"new") -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(f"xKiller Palworld Server Manager/{PROGRAM}", marker)
        archive.writestr("xKiller Palworld Server Manager/_internal/library.txt", marker)
    return data.getvalue()


def answer(data: bytes, version: str = "2.1.0", **changes) -> dict:
    return {
        "version": version,
        "file": f"xKiller-Palworld-Manager-{version}.zip",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "sign": "abc",
        "notes": "What is new",
        **changes,
    }


class Answer(io.BytesIO):
    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


@pytest.fixture
def web(monkeypatch):
    """Addresses and what they answer. Anything else cannot be reached."""
    pages: dict[str, bytes] = {}
    asked: list[str] = []

    class Opener:
        def open(self, request, timeout):
            asked.append(request.full_url)
            if request.full_url not in pages:
                raise urllib.error.URLError("no such place")
            return Answer(pages[request.full_url])

    monkeypatch.setattr(net, "_opener", Opener())
    monkeypatch.setattr(updater, "WINDOWS", True)
    pages["asked"] = asked  # type: ignore[assignment]
    return pages


def github(data: bytes, version: str = "2.0.5") -> bytes:
    asset = {
        "name": f"xKiller-Palworld-Manager-{version}.zip",
        "size": len(data),
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "browser_download_url": f"{HOMEPAGE}/releases/download/v{version}/a.zip",
    }
    return json.dumps({"tag_name": f"v{version}", "body": "From GitHub", "assets": [asset]}).encode()


def test_versions_compare_as_numbers():
    assert updater.is_newer("1.10", "1.9")
    assert updater.is_newer("2.0.10", "2.0.9")
    assert not updater.is_newer("1.6.0", "2.0.0")
    assert not updater.is_newer("2.0", "2.0.0")


def test_website_is_asked_first(web):
    data = package()
    web[services.UPDATE_CHECK] = json.dumps(answer(data)).encode()
    release = updater.latest_release()
    assert release.version == "2.1.0"
    assert release.notes == "What is new"
    assert release.url == "https://xkillerclan.com/api/apps/file/xKiller-Palworld-Manager-2.1.0.zip"
    assert web["asked"] == [services.UPDATE_CHECK]


def test_linux_and_mac_ask_github_only(web, monkeypatch):
    monkeypatch.setattr(updater, "WINDOWS", False)
    web[services.UPDATE_CHECK] = json.dumps(answer(package())).encode()
    web[updater.GITHUB] = github(package())
    assert updater.latest_release().version == "2.0.5"
    assert web["asked"] == [updater.GITHUB]


@pytest.mark.parametrize("reply", [None, b"<html>Coming soon</html>", b"[]", b'{"version": "soon"}'])
def test_github_is_used_when_the_website_gives_no_answer(web, reply):
    if reply is not None:
        web[services.UPDATE_CHECK] = reply
    web[updater.GITHUB] = github(package())
    release = updater.latest_release()
    assert (release.version, release.notes) == ("2.0.5", "From GitHub")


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
    data = package()
    release = updater.from_website(answer(data))
    web[release.url] = data
    folder = updater.fetch(release, tmp_path, Task("Update"))
    assert (folder / PROGRAM).read_bytes() == b"new"
    assert [item.name for item in tmp_path.iterdir()] == ["update"]


@pytest.mark.parametrize("sent", [package(b"bad"), package()[:-5], package() + b"extra"])
def test_wrong_size_or_checksum_is_deleted(web, tmp_path, sent):
    release = updater.from_website(answer(package()))
    web[release.url] = sent
    with pytest.raises(DownloadError):
        updater.fetch(release, tmp_path, Task("Update"))
    assert list(tmp_path.iterdir()) == []


def test_package_without_the_app_is_refused(web, tmp_path):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("readme.txt", "hello")
    release = updater.from_website(answer(data.getvalue()))
    web[release.url] = data.getvalue()
    with pytest.raises(DownloadError):
        updater.fetch(release, tmp_path, Task("Update"))
    assert list(tmp_path.iterdir()) == []


def test_secure_address_may_not_lead_to_an_insecure_one():
    request = net.urllib.request.Request("https://xkillerclan.com/a")
    with pytest.raises(urllib.error.URLError):
        net._SecureRedirects().redirect_request(request, None, 302, "", {}, "http://xkillerclan.com/a")


def installed(folder: Path, marker: str) -> Path:
    (folder / "_internal").mkdir(parents=True)
    (folder / "app.exe").write_text(marker)
    (folder / "_internal" / "library.txt").write_text(marker)
    return folder


def test_swap_replaces_only_the_program(tmp_path):
    target = installed(tmp_path / "old", "old")
    (target / "portable.txt").touch()
    (target / "data").mkdir()
    (target / "data" / "settings.json").write_text("mine")
    swap.replace_program(installed(tmp_path / "new", "new"), target, "app.exe")
    assert (target / "app.exe").read_text() == "new"
    assert (target / "_internal" / "library.txt").read_text() == "new"
    assert (target / "data" / "settings.json").read_text() == "mine"


def test_failed_swap_puts_the_old_version_back(tmp_path, monkeypatch):
    target = installed(tmp_path / "old", "old")
    new = installed(tmp_path / "new", "new")

    def no_space(*_arguments, **_options):
        raise OSError("disk full")

    monkeypatch.setattr(swap.shutil, "copytree", no_space)
    with pytest.raises(OSError, match="disk full"):
        swap.replace_program(new, target, "app.exe")
    assert (target / "app.exe").read_text() == "old"
    assert (target / "_internal" / "library.txt").read_text() == "old"
    assert sorted(item.name for item in target.iterdir()) == ["_internal", "app.exe"]
