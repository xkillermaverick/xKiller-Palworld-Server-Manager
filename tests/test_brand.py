"""An own logo and name: free on the control panel, with a license in the app and on the loading screens."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QBuffer, QByteArray
from PySide6.QtGui import QColor, QImage

from conftest import Bench, free_port, spin, until
from test_license import DAY, Maker, maker
from test_site_server import PASSWORD, Browser
from xkpal.core import account, brand, commercial, preloader
from xkpal.core.logo import LogoChanged
from xkpal.core.settings import BrandSettings
from xkpal.core.site import home
from xkpal.ui import branding, logo, sidebar

__all__ = ["maker"]


def painted(strColor: str = "#00FF00", intSide: int = 64) -> bytes:
    """A logo with two colors."""
    imgLogo = QImage(intSide, intSide, QImage.Format.Format_ARGB32)
    imgLogo.fill(QColor("#112233"))
    for intLeft in range(intSide // 2):
        for intTop in range(intSide):
            imgLogo.setPixelColor(intLeft, intTop, QColor(strColor))
    bytAll = QByteArray()
    objBuffer = QBuffer(bytAll)
    objBuffer.open(QBuffer.OpenModeFlag.WriteOnly)
    imgLogo.save(objBuffer, "PNG")
    return bytes(bytAll)


@pytest.fixture
def boss(bench: Bench) -> Browser:
    """The owner, signed in on the control panel."""
    objOptions = bench.objEngine.settings.objSite
    objOptions.intPort, objOptions.strReach, objOptions.blnSecure = free_port(), "here", False
    bench.enable("site")
    until(lambda: (objSite := bench.objEngine.objFeatures.get("site")) and objSite.objServer and objSite.objServer.open)
    objSite = bench.objEngine.objFeatures.get("site")
    objSite.objHost.objPeople.add("Boss", "owner", PASSWORD)
    objSite.objHost.objPeople.add("Guest", "viewer", PASSWORD)
    objBrowser = Browser(objSite.objServer)
    assert objBrowser.sign_in("Boss")[0] == 200
    return objBrowser


@pytest.mark.parametrize(
    ("strTyped", "strLink"),
    [
        ("", ""),
        ("example.com/help", "https://example.com/help"),
        (" https://example.com ", "https://example.com"),
        ("help@example.com", "mailto:help@example.com"),
        ("mailto:help@example.com", "mailto:help@example.com"),
    ],
)
def test_links(strTyped: str, strLink: str) -> None:
    assert brand.address(strTyped) == strLink


@pytest.mark.parametrize("strTyped", ["javascript:alert(1)", "//example.com", "/control", "file:///etc/passwd", "no"])
def test_links_that_are_none(strTyped: str) -> None:
    with pytest.raises(brand.BrandError):
        brand.address(strTyped)


def test_only_a_license_brings_it(bench: Bench, maker: Maker) -> None:
    objEngine = bench.objEngine
    lstHeard: list[object] = []
    objEngine.objBus.subscribe(lambda varOne: lstHeard.append(varOne) if isinstance(varOne, LogoChanged) else None)
    assert not commercial.may_use(objEngine, brand.SWITCH) and brand.name(objEngine) == "" and brand.links(objEngine) == []
    account.use_key(objEngine, maker.key())
    brand.keep(objEngine, BrandSettings("  Wolf \n Hosting ", "wolf.example", "", "help@wolf.example"), painted())
    until(lambda: objEngine.objFeatures.get(brand.SWITCH))
    assert brand.name(objEngine) == "Wolf Hosting" and brand.logo(objEngine) is not None and lstHeard
    assert [(dicOne["name"], dicOne["link"]) for dicOne in brand.links(objEngine)] == [
        ("Website", "https://wolf.example"),
        ("Help", "mailto:help@wolf.example"),
    ]
    # Turned off, the app looks like itself, and nothing is lost.
    brand.turn_off(objEngine)
    assert brand.name(objEngine) == "" and brand.logo(objEngine) is None and brand.links(objEngine) == []
    assert objEngine.settings.objBrand.strName == "Wolf Hosting" and brand.saved_logo(objEngine) is not None


def test_the_control_panel_is_free_and_the_loading_screens_are_not(bench: Bench, maker: Maker) -> None:
    """Without a license everything that loads says xKiller Clan, whatever somebody typed."""
    objEngine = bench.objEngine
    brand.keep(objEngine, BrandSettings("Wolf Hosting", "wolf.example", strLoading="Howling"), painted())
    assert brand.panel_name(objEngine) == "Wolf Hosting" and brand.panel_logo(objEngine) and brand.links(objEngine)
    assert (brand.name(objEngine), brand.logo(objEngine), brand.loading(objEngine)) == ("", None, "xKiller Clan")
    account.use_key(objEngine, maker.key())
    brand.keep(objEngine, objEngine.settings.objBrand)
    until(lambda: objEngine.objFeatures.get(brand.SWITCH))
    assert brand.loading(objEngine) == "Howling" and brand.logo(objEngine) is not None
    objEngine.settings.objBrand.strLoading = ""
    assert brand.loading(objEngine) == "Wolf Hosting"


def test_the_next_start_shows_what_was_written_down(tmp_path: Path) -> None:
    """The settings are not there yet when the start screen is."""
    assert preloader.own(tmp_path) == ("", None)
    preloader.remember(tmp_path, True, "dark", "Howling", tmp_path / "brand.png")
    assert preloader.own(tmp_path) == ("Howling", tmp_path / "brand.png")
    preloader.remember(tmp_path, True, "dark")
    assert preloader.own(tmp_path) == ("", None)


def test_it_goes_on_for_a_month_without_a_license(bench: Bench) -> None:
    objEngine, objUse = bench.objEngine, bench.objEngine.settings.objUse
    objEngine.settings.objBrand = BrandSettings("Wolf Hosting")
    bench.enable(brand.SWITCH)
    until(lambda: objUse.dblUnlicensed)
    assert brand.name(objEngine) == "Wolf Hosting" and objEngine.objLicense.notice.startswith("Your brand needs")
    # An own name is no proof that somebody rents out servers.
    assert not objEngine.objUsage.signs
    objUse.dblUnlicensed -= 31 * DAY
    objEngine.objLicense.settle()
    until(lambda: objEngine.objFeatures.get(brand.SWITCH) is None)
    assert brand.name(objEngine) == "" and "hidden until" in objEngine.objLicense.notice


def test_what_is_free_for_everybody_needs_no_license(bench: Bench) -> None:
    bench.objEngine.settings.objRemote.dicFree = {"business.customers": True}
    bench.enable("customers")
    until(lambda: bench.objEngine.objFeatures.get("customers"))
    assert commercial.left(bench.objEngine) is None and not bench.objEngine.objUsage.signs


@pytest.mark.parametrize("bytBad", [b"no picture", painted(intSide=600), painted()[:-20]])
def test_a_bad_logo_changes_nothing(bench: Bench, maker: Maker, bytBad: bytes) -> None:
    account.use_key(bench.objEngine, maker.key())
    brand.keep(bench.objEngine, BrandSettings("Wolf"), painted())
    with pytest.raises(brand.BrandError):
        brand.keep(bench.objEngine, BrandSettings("Fox"), bytBad)
    assert bench.objEngine.settings.objBrand.strName == "Wolf" and brand.saved_logo(bench.objEngine) is not None


def test_the_control_panel_wears_it(bench: Bench, boss: Browser, maker: Maker) -> None:
    dicNew: dict[str, Any] = {
        "name": "Wolf Hosting",
        "discord": "discord.gg/wolf",
        "logo": base64.b64encode(painted()).decode(),
    }
    bytOwn = boss.ask("GET", "/images/mark.png")[1]
    assert boss.ask("GET", "/api/brand")[1]["may"] is False
    assert b'<p translate="no">xKiller Clan</p>' in boss.ask("GET", "/control")[1]
    assert boss.ask("POST", "/api/brand", dicNew | {"discord": "javascript:alert(1)"})[0] == 400
    assert boss.ask("POST", "/api/brand", dicNew | {"logo": "no base64"})[0] == 400
    assert boss.ask("POST", "/api/brand", dicNew | {"loading": "Howling"})[0] == 200
    dicMe = boss.ask("GET", "/api/me")[1]
    assert dicMe["links"] == [{"name": "Discord", "icon": "message-circle", "link": "https://discord.gg/wolf"}]
    assert dicMe["brand"] is True and boss.ask("GET", "/api/hello")[1]["title"] == "Wolf Hosting"
    bytNew = boss.ask("GET", "/images/mark.png")[1]
    assert bytNew != bytOwn
    # What loads stays as it is, until there is a license.
    assert boss.ask("GET", "/images/loading.png")[1] == bytOwn and b"Howling" not in boss.ask("GET", "/control")[1]
    account.use_key(bench.objEngine, maker.key())
    assert boss.ask("POST", "/api/brand", dicNew | {"loading": "<b>Howling"})[0] == 200
    until(lambda: bench.objEngine.objFeatures.get(brand.SWITCH))
    assert boss.ask("GET", "/images/loading.png")[1] == bytNew
    assert b"&lt;b&gt;Howling" in boss.ask("GET", "/control")[1]
    # Somebody who only looks can follow the links, and change nothing.
    objGuest = Browser(bench.objEngine.objFeatures.get("site").objServer)
    assert objGuest.sign_in("Guest")[0] == 200
    dicGuest = objGuest.ask("GET", "/api/me")[1]
    assert dicGuest["links"] == dicMe["links"] and dicGuest["brand"] is False
    assert objGuest.ask("GET", "/api/brand")[0] == 403 and objGuest.ask("POST", "/api/brand", dicNew)[0] == 403
    assert boss.ask("POST", "/api/brand/off", {})[0] == 200
    until(lambda: bench.objEngine.objFeatures.get(brand.SWITCH) is None)
    assert boss.ask("GET", "/images/mark.png")[1] == bytOwn and boss.ask("GET", "/api/brand")[1]["name"] == "Wolf Hosting"


# The window


def test_the_menu_behind_the_logo(window: Any, maker: Maker, monkeypatch: pytest.MonkeyPatch) -> None:
    lstOpened: list[str] = []
    monkeypatch.setattr(branding.neighbours, "here", lambda: ["", "Hard mode"])
    monkeypatch.setattr(branding.neighbours, "open_window", lstOpened.append)
    monkeypatch.setattr(branding, "go", lstOpened.append)
    account.use_key(window.objEngine, maker.key())
    brand.keep(window.objEngine, BrandSettings("Wolf Hosting", "wolf.example", "", "help@wolf.example"), painted())
    wgtLogo = window.wgtSide.findChild(sidebar.Logo)
    branding.fill(wgtLogo.mnuHome, window)
    dicLines = {actOne.text(): actOne for actOne in wgtLogo.mnuHome.actions() if actOne.text()}
    assert list(dicLines)[:2] == ["First server", "Hard mode"]
    assert "Website" in dicLines and "Help" not in dicLines and list(dicLines)[-2:] == ["Logo and name", "About"]
    dicLines["Website"].trigger()
    dicLines["First server"].trigger()
    dicLines["Hard mode"].trigger()
    until(lambda: len(lstOpened) == 2)
    assert lstOpened == ["https://wolf.example", "Hard mode"]


def test_the_window_wears_the_brand(window: Any, maker: Maker, tmp_path: Path) -> None:
    account.use_key(window.objEngine, maker.key())
    (tmp_path / "wide.png").write_bytes(painted())
    objAsk = branding.YourBrand(window)
    objAsk._show(branding.square(tmp_path / "wide.png", window.objEngine.objPaths.pthRoot))
    objAsk.dicFields["strName"].setText("Wolf Hosting")
    objAsk.dicFields["strDiscord"].setText("javascript:alert(1)")
    objAsk.accept()
    assert "is not a web address" in objAsk.lblProblem.text() and not brand.works(window.objEngine)
    objAsk.dicFields["strDiscord"].setText("discord.gg/wolf")
    objAsk.accept()
    assert objAsk.result() == objAsk.DialogCode.Accepted
    spin(lambda: logo._pthSaved is not None)
    assert logo.picture(64).toImage().pixelColor(4, 32).green() > 200
    brand.turn_off(window.objEngine)
    spin(lambda: logo._pthSaved is None)


def test_the_loading_screen_of_the_website_says_whose_it_is() -> None:
    """What the owner typed for it is kept, and shows with a license."""
    dicOwn = {"kind": "ring", "logo": False, "text": "Mine"}
    strFree = home.loader(dicOwn, "/media/a.png", brand.CLAN)
    assert "<p>xKiller Clan</p>" in strFree and "/images/loading.png" in strFree and "Mine" not in strFree
    assert "<p>Mine</p>" in home.loader(dicOwn, "/media/a.png") and "img" not in home.loader(dicOwn, "/media/a.png")
    assert home.loader(dicOwn | {"kind": "none"}, "", brand.CLAN) == ""
