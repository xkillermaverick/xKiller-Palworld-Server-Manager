"""The user's own websites as a part of the app: choices, names, passwords, and that they really open."""

from __future__ import annotations

import os
import socket
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import free_port, until
from xkpal.core import settingnames
from xkpal.core.hosting.door import DIRECT, TUNNEL
from xkpal.core.hosting.kit import KitError
from xkpal.core.hosting.makers import CADDY
from xkpal.core.settings import WebsiteSettings
from xkpal.core.tasks import Task
from xkpal.core.websites import ports


class PlayedDoor:
    """A way in that only remembers what it was told."""

    def __init__(self, strWay: str = "", strName: str = "") -> None:
        """Starts closed, or as the control panel's."""
        self.strWay, self.strName, self.strProblem, self.objProgram = strWay, strName, "", CADDY
        self.dicMore: dict[str, int] = {}
        self.setOpen: set[str] = set()
        self.intPort = 0

    @property
    def dicNames(self) -> dict[str, int]:
        """All names."""
        return {self.strName: self.intPort, **self.dicMore}

    def lead(self, dicMore: dict[str, int]) -> None:
        """More names."""
        self.dicMore = dict(dicMore)

    def start(self, strWay: str, strName: str, intPort: int, strServer: str = "") -> None:
        """Opens."""
        self.strWay, self.strName, self.intPort = strWay, strName, intPort

    def stop(self) -> None:
        """Closes."""
        self.strWay, self.strName = "", ""

    def tick(self) -> None:
        """Nothing to look after."""


def _website(pthFolder: Path, strId: str = "one", **dicMore: object) -> WebsiteSettings:
    """A website with a start page."""
    pthFolder.mkdir(parents=True, exist_ok=True)
    (pthFolder / "index.html").write_text(f"hello from {strId}", "utf-8")
    return WebsiteSettings(strId, f"Site {strId}", str(pthFolder), intPort=free_port(), **dicMore)


@pytest.fixture
def websites(bench):
    """The feature, running without any website."""
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    return bench.objEngine.objFeatures.get("websites")


def test_wrong_choices_are_told_before_anything_happens(bench, websites, tmp_path: Path) -> None:
    """Each one says what is wrong, and nothing is saved."""
    objFirst = _website(tmp_path / "first", strAddress="www.example.com")
    websites.options.lstSites.append(objFirst)
    objPanel = bench.objEngine.settings.objSite
    objPanel.strDoorName = "play.example.com"
    for dicWrong, strPart in (
        ({"strName": " "}, "Type in a name"),
        ({"strName": "SITE ONE"}, "has this name"),
        ({"strFolder": str(tmp_path / "nowhere")}, "Choose its folder"),
        ({"strFolder": str(bench.objEngine.objPaths.pthRoot)}, "keeps its own files"),
        ({"strFolder": str(bench.objEngine.objPaths.pthRoot.parent)}, "keeps its own files"),
        ({"intPort": objFirst.intPort}, "already used"),
        ({"intPort": objPanel.intPort}, "already used"),
        ({"strAddress": "not a name"}, "not a name"),
        ({"strAddress": "WWW.example.com"}, "already leads"),
        ({"strAddress": "play.example.com"}, "already leads"),
    ):
        objOther = _website(tmp_path / "second", "two")
        for strField, varValue in dicWrong.items():
            setattr(objOther, strField, varValue)
        assert strPart in websites.why_not(objOther), dicWrong
        with pytest.raises(KitError):
            websites.save(objOther, Task("Saving"))
    assert websites.options.lstSites == [objFirst]
    assert websites.why_not(objFirst) == "", "a website is not in its own way"
    assert websites.next_port() not in (objFirst.intPort, objPanel.intPort)


