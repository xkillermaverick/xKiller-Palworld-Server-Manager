"""New versions of the programs behind websites: going back, clearing up, and taking away what nobody uses."""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QPushButton

from conftest import free_port, spin, until
from xkpal.core.download import DownloadError
from xkpal.core.hosting import backends, front
from xkpal.core.hosting.door import DIRECT, TUNNEL
from xkpal.core.hosting.kit import Kit, KitError
from xkpal.core.hosting.makers import CADDY, NGINX, Program, Release
from xkpal.core.settings import WebsiteSettings, WebsitesSettings
from xkpal.core.tasks import Task
from xkpal.core.websites import house, php, webserver
from xkpal.core.websites.database import Database

PHP = backends.PHPS[1]


def _lay(objKit: Kit, objProgram: Program, *tupVersions: str) -> None:
    """Puts empty files where the versions would be. The first one is in use."""
    for strVersion in tupVersions:
        pthFile = objKit.pthFolder / objProgram.strId / strVersion / objProgram.strFile
        pthFile.parent.mkdir(parents=True)
        pthFile.touch()
    objKit._keep(objProgram, dict(zip(("version", "before"), tupVersions, strict=False)))


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A house whose programs are only played. The first version of PHP in it never starts."""
    objKit = Kit(tmp_path / "programs")
    _lay(objKit, CADDY, "2.10.2")
    intPhp = free_port()

    def prepare(_objKit, objSite, _pthOwn, _pthRun, *_tupMore) -> SimpleNamespace:
        """The old version opens its port. The new one says why it cannot."""
        strOpen = f"import socket,time;s=socket.create_server(('127.0.0.1',{intPhp}));time.sleep(60)"
        strCode = strOpen if objKit.version(PHP) == "8.4.1" else "print('a part is missing')"
        return SimpleNamespace(
            lstCommand=[sys.executable, "-c", strCode],
            dicMore=php.surroundings(tmp_path),
            objPlace=webserver.Place(objSite, intPhpPort=intPhp),
        )

    monkeypatch.setattr(php, "prepare", prepare)
    monkeypatch.setattr(house.House, "_serve", lambda *_tupMore: None)
    monkeypatch.setattr(house.House, "_wait", lambda *_tupMore: None)
    monkeypatch.setattr(house.House, "_ask", lambda *_tupMore: "")
    monkeypatch.setattr(house.House, "works_now", lambda objSelf, _objPlace: "one" in objSelf._dicPhps)
    objHouse = house.House(objKit, tmp_path / "data", lambda: None, lambda _objSite: "x" * 20)
    (tmp_path / "site").mkdir()
    (tmp_path / "data" / "one").mkdir(parents=True)
    yield objHouse
    objHouse.stop()


def _choices(pthParent: Path) -> WebsitesSettings:
    """One website with PHP."""
    return WebsitesSettings(
        lstSites=[WebsiteSettings("one", "One", str(pthParent / "site"), strPhp=PHP.strId, intPort=free_port())]
    )


def test_a_new_php_that_never_starts_gives_way(home: house.House, tmp_path: Path) -> None:
    """One failure can be bad luck. After the second one the version before is back, and it stays."""
    _lay(home.objKit, PHP, "8.4.2", "8.4.1")
    objChoices = _choices(tmp_path)
    home.bring(objChoices)
    assert "a part is missing" in home.dicStates["one"]
    assert home.objKit.version(PHP) == "8.4.2"
    home.bring(objChoices)
    assert home.objKit.version(PHP) == "8.4.1"
    home.objKit.dicNewest[PHP.strId] = Release("8.4.2", "", "")
    assert home.objKit.newer(PHP) == "", "it is not offered again"
    home.bring(objChoices)
    assert home.dicStates["one"] == ""


def test_the_version_before_goes_once_the_new_one_has_run(
    home: house.House, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ten minutes without trouble are enough."""
    _lay(home.objKit, PHP, "8.4.1", "8.4.0")
    home.bring(_choices(tmp_path))
    assert not home.proved()
    dblNow = time.monotonic()
    monkeypatch.setattr(house.time, "monotonic", lambda: dblNow + 700)
    assert home.proved()
    home.settle()
    assert not home.proved()
    assert not (home.objKit.pthFolder / PHP.strId / "8.4.0").exists()
    assert home.objKit.version(PHP) == "8.4.1"


