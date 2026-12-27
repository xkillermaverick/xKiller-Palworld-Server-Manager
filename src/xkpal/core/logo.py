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

from ..services import UPDATE_FILES
from .download import DownloadError, download
from .files import replace_with_retry
from .tasks import Task


class LogoChanged:
    """Sent when another logo was saved, so that the window can show it."""


NAME = "logo.png"
LARGEST = 1024**2
# The width and height a logo may have. A picture that claims to be huge could fill the memory.
SMALLEST, WIDEST = 48, 1024
START = b"\x89PNG\r\n\x1a\n"


def usable(pthPicture: Path) -> bool:
    """Says if a file is a complete, roughly square PNG of a sensible size. Looks only, and never opens it."""
    try:
        bytData = pthPicture.read_bytes() if pthPicture.stat().st_size <= LARGEST else b""
    except OSError:
        return False
    if not bytData.startswith(START) or bytData[12:16] != b"IHDR" or b"IEND" not in bytData[-16:]:
        return False
    intWidth, intHeight = (int.from_bytes(bytData[intAt : intAt + 4], "big") for intAt in (16, 20))
    if not (SMALLEST <= intWidth <= WIDEST and SMALLEST <= intHeight <= WIDEST):
        return False
    return max(intWidth, intHeight) <= 1.5 * min(intWidth, intHeight)


def refresh(varAnswer: Any, pthRoot: Path) -> bool:
    """Gets the logo named in the website's answer, when it is another one than the app has. Says if it changed."""
    if not isinstance(varAnswer, dict):
        return False
    strFile, strDigest = str(varAnswer.get("logo") or ""), str(varAnswer.get("logo_sha256") or "").strip().lower()
    if not re.fullmatch(r"\w[\w-]*\.png", strFile, re.ASCII) or not re.fullmatch(r"[0-9a-f]{64}", strDigest):
        return False
    pthLogo = pthRoot / NAME
    with contextlib.suppress(OSError):
        if hashlib.sha256(pthLogo.read_bytes()).hexdigest() == strDigest:
            return False
    pthNew = pthRoot / f"new-{NAME}"
    try:
        download(UPDATE_FILES + strFile, pthNew, Task("Logo"), strSha256=strDigest, intLimit=LARGEST)
        if not usable(pthNew):
            raise DownloadError("The website's logo is not a picture this app can use.")
        replace_with_retry(pthNew, pthLogo)
        return True
    finally:
        with contextlib.suppress(OSError):
            pthNew.unlink()
