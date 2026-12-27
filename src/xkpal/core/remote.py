"""Talks to the website for people who entered a product key or a pair code. The app always calls out; nothing calls in."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .. import __version__, services
from .download import USER_AGENT

MAX_ANSWER = 256 * 1024

# How many letters and numbers each has. The website gives out both, and both do the same.
PRODUCT_KEY = 25
PAIR_CODE = range(6, 13)

_REASONS = {
    404: "That key or code is not right.",
    409: "This key or code is in use on another computer. Remove it there or on the website first.",
    410: "This key or code was taken back.",
    429: "Too many tries. Wait a while and try again.",
}


_SIGN_IN_REASONS = {
    403: "The sign-in was refused on the website.",
    404: "The website no longer knows this sign-in. Try again.",
    410: "It took too long, so the sign-in was called off. Try again.",
    429: "Too many tries. Wait a while and try again.",
}

_CODE = re.compile(r"[A-Z0-9]{4}-?[A-Z0-9]{4}")


class RemoteError(RuntimeError):
    """The website could not be reached or refused, in words the user can read."""

    def __init__(self, strMessage: str, intStatus: int = 0) -> None:
        """Keeps the website's answer code, which decides what happens next."""
        super().__init__(strMessage)
        self.intStatus = intStatus


@dataclass(frozen=True, slots=True)
class Pairing:
    """What the website answers when a product key or a pair code is accepted."""

    strToken: str = field(repr=False)
    strAccount: str
    dblEvery: float


@dataclass(frozen=True, slots=True)
class Order:
    """One thing the website asks this app to do."""

    intId: int
    strServer: str
    strOrder: str
    strText: str


@dataclass(frozen=True, slots=True)
class SignIn:
    """A sign-in that waits for its person on the website."""

    # Only this app and the website know this one. The code is for people, who compare it with the website's.
    strSecret: str = field(repr=False)
    strCode: str
    dblEvery: float
    dblUntil: float

    @property
    def page(self) -> str:
        """Where the person signs in. It is built here, so the website cannot send anyone to another address."""
        return f"{services.SIGN_IN_PAGE}?code={self.strCode}"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following one could send the token to another address."""

    def redirect_request(self, *_tupArguments: Any) -> None:
        """Never follows the website to another address."""
        return None


_objOpener = urllib.request.build_opener(_NoRedirects)


def tidy_code(strText: str) -> str:
    """A product key in groups of five, or a pair code as it is. Small letters, spaces and dashes are fine in both."""
    strLetters = re.sub(r"[^A-Z0-9]", "", strText.upper())
    if len(strLetters) in PAIR_CODE:
        return strLetters
    if len(strLetters) != PRODUCT_KEY:
        raise RemoteError(
            f"A product key has {PRODUCT_KEY} letters and numbers. A pair code has {PAIR_CODE[0]} to {PAIR_CODE[-1]}."
        )
    return "-".join(strLetters[intStart : intStart + 5] for intStart in range(0, PRODUCT_KEY, 5))


def _post(strUrl: str, dicBody: dict[str, Any]) -> dict[str, Any]:
    """Sends one message to the website and reads its answer, up to a size limit."""
    if not strUrl.startswith("https://"):
        raise RemoteError("Remote control only works over a secure address.")
    bytData = json.dumps(dicBody, ensure_ascii=False).encode("utf-8")
    dicHeaders = {"User-Agent": USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"}
    objRequest = urllib.request.Request(strUrl, bytData, dicHeaders, method="POST")
    try:
        with _objOpener.open(objRequest, timeout=20) as objResponse:
            bytRaw = objResponse.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as excError:
        excError.close()
        raise RemoteError(f"The website answered with error {excError.code}.", excError.code) from None
    except (OSError, ValueError):
        raise RemoteError("The website is not answering.") from None
    try:
        dicAnswer = json.loads(bytRaw) if len(bytRaw) <= MAX_ANSWER else None
    except ValueError:
        dicAnswer = None
    if not isinstance(dicAnswer, dict):
        raise RemoteError("The website sent an answer this app could not read.")
    return dicAnswer


def _number(varValue: Any, dblLow: float, dblHigh: float, dblElse: float) -> float:
    """A number from the website, kept between two others."""
    if isinstance(varValue, bool) or not isinstance(varValue, (int, float)) or varValue != varValue:
        return dblElse
    return float(min(dblHigh, max(dblLow, varValue)))


def _every(dicAnswer: dict[str, Any]) -> float:
    """How often to report, kept between 5 seconds and 5 minutes."""
    return _number(dicAnswer.get("every"), 5, 300, 20)


def _pairing(dicAnswer: dict[str, Any]) -> Pairing:
    """Reads the token and the account's name, and refuses anything that does not look like them."""
    strToken, strAccount = dicAnswer.get("token"), dicAnswer.get("account")
    # Windows Credential Manager holds at most 1280 characters.
    if (
        not isinstance(strToken, str)
        or not 16 <= len(strToken) <= 1280
        or not isinstance(strAccount, str)
        or not strAccount.strip()
    ):
        raise RemoteError("The website sent an answer this app could not read.")
    return Pairing(strToken, " ".join(strAccount.split())[:60], _every(dicAnswer))


