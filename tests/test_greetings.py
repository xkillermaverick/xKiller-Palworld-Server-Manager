"""Wishes on holidays, and messages from the website's owner to everybody."""

from __future__ import annotations

import hashlib
import struct
import sys
import time
import zlib
from datetime import date, timedelta
from typing import Any

import pytest
from PySide6.QtGui import QImage

from conftest import Bench, spin, until, words
from site_standin import TOKEN, Site
from xkpal.core import greetings, language
from xkpal.core.events import Kind
from xkpal.core.parts import remote
from xkpal.ui.news import News

# Kept from before the tests empty it, so that a real holiday does not disturb them.
HOLIDAYS = greetings.HOLIDAYS


def drawing(intSide: int = 64) -> bytes:
    """A small green picture."""

    def part(bytName: bytes, bytData: bytes) -> bytes:
        """One part of a PNG file."""
        return struct.pack(">I", len(bytData)) + bytName + bytData + struct.pack(">I", zlib.crc32(bytName + bytData))

    bytRows = b"".join(b"\0" + b"\x20\x90\x40" * intSide for _ in range(intSide))
    return (
        b"\x89PNG\r\n\x1a\n"
        + part(b"IHDR", struct.pack(">IIBBBBB", intSide, intSide, 8, 2, 0, 0, 0))
        + part(b"IDAT", zlib.compress(bytRows))
        + part(b"IEND", b"")
    )


def offer(site: Site, bytPicture: bytes = b"") -> str:
    """Puts a picture on the website and gives its name."""
    strDigest = hashlib.sha256(bytPicture).hexdigest()
    site.dicPictures[strDigest] = bytPicture
    return strDigest


def told(bench: Bench) -> list[tuple[str, str, str]]:
    """The messages that arrived."""
    return [
        (objEvent.strTitle, objEvent.strDetail, objEvent.strPicture)
        for objEvent in bench.lstEvents
        if objEvent.strKind == Kind.GREETING
    ]


def ask(bench: Bench, site: Site, *tupMessages: dict[str, Any]) -> None:
    """The website has these messages, and the app looks."""
    site.dicSettings["messages"] = list(tupMessages)
    assert bench.objEngine.objWebsite.ask_now()


# Holidays


@pytest.mark.parametrize(
    ("strDay", "strCountry", "strWish"),
    [
        ("2026-12-25", "DE", "Merry Christmas"),
        ("2026-12-24", "", "Merry Christmas"),
        ("2027-01-01", "US", "Happy New Year"),
        ("2027-03-28", "FR", "Happy Easter"),
        ("2038-04-25", "FR", "Happy Easter"),
        ("2026-10-31", "US", "Happy Halloween"),
        ("2026-11-26", "US", "Happy Thanksgiving"),
        ("2026-10-12", "CA", "Happy Thanksgiving"),
        ("2026-11-26", "DE", ""),
        ("2026-07-15", "US", ""),
    ],
)
def test_the_right_wish_on_the_right_day(
    monkeypatch: pytest.MonkeyPatch, strDay: str, strCountry: str, strWish: str
) -> None:
    monkeypatch.setattr(greetings, "HOLIDAYS", HOLIDAYS)
    lstWishes = greetings.wishes(date.fromisoformat(strDay), strCountry)
    assert [objWish.strTitle for objWish in lstWishes] == ([strWish] if strWish else [])


@pytest.mark.skipif(sys.platform == "win32", reason="Windows says it another way")
def test_the_country_of_this_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_TIME", raising=False)
    for strSet, strCountry in (("en_US.UTF-8", "US"), ("sr_RS@latin", "RS"), ("C.UTF-8", ""), ("de", ""), ("", "")):
        monkeypatch.setenv("LANG", strSet)
        assert language.country() == strCountry


