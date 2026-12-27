"""Talks to the xKiller website: signing in, pair codes, product keys, reports and orders.

The app always calls out; nothing calls in. Whatever the website writes is only ever shown as text.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .. import __version__, services
from .download import USER_AGENT, closed

MAX_ANSWER = 256 * 1024
# Windows Credential Manager holds at most 1280 characters.
TOKEN = range(16, 1281)

_REASONS = {
    404: "That product key is not right.",
    409: "This product key is in use on another computer. Take it off there first.",
    410: "This product key was taken back.",
    429: "Too many tries. Wait a while and try again.",
}
_PAIR_REASONS = {
    403: "The sign-in was refused on the website.",
    410: "It took too long, or the answer was no. Try again with a new code.",
    429: "Too many tries. Wait a while and try again.",
}
_CODE = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}")


class RemoteError(RuntimeError):
    """The website could not be reached or refused, in words the user can read."""

    def __init__(self, strMessage: str, intStatus: int = 0, strWebsite: str = "") -> None:
        """Keeps the website's answer code, which decides what happens next, and its own words if it sent any."""
        super().__init__(strMessage)
        self.intStatus = intStatus
        self.strWebsite = strWebsite


@dataclass(frozen=True, slots=True)
class Standing:
    """What the website says about an account or a product key."""

    strAccount: str = ""
    blnActive: bool = False
    # How many days the app may go on without reaching the website. 0 means for ever.
    intOfflineDays: int = 0
    strWarning: str = ""
    # The website is able to control this app.
    blnRemote: bool = False


@dataclass(frozen=True, slots=True)
class Pass:
    """A token, and what the website said when it handed it out."""

    strToken: str = field(repr=False)
    objStanding: Standing


@dataclass(frozen=True, slots=True)
class Order:
    """One thing the website asks this app to do."""

    intId: int
    strServer: str
    strOrder: str
    strText: str


