"""What every kind of shop has to say about itself."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ...settings import PLAN_NAMES
from ..shop import Shop


@dataclass(frozen=True, slots=True)
class ShopKind:
    """A shop that sends signed messages."""

    strId: str
    strName: str
    # The header with the signature.
    strHeader: str
    # What to do with a message. It gets the shop, the message and the address of the website, and gives the answer.
    fncDo: Callable[[Shop, dict[str, Any], str], dict[str, Any]]
    # Some shops send the same message again on purpose.
    blnOnce: bool = True
    # Says if the app makes the secret, or the shop does.
    blnOurs: bool = True


def whole(varValue: object, intElse: int) -> int:
    """A whole number a shop sent, in whatever form."""
    try:
        return int(str(varValue).strip())
    except ValueError:
        return intElse


def limits(dicSaid: dict[str, Any]) -> dict[str, int]:
    """What each server may use, from what a shop sent. What it does not name has no limit."""
    return {strField: whole(dicSaid.get(strName), 0) for strName, strField in PLAN_NAMES.items()}
