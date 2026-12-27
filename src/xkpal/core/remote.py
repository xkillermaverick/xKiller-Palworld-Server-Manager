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
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class Activation:
    token: str = field(repr=False)
    account: str
    every: float


@dataclass(frozen=True, slots=True)
class Order:
    id: int
    server: str
    do: str
    text: str


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following one could send the token to another address."""

    def redirect_request(self, *_arguments: Any) -> None:
        return None


_opener = urllib.request.build_opener(_NoRedirects)


def tidy_key(text: str) -> str:
    """Small letters, spaces and missing dashes are fine."""
    letters = re.sub(r"[^A-Z0-9]", "", text.upper())
    if len(letters) != 25:
        raise RemoteError("A product key has 25 letters and numbers, in five groups of five.")
    return "-".join(letters[start : start + 5] for start in range(0, 25, 5))


def _post(url: str, body: dict[str, Any]) -> dict[str, Any]:
    if not url.startswith("https://"):
        raise RemoteError("Remote control only works over a secure address.")
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"}
    request = urllib.request.Request(url, data, headers, method="POST")
    try:
        with _opener.open(request, timeout=20) as response:
            raw = response.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as error:
        error.close()
        raise RemoteError(f"The website answered with error {error.code}.", error.code) from None
    except (OSError, ValueError):
        raise RemoteError("The website is not answering.") from None
    try:
        answer = json.loads(raw) if len(raw) <= MAX_ANSWER else None
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise RemoteError("The website sent an answer this app could not read.")
    return answer


def _every(answer: dict[str, Any]) -> float:
    value = answer.get("every")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 20.0
    return float(min(300, max(5, value)))


def activate(key: str, machine: str, computer: str) -> Activation:
    body = {"key": tidy_key(key), "machine": machine, "computer": computer, "version": __version__}
    try:
        answer = _post(services.ACTIVATE, body)
    except RemoteError as error:
        raise RemoteError(_REASONS.get(error.status, str(error)), error.status) from None
    token, account = answer.get("token"), answer.get("account")
    # Windows Credential Manager holds at most 1280 characters.
    if not isinstance(token, str) or not 16 <= len(token) <= 1280 or not isinstance(account, str) or not account.strip():
        raise RemoteError("The website sent an answer this app could not read.")
    return Activation(token, " ".join(account.split())[:60], _every(answer))


def report(token: str, servers: list[dict[str, Any]], done: list[dict[str, Any]]) -> tuple[float, list[Order]]:
    """Returns how long to wait before the next report, and what the website asks for."""
    answer = _post(services.REPORT, {"token": token, "version": __version__, "servers": servers, "done": done})
    orders = []
    asked = answer.get("orders")
    for raw in asked[:50] if isinstance(asked, list) else []:
        if isinstance(raw, dict) and isinstance(raw.get("id"), int) and not isinstance(raw["id"], bool):
            words = (str(raw.get(name) or "") for name in ("server", "do", "text"))
            orders.append(Order(raw["id"], *words))
    return _every(answer), orders


def leave(token: str) -> None:
    _post(services.LEAVE, {"token": token})
