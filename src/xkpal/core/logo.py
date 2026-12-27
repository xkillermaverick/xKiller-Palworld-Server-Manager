"""Keeps a copy of the clan's logo from the website, checked before it is ever shown.

The app always has a logo of its own. This one is used instead when the website offers one, and it
stays on this computer, so the app looks the same without internet.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
from pathlib import Path
from typing import Any

from .. import services
from .download import DownloadError, download
from .files import replace_with_retry
from .tasks import Task


class LogoChanged:
    """Sent when another logo was saved, so that the window can show it."""


NAME = "logo.png"
# The website allows 200 KB. Reading stops a little later.
LARGEST = 300 * 1024
# The width and height a logo may have. A picture that claims to be huge could fill the memory.
SMALLEST, WIDEST = 16, 512
START = b"\x89PNG\r\n\x1a\n"


def usable(pthPicture: Path) -> bool:
    """Says if a file is a complete, square PNG of a sensible size. Looks only, and never opens it."""
    try:
        bytData = pthPicture.read_bytes() if pthPicture.stat().st_size <= LARGEST else b""
    except OSError:
        return False
    if not bytData.startswith(START) or bytData[12:16] != b"IHDR" or b"IEND" not in bytData[-16:]:
        return False
    intWidth, intHeight = (int.from_bytes(bytData[intAt : intAt + 4], "big") for intAt in (16, 20))
    return intWidth == intHeight and SMALLEST <= intWidth <= WIDEST


def refresh(varOffered: Any, pthRoot: Path) -> bool:
    """Takes over the logo the website offers, when it is another one than the app has. Says if it changed.

    None means that the website has no logo, so the one that came with the app is used again.
    """
    pthLogo = pthRoot / NAME
    if varOffered is None:
        blnHad = pthLogo.exists()
        pthLogo.unlink(missing_ok=True)
        return blnHad
    strDigest = str(varOffered.get("sha256") or "").strip().lower() if isinstance(varOffered, dict) else ""
    if not re.fullmatch(r"[0-9a-f]{64}", strDigest):
        return False
    with contextlib.suppress(OSError):
        if hashlib.sha256(pthLogo.read_bytes()).hexdigest() == strDigest:
            return False
    pthNew = pthRoot / f"new-{NAME}"
    try:
        download(services.LOGO, pthNew, Task("Logo"), strSha256=strDigest, intLimit=LARGEST)
        if not usable(pthNew):
            raise DownloadError("The website's logo is not a picture this app can use.")
        replace_with_retry(pthNew, pthLogo)
        return True
    finally:
        with contextlib.suppress(OSError):
            pthNew.unlink()
