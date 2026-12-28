"""Noticing a business, and above all leaving everybody else alone."""

from __future__ import annotations

import pytest

from conftest import Bench
from site_standin import KEY, Site
from xkpal.core import account, usage


@pytest.mark.parametrize(
    "strText",
    [
        "Maverick's Pals, 32 slots, 5000 members on Discord",
        "Friends of friends welcome! 3x EXP, no wipes, PvE, 24/7",
        "Help pay for the server: https://ko-fi.com/maverick",
        "Donate $5 a month and get the VIP rank, thank you!",
        "Donations keep us alive: maverick.tebex.io",
        "Support us at patreon.com/maverick from $3",
        "We rent a server together, chip in if you like",
        "Visit the shop at spawn, prices in gold",
        "VIP lounge at the volcano. Ask an admin for access",
        "Buy a kit at the merchant for 500 gold",
        "Hosted by Nitrado. Rank up every 5 hours",
        "Watch us live at twitch.tv/maverick",
        "Sell your Pals for 200 gold at the market",
        "Server from 2024, slots for 32 players",
        "Default Palworld Server",
        "",
    ],
)
def test_playing_for_fun_is_never_a_sign(strText: str) -> None:
    assert usage.sign_in_text(strText) is None


@pytest.mark.parametrize(
    ("strText", "objSign"),
    [
        ("Get your perks at https://bigpals.tebex.io", usage.SHOP),
        ("Buy VIP access now at https://bigpals.example/store", usage.SHOP),
        ("Premium for only $9.99", usage.SHOP),
        ("VIP from 5 euros", usage.SHOP),
        ("Rent your own Palworld server today", usage.RENT),
        ("Servers for rent, message us", usage.RENT),
        ("Palworld servers from $4.99", usage.RENT),
    ],
)
def test_selling_is_a_sign(strText: str, objSign: usage.Sign) -> None:
    assert usage.sign_in_text(strText) is objSign


@pytest.fixture
def private(monkeypatch: pytest.MonkeyPatch) -> None:
    """A computer at home, whatever the one is that runs the tests."""
    monkeypatch.setattr(usage, "managed", lambda: False)
    monkeypatch.setattr(usage, "renting_panel", lambda: False)


def test_the_app_asks_once_and_believes_the_answer(bench: Bench, private: None) -> None:
    objUsage = bench.objEngine.objUsage
    objUsage.look()
    assert not objUsage.question
    bench.objEngine.settings.objMessages.lstLines.append("Perks at bigpals.tebex.io")
    objUsage.look()
    assert "earn more than the server costs" in objUsage.question
    objUsage.answer(blnBusiness=False)
    objUsage.look()
    assert not objUsage.question and not objUsage.notice
    # Another kind of sign is another question.
    bench.objEngine.settings.objMessages.lstLines.append("Servers for rent")
    objUsage.look()
    assert "rent servers" in objUsage.question


def test_a_business_is_reminded_and_keeps_everything(bench: Bench, site: Site, private: None) -> None:
    objEngine = bench.objEngine
    objEngine.objUsage.choose(usage.BUSINESS)
    assert objEngine.objUsage.notice == usage.NOTICE
    assert all(account.works(objEngine, strName) for strName in account.FREE)
    # A product key only activates the app. It is no permission for a business, so it changes nothing here.
    account.use_key(objEngine, KEY)
    assert objEngine.objUsage.notice == usage.NOTICE
    objEngine.objUsage.read()
    assert not objEngine.objUsage.notice
    # Nothing about it is told to the website.
    assert "business" not in str(site.named("activate")) + str(site.named("activate/look"))


def test_the_computer_is_a_sign_only_when_the_server_runs_on_it(
    bench: Bench, private: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    objUsage = bench.objEngine.objUsage
    monkeypatch.setattr(usage, "managed", lambda: True)
    objUsage.look()
    assert "managed by an organization" in objUsage.question
    monkeypatch.setattr(type(bench.objEngine), "distant", property(lambda self: True))
    objUsage.look()
    assert not objUsage.question


def test_looking_at_this_computer_never_fails() -> None:
    assert usage.managed() in (True, False)
    assert usage.renting_panel() is False
