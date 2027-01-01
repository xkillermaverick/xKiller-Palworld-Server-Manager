"""What the tests share: an engine with a stand-in server, a stand-in website and a store for passwords."""

from __future__ import annotations

import json
import socket
import sys
import time
import traceback
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from xkpal import services
from xkpal.core import download as fetching
from xkpal.core import greetings, outside, remote, vault, website
from xkpal.core.engine import Engine
from xkpal.core.events import Event
from xkpal.core.linked import neighbours
from xkpal.core.linked.code import LinkCode
from xkpal.core.linked.line import Reach
from xkpal.core.paths import AppPaths

MAVERICK = {"name": "Maverick", "userId": "steam_1", "level": 22, "ping": 31.0, "ip": "203.0.113.9"} | {
    "location_x": -300000.0,
    "location_y": 200000.0,
}


def pytest_addoption(parser: pytest.Parser) -> None:
    """Several computers can share the work: "--part 2/3" does every third test, starting with the second."""
    parser.addoption("--part", default="1/1", help="which share of the tests to run, for example 2/3")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Leaves the tests of the other computers out."""
    intPart, intAll = (int(strNumber) for strNumber in config.getoption("--part").split("/"))
    lstOthers = [objTest for intAt, objTest in enumerate(items) if intAt % intAll != intPart - 1]
    items[:] = items[intPart - 1 :: intAll]
    config.hook.pytest_deselected(items=lstOthers)


def until(fncCheck: Callable[[], object], dblSeconds: float = 25) -> None:
    """Waits until something is true, and fails when that takes too long."""
    dblEnd = time.monotonic() + dblSeconds
    while not fncCheck():
        assert time.monotonic() < dblEnd, "This took too long"
        time.sleep(0.05)


def spin(fncReady: Callable[[], object], dblSeconds: float = 25) -> None:
    """Waits while the window goes on working."""
    from PySide6.QtWidgets import QApplication

    def look() -> bool:
        """Lets the window work, then looks."""
        QApplication.processEvents()
        return bool(fncReady())

    until(look, dblSeconds)


def words(wgtInside: Any) -> str:
    """Every text that can be read in a part of the page."""
    from PySide6.QtWidgets import QAbstractButton, QLabel

    lstAll = [*wgtInside.findChildren(QLabel), *wgtInside.findChildren(QAbstractButton)]
    return "\n".join(wgtOne.text() for wgtOne in lstAll if wgtOne.isVisibleTo(wgtInside))


def free_port() -> int:
    """A port that nothing uses now."""
    with socket.socket() as sckOpened:
        sckOpened.bind(("127.0.0.1", 0))
        return sckOpened.getsockname()[1]


class MemoryStore:
    """Stands in for the system's password store."""

    def __init__(self) -> None:
        """Starts empty."""
        self.dicValues: dict[tuple[str, str], str] = {}

    def get_password(self, strService: str, strName: str) -> str | None:
        """Reads a password."""
        return self.dicValues.get((strService, strName))

    def set_password(self, strService: str, strName: str, strValue: str) -> None:
        """Keeps a password."""
        self.dicValues[strService, strName] = strValue

    def delete_password(self, strService: str, strName: str) -> None:
        """Forgets a password."""
        del self.dicValues[strService, strName]