def pair(strCode: str, strMachine: str, strComputer: str) -> Pairing:
    """Trades a product key or a pair code for a token. Neither is kept."""
    # The website calls both of them "key" and the address "activate". Those names are part of the agreement with it.
    dicBody = {"key": tidy_code(strCode), "machine": strMachine, "computer": strComputer, "version": __version__}
    try:
        dicAnswer = _post(services.ACTIVATE, dicBody)
    except RemoteError as excError:
        raise RemoteError(_REASONS.get(excError.intStatus, str(excError)), excError.intStatus) from None
    return _pairing(dicAnswer)


def ask_sign_in(strMachine: str, strComputer: str) -> SignIn:
    """Asks the website to open a sign-in for this computer."""
    dicAnswer = _post(services.SIGN_IN, {"machine": strMachine, "computer": strComputer, "version": __version__})
    strSecret, strCode = dicAnswer.get("id"), str(dicAnswer.get("code") or "").upper()
    if not isinstance(strSecret, str) or not 32 <= len(strSecret) <= 512 or not _CODE.fullmatch(strCode):
        raise RemoteError("The website sent an answer this app could not read.")
    dblUntil = time.monotonic() + _number(dicAnswer.get("expires"), 60, 1800, 600)
    return SignIn(strSecret, strCode, _number(dicAnswer.get("every"), 2, 30, 5), dblUntil)


def check_sign_in(objSign: SignIn) -> Pairing | None:
    """The account once its person said yes on the website, or None while that has not happened."""
    if time.monotonic() > objSign.dblUntil:
        raise RemoteError("It took too long, so the sign-in was called off. Try again.", 410)
    try:
        dicAnswer = _post(services.SIGN_IN_CHECK, {"id": objSign.strSecret})
    except RemoteError as excError:
        raise RemoteError(_SIGN_IN_REASONS.get(excError.intStatus, str(excError)), excError.intStatus) from None
    return None if dicAnswer.get("waiting") is True else _pairing(dicAnswer)


def report(strToken: str, lstServers: list[dict[str, Any]], lstDone: list[dict[str, Any]]) -> tuple[float, list[Order]]:
    """Returns how long to wait before the next report, and what the website asks for."""
    dicAnswer = _post(services.REPORT, {"token": strToken, "version": __version__, "servers": lstServers, "done": lstDone})
    lstOrders = []
    varAsked = dicAnswer.get("orders")
    for varRaw in varAsked[:50] if isinstance(varAsked, list) else []:
        if isinstance(varRaw, dict) and isinstance(varRaw.get("id"), int) and not isinstance(varRaw["id"], bool):
            itrWords = (str(varRaw.get(strName) or "") for strName in ("server", "do", "text"))
            lstOrders.append(Order(varRaw["id"], *itrWords))
    return _every(dicAnswer), lstOrders


def leave(strToken: str) -> None:
    """Tells the website that this app no longer takes orders."""
    _post(services.LEAVE, {"token": strToken})