def test_a_wish_comes_once(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    objToday = greetings.Holiday("today", "Happy test day", "egg:yellow", lambda _intYear: date.today())
    monkeypatch.setattr(greetings, "HOLIDAYS", (objToday,))
    bench.objEngine.objGreetings._varSeen = None
    until(lambda: told(bench) == [("Happy test day", "From xKiller Clan.", "egg:yellow")])
    # Neither the next look nor the next start of the app says it again.
    objAgain = greetings.Greetings(bench.objEngine)
    objAgain.tick(time.time())
    spin(lambda: True)
    assert len(told(bench)) == 1


def test_no_wishes_when_they_are_off(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    bench.objEngine.settings.objInterface.blnGreetings = False
    monkeypatch.setattr(
        greetings, "HOLIDAYS", (greetings.Holiday("today", "Happy test day", "egg:yellow", lambda _: date.today()),)
    )
    objAgain = greetings.Greetings(bench.objEngine)
    objAgain.tick(time.time())
    assert not objAgain._dicTold and not told(bench)


# Messages


def test_a_message_with_a_picture(bench: Bench, site: Site, window: Any) -> None:
    strTree = offer(site, drawing())
    ask(
        bench, site, {"id": "tree", "title": "Merry  Christmas", "text": "Thank you all.\n<b>Really</b>", "picture": strTree}
    )
    until(lambda: told(bench) == [("Merry Christmas", "Thank you all. <b>Really</b>", strTree)])
    # It was painted again, so only what it shows is the same.
    objKept = QImage(str(greetings.picture(bench.objEngine.objPaths.pthRoot, strTree)))
    assert objKept.convertToFormat(QImage.Format.Format_RGB32) == QImage.fromData(drawing()).convertToFormat(
        QImage.Format.Format_RGB32
    )
    spin(lambda: "Merry Christmas" in words(window))
    pnlNews = News(window, window.wgtTop.btnBell)
    # What looks like code is only text.
    assert "Thank you all. <b>Really</b>" in words(pnlNews)
    pnlNews.close()
    ask(bench, site, {"id": "tree", "title": "Merry Christmas", "picture": strTree})
    ask(bench, site)
    assert len(told(bench)) == 1


def test_a_false_picture_is_not_kept(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(greetings, "_TRIES", 1)
    strTree = offer(site, drawing())
    site.dicPictures[strTree] = drawing(32)
    strHuge = offer(site, drawing(600))
    ask(bench, site, {"id": "a", "title": "One", "picture": strTree}, {"id": "b", "title": "Two", "picture": strHuge})
    # The words still arrive.
    until(lambda: told(bench) == [("One", "", ""), ("Two", "", "")])
    assert not list(bench.objEngine.objPaths.pthRoot.glob("message-pictures/*"))


def test_a_message_waits_for_its_day(bench: Bench, site: Site) -> None:
    dtmToday = date.today()
    dtmEarlier, dtmLater = (dtmToday + timedelta(intDays) for intDays in (-3, 3))
    ask(
        bench,
        site,
        {"id": "later", "title": "Later", "from": dtmLater.isoformat()},
        {"id": "over", "title": "Over", "until": dtmEarlier.isoformat()},
        {"id": "now", "title": "Now", "from": dtmEarlier.isoformat(), "until": dtmLater.isoformat()},
    )
    until(lambda: told(bench) == [("Now", "", "")])
    assert bench.objEngine.objGreetings._due(dtmLater, tuple(bench.objEngine.objWebsite.lstMessages))[0].strId == "later"


def test_a_message_takes_the_place_of_a_wish(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    ask(bench, site, {"id": "christmas-2026", "title": "Merry Christmas from all of us"})
    monkeypatch.setattr(greetings, "HOLIDAYS", HOLIDAYS)
    lstDue = bench.objEngine.objGreetings._due(date(2026, 12, 25), tuple(bench.objEngine.objWebsite.lstMessages))
    assert "Merry Christmas" not in [objMessage.strTitle for objMessage in lstDue]


def test_what_makes_no_sense_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    lstRead = greetings.read(
        [
            7,
            {"id": "no-title"},
            {"id": "../up", "title": "x"},
            {"id": "day", "title": "x", "from": "tomorrow"},
            {"id": "ok", "title": {"en": "Hello", "de": "Hallo"}, "text": ["x"], "picture": "https://example.com/a.png"},
        ]
    )
    assert lstRead == [greetings.Message("ok", "Hello")]
    assert greetings.read("nothing") == []
    monkeypatch.setattr(language, "current", lambda: "de")
    assert greetings.read([{"id": "ok", "title": {"en": "Hello", "de": "Hallo"}}])[0].strTitle == "Hallo"


# Getting there fast


def test_the_file_is_only_read_when_it_is_new(bench: Bench, site: Site) -> None:
    objWebsite = bench.objEngine.objWebsite
    site.blnMarks = True
    site.dicSettings["every"] = 1
    ask(bench, site)
    # Never more often than every five minutes, whatever the website says.
    assert 4.4 * 60 < objWebsite._dblNews - time.time() < 5.6 * 60
    intBefore = len(site.named("settings"))
    objWebsite._dblNews = 0.0
    until(lambda: len(site.named("settings")) == intBefore + 1 and objWebsite._dblNews > time.time())
    assert not objWebsite.strProblem and site.intEmpty == 1
    site.dicSettings["messages"] = [{"id": "new", "title": "News"}]
    objWebsite._dblNews = 0.0
    until(lambda: told(bench) == [("News", "", "")])
    # Nothing else was asked for that.
    assert len(site.named("settings")) == intBefore + 2 and site.intEmpty == 1


def test_remote_control_brings_it_at_once(bench: Bench, site: Site) -> None:
    objWebsite = bench.objEngine.objWebsite
    ask(bench, site)
    dblPlanned = objWebsite._dblNews
    objWebsite.hear(time.time() - 100)
    assert objWebsite._dblNews == dblPlanned
    site.dicSettings["messages"] = [{"id": "new", "title": "News"}]
    dblEvery, lstOrders, dblSettings, _dicRanks = remote.remote.report(TOKEN, [], [])
    assert not lstOrders and dblEvery and not dblSettings
    objWebsite.hear(time.time() + 1)
    until(lambda: told(bench) == [("News", "", "")])