class Bench:
    """An engine with the stand-in server and helpers for tests."""

    def __init__(self, pthFolder: Path) -> None:
        """Lays out a server, starts the engine with every feature off, and turns on the connection."""
        import standin

        self.pthRoot = standin.build(pthFolder / "server")
        (self.pthRoot / "players.json").write_text(json.dumps([MAVERICK]))
        self.objEngine = Engine(AppPaths(pthFolder / "data"), dblPoll=0.2)
        self.objEngine.settings.dicFeatures = dict.fromkeys(self.objEngine.settings.dicFeatures, False)
        self.lstEvents: list[Event] = []
        self.objEngine.objBus.subscribe(
            lambda varMessage: self.lstEvents.append(varMessage) if isinstance(varMessage, Event) else None
        )
        self.objEngine.start()
        self.objEngine.use_server(self.pthRoot)
        assert self.objEngine.objWorld
        dicChanges = self.objEngine.objWorld.connection_changes() | {"RESTAPIPort": str(free_port())}
        assert self.objEngine.change_world_settings(dicChanges)

    def enable(self, *strNames: str) -> None:
        """Turns features on."""
        self.objEngine.settings.dicFeatures.update(dict.fromkeys(strNames, True))
        self.objEngine.save_settings()

    def up(self) -> None:
        """Starts the server and waits until it answers."""
        self.objEngine.start_server()
        self.ready()

    def ready(self) -> None:
        """Waits until the server answers and nothing is being done."""
        until(
            lambda: (
                self.objEngine.objSnapshot.enmLink == "ready"
                and self.objEngine.objSnapshot.enmState == "running"
                and not self.objEngine.busy
            )
        )

    def titles(self) -> list[str]:
        """The titles of everything that happened."""
        return [objEvent.strTitle for objEvent in self.lstEvents]

    def close(self) -> None:
        """Ends the server and the engine."""
        if self.objEngine.objProcess and (prcFound := self.objEngine.objProcess.find()):
            prcFound.kill()
        self.objEngine.close()


class Pair:
    """Two managers as if they were on two computers: the first one looks after both servers."""

    def __init__(self, objNear: Bench, objFar: Bench, pthFar: Path, pthNear: Path) -> None:
        """Opens an encrypted site on the far one, and the page for several servers on the near one."""
        self.objNear, self.objFar = objNear, objFar
        objOptions = objFar.objEngine.settings.objSite
        objOptions.intPort, objOptions.strReach, objOptions.blnManagers = free_port(), "here", True
        objOptions.strTwoStep = "needed"  # Only counts for people.
        self.pthFar, self.pthNear = pthFar, pthNear
        objFar.enable("site")
        until(lambda: self.host and self.site.objServer and self.site.objServer.open and self.site.objServer.intPort)
        objNear.enable("servers")
        until(lambda: objNear.objEngine.objFeatures.get("servers"))

    @property
    def site(self) -> Any:
        """The control panel of the far one."""
        return self.objFar.objEngine.objFeatures.get("site")

    @property
    def host(self) -> Any:
        """Its accounts and links."""
        return self.site and self.site.objHost

    @property
    def part(self) -> Any:
        """The feature of the near one."""
        return self.objNear.objEngine.objFeatures.get("servers")

    def code(self, strRole: str = "admin", *strMore: str) -> str:
        """A link code of the far one. Addresses that lead nowhere may come first."""
        strId, strSecret = self.host.objManagers.make_offer(strRole)
        return str(LinkCode(strId, strSecret, (*strMore, f"https://127.0.0.1:{self.site.objServer.intPort}")))

    def link(self, strRole: str = "admin") -> Any:
        """Links them, and waits until the far server is seen."""
        self.part.link(self.code(strRole, f"https://127.0.0.1:{free_port()}"))
        until(lambda: self.far.enmReach is Reach.HERE and self.far.dicState)
        return self.far

    @property
    def far(self) -> Any:
        """The far server in the list."""
        return next(objOne for objOne in self.part.everyone() if not objOne.blnHere)

    @property
    def near(self) -> Any:
        """The near server in the list."""
        return next(objOne for objOne in self.part.everyone() if objOne.blnThis)


_fncCheckUse = remote.check_use


