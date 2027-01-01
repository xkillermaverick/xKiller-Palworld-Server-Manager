"""Emails to customers: when they are sent, in whose words, and what happens when the mail server refuses."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest

from conftest import Pair, until
from test_customers import OWN, Rented
from xkpal.core.business.customers import CustomerError, is_email
from xkpal.core.business.mail import LETTERS
from xkpal.core.parts import customers, notify

MAIL = "wolf@example.com"


class Post:
    """Takes the place of the mail server."""

    def __init__(self, objRented: Rented, monkeypatch: pytest.MonkeyPatch) -> None:
        """Nothing was sent yet."""
        self.objRented, self.lstSent, self.strRefusal = objRented, [], ""
        monkeypatch.setattr(notify, "post_mail", self._take)
        self.objBook = objRented.host.objDesk.book
        self.objBook.set_mail(blnOn=True)

    def _take(self, _objEngine: Any, lstTo: list[str], strSubject: str, strText: str, strFrom: str) -> None:
        """Keeps a letter, or refuses it."""
        if self.strRefusal:
            raise notify.AlertError(self.strRefusal)
        self.lstSent.append((lstTo, strSubject, strText, strFrom))

    def wait(self, intMany: int) -> tuple[Any, ...]:
        """Waits for so many letters, and gives the last one."""
        until(lambda: len(self.lstSent) >= intMany)
        assert len(self.lstSent) == intMany
        return self.lstSent[-1]


@pytest.fixture
def post(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> Iterator[Post]:
    """A website for customers with a mail server."""
    monkeypatch.setattr(customers, "_EVERY", 0.5)
    yield Post(Rented(pair), monkeypatch)


def test_a_customer_hears_of_each_change_once(post: Post) -> None:
    """Welcome, ends soon, paused and back again."""
    objDesk = post.objRented.host.objDesk
    objWolf, strInvite = objDesk.take_on("Clan Wolf", lstServers=[OWN], strEmail=MAIL)
    lstTo, strSubject, strText, strFrom = post.wait(1)
    assert (lstTo, strSubject, strFrom) == ([MAIL], "Your server is ready", "Palworld")
    assert "Hello Clan Wolf," in strText and f"/control#invite={strInvite}" in strText and "{" not in strText
    objDesk.change(objWolf.strId, dblUntil=time.time() + 30 * 86400)
    objDesk.change(objWolf.strId, dblUntil=time.time() + 86400)
    assert post.wait(2)[1] == "Your server ends soon"
    objDesk.pause(objWolf.strId, "Broken rules.")
    assert "Broken rules." in post.wait(3)[2]
    objDesk.pause(objWolf.strId, "Still broken rules.")
    objDesk.resume(objWolf.strId)
    assert post.wait(4)[1] == "Your server is back"
    time.sleep(1.5)
    post.wait(4)


def test_nobody_gets_one_who_should_not(post: Post) -> None:
    """Without an address, and while emails are off. What happened meanwhile is not sent later."""
    objDesk = post.objRented.host.objDesk
    objFox = objDesk.take_on("Fox")[0]
    objDesk.pause(objFox.strId)
    post.objBook.set_mail(blnOn=False)
    objWolf = objDesk.take_on("Wolf", strEmail=MAIL)[0]
    objDesk.pause(objWolf.strId)
    until(lambda: post.objBook.find(objWolf.strId).strPauseTold)
    post.objBook.set_mail(blnOn=True)
    time.sleep(1.5)
    assert not post.lstSent
    with pytest.raises(CustomerError, match="again"):
        objDesk.change(objWolf.strId, strEmail="nobody")


def test_the_owner_writes_the_words(post: Post) -> None:
    """From the page, with a check that the link stays in. Empty ones bring the usual words back."""
    objBoss = post.objRented.browser("Boss")

    def letter(strText: str, strSubject: str = "Welcome to {site}") -> int:
        """Changes the first email."""
        return objBoss.ask("POST", "/api/customers/letter", {"id": "welcome", "subject": strSubject, "text": strText})[0]

    assert letter("Come in!") == 409 and letter("{link}", "") == 409 and letter("Hi {name}: {link} {other}") == 200
    dicMail = objBoss.ask("GET", "/api/customers")[1]["mail"]
    assert dicMail["on"] and not dicMail["ready"] and [dicOne["id"] for dicOne in dicMail["letters"]] == [*LETTERS]
    assert dicMail["letters"][0]["own"] and dicMail["letters"][0]["gaps"] == ["{name}", "{link}", "{site}"]
    dicPlan = {"name": "Wolf", "servers": [], "email": MAIL}
    dicNew = objBoss.ask("POST", "/api/customers/add", dicPlan)[1]
    assert dicNew["sent"]
    _lstTo, strSubject, strText, _strFrom = post.wait(1)
    assert strSubject == "Welcome to Palworld" and strText.startswith("Hi Wolf: http") and strText.endswith(" {other}")
    strId = objBoss.ask("GET", "/api/customers")[1]["customers"][0]["id"]
    assert objBoss.ask("POST", "/api/customers/invite", {"id": strId})[1]["sent"]
    assert post.wait(2)[1] == "Your new password"
    assert letter("", "") == 200 and not objBoss.ask("GET", "/api/customers")[1]["mail"]["letters"][0]["own"]
    # When the mail server refuses, the owner hears it.
    post.strRefusal = "Mailbox full"
    objBoss.ask("POST", "/api/customers/invite", {"id": strId})
    until(lambda: "The email to Wolf was not sent" in post.objRented.objPair.objNear.titles())


@pytest.mark.parametrize(
    ("strText", "blnFine"),
    [
        (MAIL, True),
        ("a.b+c@mail.example.co.uk", True),
        ("wolf@example", False),
        ("wolf@example.com, fox@example.com", False),
        ("wolf@example.com\nBcc: fox@example.com", False),
        ("Wolf <wolf@example.com>", False),
        ("", False),
    ],
)
def test_one_address_and_nothing_else(strText: str, blnFine: bool) -> None:
    """Nobody can slip a second address or a line of their own into an email."""
    assert is_email(strText) is blnFine