def test_databases_are_copied_before_a_step(tmp_path: Path) -> None:
    """No line can go back, so the files from before stay. Within a line nothing is copied."""
    objKit = Kit(tmp_path / "programs")
    objData = Database(objKit, tmp_path / "database")
    (tmp_path / "database" / "files").mkdir(parents=True)
    (tmp_path / "database" / "files" / "ibdata1").write_text("rows", "utf-8")
    pthLine = tmp_path / "database" / "line.txt"
    objKit.version = lambda _objProgram: "12.3.1"
    objData._copy_before_step()
    pthLine.write_text("12.3", "utf-8")
    objData._copy_before_step()
    assert not list((tmp_path / "database").glob("before-*"))
    (tmp_path / "database" / "before-10.11").mkdir()
    pthLine.write_text("11.8", "utf-8")
    objData._copy_before_step()
    assert [pthOne.name for pthOne in (tmp_path / "database").glob("before-*")] == ["before-11.8"]
    assert (tmp_path / "database" / "before-11.8" / "ibdata1").read_text("utf-8") == "rows"


def test_only_lines_with_fixes_are_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    """One that ended is no choice any more, and then the page shows a way on."""

    def line(strId: str, strEnd: str, strKind: str = "Long Term Support") -> dict[str, str]:
        """How MariaDB describes one."""
        return {
            "release_id": strId,
            "release_status": "Stable",
            "release_support_type": strKind,
            "release_eol_date": strEnd,
        }

    lstAll = [line("12.3", "2099-01-01"), line("12.2", "2099-01-01", "Rolling"), line("10.6", "2026-07-06")]
    monkeypatch.setattr(backends, "fetch_json", lambda _strAddress: {"major_releases": lstAll})
    assert backends._mariadb_lines() == [("12.3", "2099-01-01")]


@pytest.fixture
def websites(bench, monkeypatch: pytest.MonkeyPatch):
    """The feature. It starts nothing and downloads nothing."""
    monkeypatch.setattr("xkpal.core.parts.websites.Websites._bring", lambda _objSelf: None)
    monkeypatch.setattr("xkpal.core.parts.websites.Websites._lead", lambda _objSelf: None)
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    return bench.objEngine.objFeatures.get("websites")


