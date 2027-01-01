"""Emails to customers: a welcome with the link, a new password, the end of the paid time, paused, and back again.

They go out over the mail server of the alerts, in the owner's own words when there are some. Everybody hears of each
change once, also when the app was closed in the meantime.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import brand, text
from ..events import Kind, Level
from .customers import Customer, CustomerError, Customers, MailRules

if TYPE_CHECKING:
    from ..engine import Engine

SOON = 3 * 86400.0
SUBJECT_LIMIT, TEXT_LIMIT = 150, 4000


@dataclass(frozen=True, slots=True)
class Letter:
    """One kind of email with its usual words. What stands in braces is filled in."""

    strTitle: str
    strSubject: str
    strText: str
    tupGaps: tuple[str, ...] = ("name", "site")


LETTERS = {
    "welcome": Letter(
        "Welcome",
        "Your server is ready",
        "Hello {name},\n\nyour Palworld server is ready. Choose your password here:\n\n{link}\n\n"
        "The link works once, for seven days.\n\n{site}",
        ("name", "link", "site"),
    ),
    "password": Letter(
        "New password",
        "Your new password",
        "Hello {name},\n\nchoose a new password here:\n\n{link}\n\nThe link works once, for seven days.\n\n{site}",
        ("name", "link", "site"),
    ),
    "ending": Letter(
        "Ends soon",
        "Your server ends soon",
        "Hello {name},\n\nyour Palworld server is paid until {date}. Extend it to keep playing.\n\n{site}",
        ("name", "date", "site"),
    ),
    "paused": Letter(
        "Paused",
        "Your server is paused",
        "Hello {name},\n\nyour Palworld server is paused. {reason}\n\nYour world is kept.\n\n{site}",
        ("name", "reason", "site"),
    ),
    "back": Letter(
        "Back again", "Your server is back", "Hello {name},\n\nyour Palworld server can be used again.\n\n{site}"
    ),
}


class Mail:
    """Writes to the customers of one book."""

    def __init__(self, objEngine: Engine, objBook: Customers) -> None:
        """Nothing is sent before the owner turns it on."""
        self._objEngine, self._objBook = objEngine, objBook

    @property
    def ready(self) -> bool:
        """Says if there is a mail server to send with."""
        objServer = self._objEngine.settings.objNotifications.objEmail
        return bool(objServer.strHost and (objServer.strSender or objServer.strUsername))

    def words(self, strKind: str) -> tuple[str, str, bool]:
        """The subject and the text of a letter, and whether they are the owner's own."""
        if lstOwn := self._objBook.mail().dicTexts.get(strKind):
            return lstOwn[0], lstOwn[1], True
        return self._objEngine.told(LETTERS[strKind].strSubject), self._objEngine.told(LETTERS[strKind].strText), False

    def set_words(self, strKind: str, strSubject: str, strText: str) -> None:
        """Keeps the owner's own words, or goes back to the usual ones when both are empty."""
        if strKind not in LETTERS:
            raise CustomerError("There is no such email.")
        strSubject, strText = (
            " ".join(strSubject.split())[:SUBJECT_LIMIT],
            strText.replace("\r\n", "\n").strip()[:TEXT_LIMIT],
        )
        if bool(strSubject) != bool(strText):
            raise CustomerError("Write a subject and a text.")
        if strText and "link" in LETTERS[strKind].tupGaps and "{link}" not in strText:
            raise CustomerError("The text needs {link}, or nobody finds the way in.")
        dicTexts = {strOne: lstOne for strOne, lstOne in self._objBook.mail().dicTexts.items() if strOne != strKind}
        self._objBook.set_mail(dicTexts=dicTexts | ({strKind: [strSubject, strText]} if strText else {}))

    def send(self, strKind: str, objCustomer: Customer, **dicGaps: str) -> bool:
        """Sends a letter in the background. Gives False when emails are off or there is no address."""
        objRules: MailRules = self._objBook.mail()
        if not objRules.blnOn or not objCustomer.strEmail:
            return False
        strSubject, strText, _blnOwn = self.words(strKind)
        strSite = brand.panel_name(self._objEngine) or self._objEngine.settings.objSite.strTitle.strip() or "Palworld"
        for strGap, strValue in ({"name": objCustomer.strName, "site": strSite} | dicGaps).items():
            strSubject, strText = (strOne.replace(f"{{{strGap}}}", strValue) for strOne in (strSubject, strText))
        self._objEngine.background(lambda: self._deliver(objCustomer, strSubject, strText, strSite), "letters")
        return True

    def _deliver(self, objCustomer: Customer, strSubject: str, strText: str, strFrom: str) -> None:
        """Hands it to the mail server. The owner hears when that did not work."""
        from ..parts.notify import AlertError, post_mail

        try:
            post_mail(self._objEngine, [objCustomer.strEmail], strSubject, strText, strFrom)
        except AlertError as excError:
            self._objEngine.announce_event(
                Kind.NOTE, f"The email to {objCustomer.strName} was not sent", str(excError), Level.WARNING
            )

    def look(self, dblNow: float) -> None:
        """Tells each customer what changed since the last time. Without emails it is only written down."""
        for objOne in self._objBook.everyone():
            strPause, dblEnd = objOne.pause, objOne.dblUntil if 0 < objOne.dblUntil - dblNow < SOON else objOne.dblEndTold
            strBefore, blnEnds = objOne.strPauseTold, dblEnd != objOne.dblEndTold
            if strPause == strBefore and not blnEnds:
                continue
            # Written down first. An email too few is better than the same one every minute.
            self._objBook.told(objOne.strId, strPause, dblEnd)
            if blnEnds and not strPause:
                self.send("ending", objOne, date=self._objEngine.told(text.day(dblEnd)))
            if strPause and not strBefore:
                self.send("paused", objOne, reason=self._objEngine.told(strPause))
            elif strBefore and not strPause:
                self.send("back", objOne)
