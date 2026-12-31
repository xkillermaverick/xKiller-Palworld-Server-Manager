"""What waits for a second person."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def waiting(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """What somebody asked for, and what they may agree to."""
    return objHost.objSecond.rows(objCaller)


def answer(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Agrees, refuses or takes back."""
    return {"said": objHost.objSecond.answer(objCaller, text_of(dicAsked, "id", 40), blnYes=dicAsked.get("yes") is True)}


ROUTES = (
    Route("GET", "/api/second", waiting),
    Route("POST", "/api/second", answer, blnProof=True),
)
