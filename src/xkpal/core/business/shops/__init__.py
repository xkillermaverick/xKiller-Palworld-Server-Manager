"""The kinds of shop that can send orders. Each is one small file, and all of them end up in ``business/shop.py``.

To add a shop, write a file with a ``KIND`` like the others and name it here. Everything else follows by itself: the
address, the switch on the Customers page, and the place where its secret is kept.
"""

from __future__ import annotations

from . import own, stripe
from .kind import ShopKind

KINDS: dict[str, ShopKind] = {objKind.strId: objKind for objKind in (stripe.KIND, own.KIND)}


def secret_name(strId: str) -> str:
    """Under which name the secret of a shop is kept."""
    return f"shop {strId}"
