"""Keeps a copy of the clan's logo from the website, checked before it is ever shown.

The app always has a logo of its own. This one is used instead when the website offers one, and it
stays on this computer, so the app looks the same without internet.
"""

from __future__ import annotations

import contextlib
import re
from typing import TYPE_CHECKING, Any

from .. import services
from . import webpicture

if TYPE_CHECKING:
    from .engine import Engine


class LogoChanged:
    """Sent when another logo was saved, so that the window can show it."""


NAME = "logo.png"
_FROM = "logo.sha256"  # The fingerprint of the website's file. The copy here was painted again, so it has another one.


def refresh(varOffered: Any, objEngine: Engine) -> bool:
    """Takes over the logo the website offers, when it is another one than the app has. Says if it changed.

    None means that the website has no logo, so the one that came with the app is used again.
    """
    pthLogo, pthFrom = objEngine.objPaths.pthRoot / NAME, objEngine.objPaths.pthRoot / _FROM
    if varOffered is None:
        blnHad = pthLogo.exists()
        pthFrom.unlink(missing_ok=True)
        pthLogo.unlink(missing_ok=True)
        return blnHad
    strDigest = str(varOffered.get("sha256") or "").strip().lower() if isinstance(varOffered, dict) else ""
    if not re.fullmatch(r"[0-9a-f]{64}", strDigest):
        return False
    with contextlib.suppress(OSError, ValueError):
        if pthLogo.exists() and pthFrom.read_text(encoding="ascii") == strDigest:
            return False
    webpicture.fetch(services.LOGO, strDigest, pthLogo, objEngine)
    pthFrom.write_text(strDigest, encoding="ascii")
    return True
