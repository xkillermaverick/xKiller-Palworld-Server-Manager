"""Who somebody is on the website: the rank, the picture and the badges, also those this app never heard of."""

from __future__ import annotations

from typing import Any

from conftest import Bench, spin, words
from site_standin import Site
from test_logo import picture
from test_remote import sign_in
from xkpal.core import account, remote
from xkpal.core.settings import StandingSettings
from xkpal.ui.accountcard import AccountCard

CARD: dict[str, Any] = {
    "rank": "Apex",
    "level": 4,
    "since": "2025-11-27T12:00:00Z",
    "face": 7,
    "badges": [
        {
            "id": "one-year",
            "sign": "star",
            "name": ["One year", "Un año", "1周年"],
            "how": ["Be here", "Estar aquí", "いる"],
        },
        {"id": "brand-new", "sign": "rocket", "name": ["Lift-off", "Despegue", "発射"], "how": ["Fly", "Volar", "飛ぶ"]},
        {"id": "broken", "sign": "x", "name": ["Only one"]},
        "nonsense",
    ],
}


def test_rank_picture_and_badges_arrive(bench: Bench, site: Site, tmp_path: Any) -> None:
    """They are kept for the time without a website, and go when somebody signs out."""
    picture(tmp_path / "me.png", 176)
    site.bytFace = (tmp_path / "me.png").read_bytes()
    site.dicMe["card"] = CARD
    sign_in(bench, site)
    objSaid = bench.objEngine.settings.objRemote.objAccount
    assert (objSaid.strRank, objSaid.intLevel, objSaid.intFace) == ("Apex", 4, 7)
    assert [objBadge.strId for objBadge in objSaid.lstBadges] == ["one-year", "brand-new"]
    pthFace = account.face(bench.objEngine)
    assert pthFace is not None
    # The same picture is not asked for again, another one takes its place.
    assert account.look(bench.objEngine, blnAll=True) and len(site.named("face")) == 1
    site.dicMe["card"] = CARD | {"face": 8}
    assert account.look(bench.objEngine, blnAll=True) and len(site.named("face")) == 2
    assert not pthFace.exists() and account.face(bench.objEngine) is not None
    # What is in the settings file does not count, only what the website signed.
    objSaid.strRank = "Emperor"
    account.prove(bench.objEngine)
    assert objSaid.strRank == "Apex"
    assert "one-year" in bench.objEngine.objPaths.settings.read_text(encoding="utf-8")
    account.leave(bench.objEngine, account.SIGN_IN)
    assert account.face(bench.objEngine) is None and not list(bench.objEngine.objPaths.pthRoot.glob("face-*.png"))


def test_something_else_than_a_picture_is_left_out(bench: Bench, site: Site) -> None:
    """Signing in goes on without it."""
    site.bytFace, site.dicMe["card"] = b"MZ no picture", CARD
    sign_in(bench, site)
    assert account.signed_in(bench.objEngine) and account.face(bench.objEngine) is None


def test_an_older_website_says_nothing_about_it(bench: Bench, site: Site) -> None:
    """And one that talks nonsense is not believed."""
    sign_in(bench, site)
    assert bench.objEngine.settings.objRemote.objAccount.strRank == ""
    for varCard in ("x", {"rank": 5, "level": "a", "since": "soon", "face": -3, "badges": {}}):
        site.dicMe["card"] = varCard
        objStanding = remote.look_account("t" * 40)
        assert (objStanding.strRank, objStanding.dblSince, objStanding.intFace, objStanding.tupBadges) == ("", 0, 0, ())


def test_the_page_shows_it(window: Any, site: Site, bench: Bench) -> None:
    """The name, the rank and every badge, in the language of the window."""
    site.dicMe["card"] = CARD | {"face": 0}
    sign_in(bench, site)
    window.open("remote:xkillerclan.com")
    spin(lambda: "Apex" in words(window.page.pnlAccount))
    for strWords in ("xKiller", "Apex", "Member since", "One year", "Lift-off"):
        assert strWords in words(window.page.pnlAccount)


def test_nobody_is_shown_without_an_account(window: Any) -> None:
    """The card hides itself."""
    pnlCard = AccountCard()
    pnlCard.show_account(StandingSettings(), None)
    assert pnlCard.isHidden()