@dataclass(frozen=True, slots=True)
class PairCode:
    """A sign-in that waits for its person on the website."""

    # Only this app and the website know the ticket. The code is for people.
    strTicket: str = field(repr=False)
    strCode: str
    dblEvery: float
    dblUntil: float

    def page(self, intPort: int = 0) -> str:
        """Where the person says yes. It is built here, so the website cannot send anyone to another address.

        With a port, the browser comes back to this app afterwards.
        """
        return f"{services.PAIR_PAGE}{self.strCode}" + (f"/{intPort}" if intPort else "")


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following one could send the token to another address."""

    def redirect_request(self, *_tupArguments: Any) -> None:
        """Never follows the website to another address."""
        return None


_objOpener = urllib.request.build_opener(_NoRedirects)


def plain(varWords: Any, intLongest: int = 300) -> str:
    """Words from the website on one line, without signs that nobody can see or that turn text around."""
    if not isinstance(varWords, str):
        return ""
    strSpaced = "".join(
        " " if strSign.isspace() else strSign
        for strSign in varWords[: intLongest * 4]
        if strSign.isspace() or not unicodedata.category(strSign).startswith("C")
    )
    return " ".join(strSpaced.split())[:intLongest]


def _read(bytRaw: bytes) -> dict[str, Any] | None:
    """The answer as names and values, or nothing when it is something else or too large."""
    try:
        varAnswer = json.loads(bytRaw) if len(bytRaw) <= MAX_ANSWER else None
    except ValueError:
        return None
    return varAnswer if isinstance(varAnswer, dict) else None


def _post(strUrl: str, dicBody: dict[str, Any], dicReasons: dict[int, str] | None = None) -> dict[str, Any]:
    """Sends one message to the website and reads its answer, up to a size limit."""
    if not strUrl.startswith("https://"):
        raise RemoteError("The website is only used over a secure address.")
    if closed(strUrl):
        raise RemoteError("Offline mode is on, so the website is not contacted.")
    bytData = json.dumps(dicBody, ensure_ascii=False).encode("utf-8")
    dicHeaders = {"User-Agent": USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"}
    objRequest = urllib.request.Request(strUrl, bytData, dicHeaders, method="POST")
    try:
        with _objOpener.open(objRequest, timeout=20) as objResponse:
            dicAnswer = _read(objResponse.read(MAX_ANSWER + 1))
    except urllib.error.HTTPError as excError:
        with excError:
            try:
                strWebsite = plain((_read(excError.read(MAX_ANSWER + 1)) or {}).get("error"))
            except OSError:
                strWebsite = ""
        strOurs = (dicReasons or {}).get(excError.code, f"The website answered with error {excError.code}.")
        raise RemoteError(strWebsite or strOurs, excError.code, strWebsite) from None
    except (OSError, ValueError):
        raise RemoteError("The website is not answering.") from None
    if dicAnswer is None:
        raise RemoteError("The website sent an answer this app could not read.")
    return dicAnswer


def _number(varValue: Any, dblLow: float, dblHigh: float, dblElse: float) -> float:
    """A number from the website, kept between two others."""
    if isinstance(varValue, bool) or not isinstance(varValue, (int, float)) or varValue != varValue:
        return dblElse
    return float(min(dblHigh, max(dblLow, varValue)))


def _token(dicAnswer: dict[str, Any], strName: str) -> str:
    """Reads a token or a ticket, and refuses anything that does not look like one."""
    varToken = dicAnswer.get(strName)
    if not isinstance(varToken, str) or len(varToken) not in TOKEN or not varToken.isascii() or not varToken.isprintable():
        raise RemoteError("The website sent an answer this app could not read.")
    return varToken


def _standing(dicAnswer: dict[str, Any], *, blnAccount: bool) -> Standing:
    """Reads what the website says about an account or a key."""
    strAccount = plain(dicAnswer.get("account"), 60)
    if blnAccount and not strAccount:
        raise RemoteError("The website sent an answer this app could not read.")
    return Standing(
        strAccount,
        # A key that was accepted is active. An account only is when the website says so.
        dicAnswer.get("active") is True if blnAccount else True,
        int(_number(dicAnswer.get("offline_days"), 0, 3650, 0)),
        plain(dicAnswer.get("warning"), 500),
        blnAccount and dicAnswer.get("remote") is True,
    )


# Signing in


def ask_code(strMachine: str, strComputer: str) -> PairCode:
    """Asks the website for a pair code for this computer."""
    dicBody = {"machine": strMachine, "computer": strComputer[:60], "version": __version__[:20]}
    dicAnswer = _post(services.PAIR, dicBody, _PAIR_REASONS)
    strCode = str(dicAnswer.get("code") or "").upper()
    if not _CODE.fullmatch(strCode):
        raise RemoteError("The website sent an answer this app could not read.")
    dblUntil = time.monotonic() + _number(dicAnswer.get("seconds"), 60, 1800, 600)
    return PairCode(_token(dicAnswer, "ticket"), strCode, _number(dicAnswer.get("every"), 2, 30, 3), dblUntil)


def look_code(objCode: PairCode) -> Pass | None:
    """The account once its person said yes on the website, or None while that has not happened."""
    if time.monotonic() > objCode.dblUntil:
        raise RemoteError(_PAIR_REASONS[410], 410)
    dicAnswer = _post(services.PAIR_LOOK, {"ticket": objCode.strTicket}, _PAIR_REASONS)
    if dicAnswer.get("state") == "paired":
        return Pass(_token(dicAnswer, "token"), _standing(dicAnswer, blnAccount=True))
    return None


def look_account(strToken: str) -> Standing:
    """Who is signed in, and what that account may do now."""
    return _standing(_post(services.ME, {"token": strToken, "version": __version__}), blnAccount=True)


# Product keys


def activate(strKey: str, strMachine: str, strComputer: str) -> Pass:
    """Trades a product key for a token. The key is sent as it was typed, and is not kept."""
    dicBody = {"key": strKey.strip()[:80], "machine": strMachine, "computer": strComputer[:60], "version": __version__[:20]}
    dicAnswer = _post(services.ACTIVATE, dicBody, _REASONS)
    return Pass(_token(dicAnswer, "token"), _standing(dicAnswer, blnAccount=False))


def look_key(strToken: str) -> Standing:
    """Asks if the product key still counts."""
    dicAnswer = _post(services.ACTIVATE_LOOK, {"token": strToken, "version": __version__}, _REASONS)
    if dicAnswer.get("ok") is not True:
        raise RemoteError("The website sent an answer this app could not read.")
    return _standing(dicAnswer, blnAccount=False)


# Remote control


def report(strToken: str, lstServers: list[dict[str, Any]], lstDone: list[dict[str, Any]]) -> tuple[float, list[Order]]:
    """Returns how long to wait before the next report, and what the website asks for."""
    dicAnswer = _post(services.REPORT, {"token": strToken, "version": __version__, "servers": lstServers, "done": lstDone})
    lstOrders = []
    varAsked = dicAnswer.get("orders")
    for varRaw in varAsked[:50] if isinstance(varAsked, list) else []:
        if isinstance(varRaw, dict) and isinstance(varRaw.get("id"), int) and not isinstance(varRaw["id"], bool):
            itrWords = (str(varRaw.get(strName) or "") for strName in ("server", "do", "text"))
            lstOrders.append(Order(varRaw["id"], *itrWords))
    return _number(dicAnswer.get("every"), 5, 300, 20), lstOrders


def leave(strToken: str) -> None:
    """Signs out, or takes the product key off this computer."""
    _post(services.LEAVE, {"token": strToken})
