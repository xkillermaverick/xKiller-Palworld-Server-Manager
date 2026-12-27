"""Talks to the website for people who entered a product key. The app always calls out; nothing calls in."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .. import __version__, services
from .download import USER_AGENT

MAX_ANSWER = 256 * 1024

_REASONS = {
    404: "That key is not right.",
    409: "This key is in use on another computer. Remove it there or on the website first.",
    410: "This key was taken back.",
    429: "Too many tries. Wait a while and try again.",
}


class RemoteError(RuntimeError):
    """The website could not be reached or refused, in words the user can read."""

    def __init__(self, strMessage: str, intStatus: int = 0) -> None:
        """Keeps the website's answer code, which decides what happens next."""
        super().__init__(strMessage)
        self.intStatus = intStatus


@dataclass(frozen=True, slots=True)
class Activation:
    """What the website answers when a product key is accepted."""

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


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following one could send the token to another address."""

    def redirect_request(self, *_tupArguments: Any) -> None:
        """Never follows the website to another address."""
        return None


_objOpener = urllib.request.build_opener(_NoRedirects)


def tidy_key(strText: str) -> str:
    """Small letters, spaces and missing dashes are fine."""
    strLetters = re.sub(r"[^A-Z0-9]", "", strText.upper())
    if len(strLetters) != 25:
        raise RemoteError("A product key has 25 letters and numbers, in five groups of five.")
    return "-".join(strLetters[intStart : intStart + 5] for intStart in range(0, 25, 5))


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


def _every(dicAnswer: dict[str, Any]) -> float:
    """How often to report, kept between 5 seconds and 5 minutes."""
    varValue = dicAnswer.get("every")
    if isinstance(varValue, bool) or not isinstance(varValue, (int, float)):
        return 20.0
    return float(min(300, max(5, varValue)))


def activate(strKey: str, strMachine: str, strComputer: str) -> Activation:
    """Trades a product key for a token. The key is not kept."""
    dicBody = {"key": tidy_key(strKey), "machine": strMachine, "computer": strComputer, "version": __version__}
    try:
        dicAnswer = _post(services.ACTIVATE, dicBody)
    except RemoteError as excError:
        raise RemoteError(_REASONS.get(excError.intStatus, str(excError)), excError.intStatus) from None
    strToken, strAccount = dicAnswer.get("token"), dicAnswer.get("account")
    # Windows Credential Manager holds at most 1280 characters.
    if (
        not isinstance(strToken, str)
        or not 16 <= len(strToken) <= 1280
        or not isinstance(strAccount, str)
        or not strAccount.strip()
    ):
        raise RemoteError("The website sent an answer this app could not read.")
    return Activation(strToken, " ".join(strAccount.split())[:60], _every(dicAnswer))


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