@pytest.fixture(autouse=True)
def _alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks the real website, neither for its switches nor if this install may go on."""

    def away(*_varAsked: Any) -> None:
        """Nobody is there."""
        raise remote.RemoteError("The website is not answering.")

    def silent(*_varAsked: Any, **_dicMore: Any) -> None:
        """Nobody is there either."""
        raise fetching.DownloadError("The website is not answering.")

    monkeypatch.setattr(remote, "check_use", away)
    monkeypatch.setattr(website, "fetch_changed", silent)
    # On a holiday there would be one event more than on other days.
    monkeypatch.setattr(greetings, "HOLIDAYS", ())


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    """An engine with the stand-in server. Skipped on other systems, because the stand-in needs Linux."""
    if not sys.platform.startswith("linux"):
        pytest.skip("The stand-in server needs Linux")
    objMade = Bench(tmp_path)
    yield objMade
    objMade.close()


@pytest.fixture
def pair(bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Pair]:
    """Two managers."""
    pthFar = tmp_path / "far"
    pthFar.mkdir()

    def paths(strProfile: str = "") -> AppPaths:
        """The folders of the tests instead of the user's."""
        return (
            AppPaths(tmp_path / "data" / "servers" / strProfile, strProfile) if strProfile else AppPaths(tmp_path / "data")
        )

    monkeypatch.setattr(AppPaths, "default", staticmethod(paths))
    monkeypatch.setattr(neighbours, "profiles", list)
    (tmp_path / "data" / "app.lock").touch()
    objFar = Bench(pthFar)
    yield Pair(bench, objFar, pthFar, tmp_path)
    objFar.close()


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator:
    """A stand-in for the website, used instead of the real one."""
    from site_standin import Site

    objMade = Site(tmp_path)
    for strName in (
        "settings",
        "logo",
        "pair",
        "pair/look",
        "me",
        "face",
        "activate",
        "activate/look",
        "report",
        "use",
        "leave",
    ):
        monkeypatch.setattr(services, strName.upper().replace("/", "_"), f"{objMade.strBase}/{strName}")
    monkeypatch.setattr(services, "WEBSITE", objMade.strBase)
    monkeypatch.setattr(services, "WEBSITE_KEYS", (objMade.strPublic,))
    monkeypatch.setattr(remote, "check_use", _fncCheckUse)
    monkeypatch.setattr(website, "fetch_changed", fetching.fetch_changed)
    monkeypatch.setattr(services, "PICTURES", f"{objMade.strBase}/picture")
    monkeypatch.setattr(outside, "PLACE", f"{objMade.strBase}/outside")
    monkeypatch.setattr(remote, "_objOpener", urllib.request.build_opener(remote._NoRedirects, objMade.objTrust))
    monkeypatch.setattr(fetching, "_objOpener", urllib.request.build_opener(objMade.objTrust))
    monkeypatch.setattr(fetching, "dicClosed", {})
    monkeypatch.setattr(vault, "_varStore", MemoryStore())
    yield objMade
    objMade.close()


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> Iterator:
    """A web server on this computer, reached without a certificate."""
    from shop_standin import Shop

    fncOpen = fetching._objOpener.open

    def plain(objRequest, timeout: float):
        """Asks the same thing without encryption."""
        objRequest.full_url = objRequest.full_url.replace("https://", "http://")
        return fncOpen(objRequest, timeout=timeout)

    monkeypatch.setattr(fetching._objOpener, "open", plain)
    monkeypatch.setattr(fetching, "PAUSE", 0.01)
    objMade = Shop()
    yield objMade
    objMade.objServer.shutdown()
    objMade.objServer.server_close()


@pytest.fixture(autouse=True)
def no_hidden_errors(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """An error while the window paints or answers a click goes to a hook and not to the test. Here it fails the test."""
    lstCaught: list[str] = []
    monkeypatch.setattr(
        sys, "excepthook", lambda *varError: lstCaught.append("".join(traceback.format_exception(*varError)))
    )
    yield
    assert not lstCaught, "\n".join(lstCaught[:3])


@pytest.fixture
def window(bench: Bench):
    """The app's window over the stand-in server."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    from xkpal.core import agreement
    from xkpal.ui import theme
    from xkpal.ui.window import Window

    agreement.accept(bench.objEngine.objPaths)
    objApp = QApplication.instance() or QApplication([])
    theme.apply(objApp, "dark", "blue")
    frmWindow = Window(bench.objEngine)
    frmWindow.resize(1240, 860)
    frmWindow.show()
    yield frmWindow
    frmWindow.finish()
    objApp.processEvents()
    # Old windows would be painted along with every new color, which makes each test slower than the one before.
    frmWindow.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[Callable[[Any], bool]]:
    """Answers questions the way a person would: each entry deals with one of them."""
    from xkpal.ui.widgets import Ask

    lstAnswers: list[Callable[[Any], bool]] = []
    monkeypatch.setattr(Ask, "exec", lambda objDialog: int(lstAnswers.pop(0)(objDialog)))
    return lstAnswers