def test_another_way_for_the_names(websites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Everything is made ready first. The choice only counts when that worked."""
    lstDone: list[str] = []
    monkeypatch.setattr(websites, "install_program", lambda objProgram, *_tupMore: lstDone.append(objProgram.strId))
    monkeypatch.setattr(front, "give_rights", lambda *_tupMore: lstDone.append("rights"))
    monkeypatch.setattr("xkpal.core.firewall.allow", lambda *_tupMore: None)

    def connect(_objKit, strName: str, _objTask, *, blnReplace: bool) -> None:
        """Cloudflare says no the first time."""
        if not blnReplace:
            raise KitError("no")
        lstDone.append(strName)

    monkeypatch.setattr("xkpal.core.hosting.tunnel.connect", connect)
    websites.set_way(TUNNEL, Task("Saving"))
    assert (websites.options.strWay, lstDone) == (TUNNEL, []), "without a name there is nothing to do"
    websites.set_way("", Task("Saving"))
    websites.options.lstSites = [
        WebsiteSettings("a", "A", str(tmp_path), strAddress="a.example.com"),
        WebsiteSettings("b", "B", str(tmp_path), strAddress="b.example.com"),
    ]
    with pytest.raises(KitError):
        websites.set_way(TUNNEL, Task("Saving"))
    assert (websites.options.strWay, lstDone) == ("", ["cloudflared"])
    lstDone.clear()
    websites.set_way(TUNNEL, Task("Saving"), blnReplace=True)
    assert (websites.options.strWay, lstDone) == (TUNNEL, ["cloudflared", "a.example.com", "b.example.com"])
    lstDone.clear()
    websites.set_way(DIRECT, Task("Saving"))
    assert (websites.options.strWay, lstDone) == (DIRECT, ["caddy", "rights"])


def test_another_web_server(websites, monkeypatch: pytest.MonkeyPatch) -> None:
    """One that is here is only touched when another version was picked."""
    lstDone: list[tuple[str, str]] = []
    monkeypatch.setattr(websites, "install_program", lambda _objProgram, _objTask, strLine: lstDone.append(("new", strLine)))
    monkeypatch.setattr(websites, "update_program", lambda _objProgram, _objTask, strLine: lstDone.append(("line", strLine)))
    websites.set_server("nginx", "1.30", Task("Changing"))
    _lay(websites.objKit, NGINX, "1.30.1")
    websites.set_server("nginx", "", Task("Changing"))
    websites.set_server("nginx", "1.28", Task("Changing"))
    assert lstDone == [("new", "1.30"), ("line", "1.28")]
    assert websites.options.strWebServer == "nginx"


def test_the_updates_page_shows_them(bench, websites, window, tmp_path: Path) -> None:
    """What no website uses can go. What one uses cannot, also when that website is off."""
    _lay(websites.objKit, PHP, "8.4.1")
    _lay(websites.objKit, CADDY, "2.10.2")
    websites.options.lstSites = [WebsiteSettings("a", "A", str(tmp_path), strPhp=PHP.strId, blnOn=False)]
    window.open("updates")
    wgtRow = window.page.dicPrograms[PHP]
    window.page.refresh()
    assert not wgtRow.isHidden()
    assert not window.page.dicPrograms[CADDY].isHidden(), "the control panel is off, and it still shows"
    assert wgtRow.btnMore.isHidden()
    with pytest.raises(KitError, match="uses"):
        websites.remove_program(PHP)
    websites.objKit.dicNewest[PHP.strId] = Release("8.4.2", "", "")
    window.page.refresh()
    assert "Version 8.4.2 is out" in wgtRow.lblState.text()
    websites.options.lstSites = []
    window.page.refresh()
    setShown = {btnOne.text() for btnOne in wgtRow.findChildren(QPushButton) if not btnOne.isHidden()}
    assert setShown == {"Update", "Remove"}
    wgtRow.btnMore.click()
    spin(lambda: wgtRow.isHidden())
    assert websites.objKit.version(PHP) == ""
    assert not (websites.objKit.pthFolder / PHP.strId).exists()


def test_wordpress_with_a_sum_that_is_late(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A translation was packed again and its checksum is still the old one. The English files come then, never a wrong one."""
    from xkpal.core.websites import wordpress

    lstAsked: list[str] = []

    def download(strUrl: str, pthTarget: Path, *_tupMore: object, **_dicMore: object) -> Path:
        """Gives a file that says where it is from."""
        lstAsked.append(strUrl)
        pthTarget.write_text(strUrl)
        return pthTarget

    dicSums = {"en": hashlib.sha1(b"https://en", usedforsecurity=False).hexdigest(), "de": "0" * 40}
    monkeypatch.setattr(wordpress, "_newest", lambda strLanguage: f"https://{strLanguage}")
    monkeypatch.setattr(wordpress, "fetch_bytes", lambda strUrl, **_dicMore: dicSums[strUrl[8:10]].encode())
    monkeypatch.setattr(wordpress, "download", download)
    monkeypatch.setattr(Task, "sleep", lambda _objTask, _dblSeconds: None)
    pthFile = wordpress._fetch("de", tmp_path / "wordpress.zip", Task("Downloading"))
    assert pthFile.read_text() == "https://en" and lstAsked == ["https://de", "https://de", "https://en"]
    dicSums["en"] = "1" * 40
    with pytest.raises(DownloadError, match="checksum"):
        wordpress._fetch("de", tmp_path / "wordpress.zip", Task("Downloading"))
    assert not (tmp_path / "wordpress.zip").exists()
