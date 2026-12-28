"""A website that does not answer: away for everybody, or kept away from this computer."""

from __future__ import annotations

import socket
import ssl
import time
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, free_port, spin, words
from site_standin import Site
from test_license import Maker, maker  # noqa: F401 - a fixture
from xkpal import services
from xkpal.core import account, outside, usage
from xkpal.core.download import DownloadError
from xkpal.core.engine.states import Busy
from xkpal.core.proof import NotOurs
from xkpal.core.settings import SettingsStore

DAY = 86400


@pytest.fixture(autouse=True)
def _private(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A computer at home with an ordinary hosts file."""
    monkeypatch.setattr(usage, "managed", lambda: False)
    monkeypatch.setattr(usage, "renting_panel", lambda: False)
    monkeypatch.setattr(outside, "_hosts_file", lambda: tmp_path / "hosts")


@pytest.fixture
def kept(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> Any:
    """An activated install whose computer now lets nobody through to the website, while it works for GitHub."""
    assert bench.objEngine.objWebsite.ask_now() and bench.objEngine.objUsage.activation
    strOpen = services.SETTINGS

    def turn(*, blnKept: bool = True) -> None:
        """Closes the way to the website, or opens it."""
        for strName in ("SETTINGS", "USE"):
            strWay = f"https://localhost:{free_port()}/api" if blnKept else site.strBase
            monkeypatch.setattr(services, strName, f"{strWay}/{strName.lower()}")

    assert strOpen.endswith("/settings")
    seen(site)
    turn()
    return turn


def seen(site: Site, *, blnUp: bool = True, dblAgo: float = 0) -> None:
    """GitHub looks at the website."""
    dicWhole = site.signed("settings", site.dicSettings)
    dicSigned = {"signed": dicWhole["signed"], "signature": dicWhole["signature"]}
    site.dicOutside = {"looked": int(time.time() - dblAgo), "up": blnUp, **({"settings": dicSigned} if blnUp else {})}


def days(bench: Bench, intDays: int) -> None:
    """The app asks once on each of these days, without an answer."""
    for _ in range(intDays):
        bench.objEngine.settings.objUse.dblKeptLast -= DAY
        assert not bench.objEngine.objWebsite.ask_now()


def warned(bench: Bench) -> list[str]:
    """What was said about it."""
    return [objEvent.strDetail for objEvent in bench.lstEvents if objEvent.strTitle == "xkillerclan.com is blocked"]


def test_after_thirty_days_the_app_locks_and_one_answer_opens_it(bench: Bench, kept: Any) -> None:
    objEngine, objUsage = bench.objEngine, bench.objEngine.objUsage
    bench.enable("backups")
    days(bench, 1)
    # One bad day can happen to anybody.
    assert objUsage.days_left == usage.KEPT_DAYS and not objUsage.away and not warned(bench)
    # Asking often does not count more often.
    for _ in range(3):
        objEngine.objWebsite.ask_now()
    assert objUsage.days_left == usage.KEPT_DAYS
    days(bench, 1)
    assert "Days until the app locks: 29." in objUsage.away and objUsage.standing == objUsage.away
    # Closing the app does not start the days again.
    objSaved = SettingsStore(objEngine.objPaths.settings).objValue.objUse
    assert (objSaved.strKeptAway, objSaved.intKeptDays) == (objEngine.settings.objUse.strKeptAway, 2)
    days(bench, 28)
    assert "Days until the app locks: 1." in objUsage.away and not objUsage.blocked and len(warned(bench)) == 7
    objEngine.start_server().objFinished.wait(20)
    days(bench, 1)
    assert objUsage.locked and objUsage.blocked and not objUsage.can_report and not objUsage.away
    with pytest.raises(Busy, match=r"blocks xkillerclan\.com"):
        objEngine.restart_server()
    # What runs goes on, and whoever wants to leave can take everything along.
    assert objEngine.objSnapshot.running and not objEngine.objFeatures.is_on("backups")
    objEngine.back_up().objFinished.wait(20)
    objEngine.stop_server().objFinished.wait(20)
    kept(blnKept=False)
    assert objEngine.objWebsite.ask_now() and not objUsage.blocked and objEngine.objFeatures.is_on("backups")
    assert not objEngine.settings.objUse.intKeptDays


def test_a_website_that_is_away_locks_nobody(bench: Bench, site: Site, kept: Any) -> None:
    objUsage = bench.objEngine.objUsage
    for dicSeen in ({"blnUp": False}, {"dblAgo": 2 * DAY}, {"dblAgo": -2 * DAY}):
        seen(site, **dicSeen)
        days(bench, usage.KEPT_DAYS + 2)
        assert objUsage.days_left == usage.KEPT_DAYS + 1 and not objUsage.blocked
    # Without the internet, GitHub does not answer either. And nobody can make up what it saw.
    for dicOutside in ({}, {"looked": int(time.time()), "up": True, "settings": {"signed": "{}", "signature": "AAAA"}}):
        site.dicOutside = dicOutside
        days(bench, usage.KEPT_DAYS + 2)
        assert objUsage.days_left == usage.KEPT_DAYS + 1 and not objUsage.blocked


def test_an_error_of_the_website_is_not_the_fault_of_this_computer(bench: Bench, site: Site, kept: Any) -> None:
    kept(blnKept=False)
    for intCode in (403, 429, 500, 503):
        site.dicStatus["settings"] = intCode
        days(bench, 2)
        assert bench.objEngine.objUsage.days_left == usage.KEPT_DAYS + 1


def test_offline_mode_or_a_license_ends_it(bench: Bench, kept: Any, maker: Maker) -> None:  # noqa: F811
    objEngine, objUsage = bench.objEngine, bench.objEngine.objUsage
    days(bench, usage.KEPT_DAYS + 1)
    assert objUsage.blocked
    objEngine.settings.objRemote.blnOffline = True
    assert not objUsage.blocked and not objUsage.away
    objEngine.settings.objRemote.blnOffline = False
    assert objUsage.blocked
    account.use_key(objEngine, maker.key())
    assert not objUsage.blocked


def test_the_switches_come_through_github(bench: Bench, site: Site, kept: Any) -> None:
    objEngine = bench.objEngine
    site.dicSettings["disabled"] = ["part.mods"]
    seen(site)
    # One second later, because the app never goes back to older words.
    days(bench, 1)
    assert objEngine.settings.objRemote.lstDisabled
    # When the owner turns activation off, nobody is locked for it.
    days(bench, usage.KEPT_DAYS)
    assert objEngine.objUsage.blocked
    site.dicSettings["activation"] = False
    seen(site)
    days(bench, 1)
    assert not objEngine.objUsage.blocked


def test_something_else_that_answers_does_not_look_like_a_hacked_website(bench: Bench, site: Site, kept: Any) -> None:
    kept(blnKept=False)
    site.fncTamper = lambda dicAnswer: {**dicAnswer, "signature": "AAAA"}
    days(bench, 3)
    assert not bench.objEngine.objWebsite.hacked
    assert bench.objEngine.objUsage.days_left == usage.KEPT_DAYS - 2
    assert bench.objEngine.settings.objUse.strKeptAway == outside.OTHER
    # When GitHub gets no signed answer either, it is the website itself.
    seen(site, blnUp=False)
    days(bench, 3)
    assert bench.objEngine.objWebsite.hacked


def failed(excCause: Exception | None) -> DownloadError:
    """A question that failed because of this."""
    excError = DownloadError("Could not reach it.")
    excError.__cause__ = excCause
    return excError


def test_it_says_what_is_in_the_way(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(outside, "_leads_nowhere", lambda: False)
    excName, excWall = urllib.error.URLError(socket.gaierror(11001, "x")), urllib.error.URLError(TimeoutError())
    assert outside.reason(failed(excName)) == outside.DNS
    assert outside.reason(failed(excWall)) == outside.reason(failed(TimeoutError())) == outside.WALL
    assert outside.reason(failed(urllib.error.URLError(ssl.SSLCertVerificationError("x")))) == outside.OTHER
    assert outside.reason(NotOurs()) == outside.OTHER
    assert outside.reason(failed(None)) == outside.reason(failed(ValueError("x"))) == ""
    monkeypatch.setattr(outside, "_leads_nowhere", lambda: True)
    assert outside.reason(failed(excWall)) == outside.DNS
    (tmp_path / "hosts").write_text("127.0.0.1 localhost\n# 0.0.0.0 xkillerclan.com\n", encoding="utf-8")
    assert not outside.in_hosts()
    (tmp_path / "hosts").write_text("127.0.0.1 localhost\n0.0.0.0 ads.example XKillerClan.com # no\n", encoding="utf-8")
    assert outside.in_hosts() and outside.reason(failed(excName)) == outside.HOSTS


@pytest.mark.parametrize("tupPlaces", [("0.0.0.0",), ("127.0.0.1", "::1"), ("::",)])
def test_a_name_that_leads_nowhere(tupPlaces: tuple[str, ...], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(0, 0, 0, "", (strOne, 443)) for strOne in tupPlaces])
    assert outside._leads_nowhere()
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(0, 0, 0, "", ("198.54.1.1", 443))])
    assert not outside._leads_nowhere()


def test_the_window_says_so_and_opens_again(window: Any, bench: Bench, kept: Any) -> None:
    objUsage = bench.objEngine.objUsage
    days(bench, 5)
    spin(lambda: "Days until the app locks: 26." in words(window.wgtStanding))
    days(bench, 26)
    spin(lambda: "Let the app reach it" in words(window.page))
    strShown = words(window.page)
    assert "Turn on offline mode" in strShown and "Ask to be unblocked" not in strShown
    window.page._offline()
    spin(lambda: window.strCurrent == "dashboard" and "Let the app reach it" not in words(window.page))
    assert not objUsage.blocked
    bench.objEngine.settings.objRemote.blnOffline = False
    bench.objEngine.objWebsite.apply()
    kept(blnKept=False)
    window._reach()
    spin(lambda: not bench.objEngine.settings.objUse.intKeptDays)
