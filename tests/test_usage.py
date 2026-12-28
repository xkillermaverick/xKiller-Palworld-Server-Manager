"""Noticing a business, and above all leaving everybody else alone."""

from __future__ import annotations

import pytest

from conftest import Bench
from xkpal.core import usage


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


def test_a_false_alarm_is_never_brought_up_again(bench: Bench, private: None) -> None:
    objUsage = bench.objEngine.objUsage
    objUsage.look()
    assert not objUsage.signs
    bench.objEngine.settings.objMessages.lstLines.append("Perks at bigpals.tebex.io")
    objUsage.look()
    assert [objSign.strId for objSign in objUsage.signs] == ["shop"]
    objUsage.report()
    objUsage.look()
    assert not objUsage.signs and not bench.objEngine.objReminder.needed
    # Another kind of sign is another matter.
    bench.objEngine.settings.objMessages.lstLines.append("Servers for rent")
    objUsage.look()
    assert [objSign.strId for objSign in objUsage.signs] == ["rent"]


def test_the_computer_is_a_sign_only_when_the_server_runs_on_it(
    bench: Bench, private: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    objUsage = bench.objEngine.objUsage
    monkeypatch.setattr(usage, "managed", lambda: True)
    objUsage.look()
    assert objUsage.signs == [usage.WORK]
    monkeypatch.setattr(type(bench.objEngine), "distant", property(lambda self: True))
    objUsage.look()
    assert not objUsage.signs


def test_looking_at_this_computer_never_fails() -> None:
    assert usage.managed() in (True, False)
    assert usage.renting_panel() is False