def test_the_password_stays_the_same(bench, websites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The files of the website have it too, so a new one would lock it out. One that cannot be read is no reason."""
    objSite = _website(tmp_path / "first")
    strFirst = websites.password(objSite)
    assert len(strFirst) >= 24
    assert websites.password(objSite) == strFirst
    # What the store gives when another account saved it.
    monkeypatch.setattr(bench.objEngine.objSecrets, "get", lambda _strName: "")
    with pytest.raises(KitError, match="cannot read"):
        websites.password(objSite)


def test_names_use_the_way_of_the_control_panel(websites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two programs cannot both have the ports 80 and 443, so there is one way of each kind."""
    objOne = _website(tmp_path / "a", "one", strAddress="www.example.com")
    objTwo = _website(tmp_path / "b", "two", strAddress="shop.example.com")
    websites.options.lstSites += [objOne, objTwo, _website(tmp_path / "c", "off", strAddress="x.example.com", blnOn=False)]
    objOwn, objPanel = PlayedDoor(), PlayedDoor(DIRECT, "play.example.com")
    websites.objDoor = objOwn
    monkeypatch.setattr(websites, "_panel", lambda: SimpleNamespace(objDoor=objPanel))
    dicBoth = {"www.example.com": objOne.intPort, "shop.example.com": objTwo.intPort}

    websites._lead()
    assert (objPanel.dicMore, objOwn.strWay) == ({}, ""), "no way was chosen"
    websites.options.strWay = DIRECT
    websites._lead()
    assert (objPanel.dicMore, objOwn.strWay) == (dicBoth, "")
    assert websites.door() is objPanel

    websites.options.strWay = TUNNEL
    websites._lead()
    assert objPanel.dicMore == {}
    assert (objOwn.strWay, objOwn.strName, objOwn.intPort) == (TUNNEL, "www.example.com", objOne.intPort)

    # The control panel changes to the same way, so the own one is not needed any more.
    objPanel.strWay = TUNNEL
    websites._lead()
    assert (objPanel.dicMore, objOwn.strWay) == (dicBoth, "")
    objPanel.setOpen = {"www.example.com"}
    assert websites.address(objOne) == "https://www.example.com"
    assert websites.address(objTwo) == f"http://localhost:{objTwo.intPort}"
    websites.stop()
    assert objPanel.dicMore == {}


def test_what_the_history_says(tmp_path: Path) -> None:
    """Only the names, because the rest is on the page."""
    lstSites = [_website(tmp_path / "a"), {"name": "Shop", "folder": "x"}]
    assert settingnames.value_of("websites.sites", lstSites) == "Site one, Shop"
    assert settingnames.value_of("websites.sites", []) == "Nothing"
    assert settingnames.name_of("websites.sites") == "Remote control: Websites"


@pytest.mark.skipif(
    not os.environ.get("GITHUB_ACTIONS") and not os.environ.get("WEB_PROGRAMS"), reason="needs the real programs"
)
def test_it_opens_and_closes(bench, tmp_path: Path) -> None:
    """Adding, turning off and taking away, with the real web server. The folder always stays."""
    pthPrograms = bench.objEngine.objPaths.programs
    if os.environ.get("WEB_PROGRAMS"):
        pthPrograms.symlink_to(os.environ["WEB_PROGRAMS"])
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    objWork = bench.objEngine.objFeatures.get("websites")
    objSite = _website(tmp_path / "first")
    assert (not objWork.needed(objSite)) == bool(objWork.objKit.version(CADDY))
    objWork.save(objSite, Task("Saving"))
    until(lambda: objWork.state(objSite) == ("Running", ""), 60)
    with urllib.request.urlopen(objWork.address(objSite), timeout=10) as objAnswer:
        assert objAnswer.read() == b"hello from one"
    assert objWork.in_use(CADDY)

    objSite.blnOn = False
    bench.objEngine.save_settings()
    until(lambda: not objWork.objHouse._objServer.running, 30)
    assert objWork.state(objSite) == ("Off", "")
    objSite.blnOn = True
    bench.objEngine.save_settings()
    until(lambda: objWork.state(objSite) == ("Running", ""), 60)

    objWork.remove(objSite, blnDatabase=True)
    until(lambda: not objWork.objHouse._objServer.running, 30)
    assert (tmp_path / "first" / "index.html").is_file()
    assert not objWork.in_use(CADDY)


def test_a_database_is_there_when_it_greets() -> None:
    """Its door is open before it has read its orders. Whoever took their file away then, ended it."""
    with socket.create_server(("127.0.0.1", 0)) as sckDoor:
        intPort = sckDoor.getsockname()[1]
        assert ports.answers(intPort)
        assert not ports.greets(intPort)
        for _intTry in range(2):  # The two that asked above.
            sckDoor.accept()[0].close()
        with socket.create_connection(("127.0.0.1", intPort)):
            sckDoor.accept()[0].close()
    assert not ports.greets(intPort)
