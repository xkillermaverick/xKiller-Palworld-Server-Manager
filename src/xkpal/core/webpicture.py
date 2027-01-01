"""Pictures from the website: the logo, and the ones of its messages. Only their dots are kept, painted again.

A picture has to be the very one the signed answer names, and a square PNG of a sensible size. It is looked through for
programs, and the virus scanners see it as well when they look at downloads. It is opened for the first time by a helper
that can do nothing else, in a folder that is gone afterwards.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from . import doubt
from .airlock import AirlockError, gate
from .download import DownloadError, HeldBack, download
from .files import replace_with_retry
from .tasks import Task

if TYPE_CHECKING:
    from .engine import Engine

# The website allows 200 KB. Reading stops a little later. Painted again, a picture can be larger.
LARGEST = 300 * 1024
_KEPT = 2 * 1024**2
# The width and height a picture may have. One that claims to be huge could fill the memory.
SMALLEST, WIDEST = 16, 512
START = b"\x89PNG\r\n\x1a\n"


class Infected(Exception):
    """A picture with something in it that is no picture."""


def usable(pthPicture: Path) -> bool:
    """Says if a file is a complete, square PNG of a sensible size. Looks only, and never opens it."""
    try:
        bytData = pthPicture.read_bytes() if pthPicture.stat().st_size <= _KEPT else b""
    except OSError:
        return False
    if not bytData.startswith(START) or bytData[12:16] != b"IHDR" or b"IEND" not in bytData[-16:]:
        return False
    intWidth, intHeight = (int.from_bytes(bytData[intAt : intAt + 4], "big") for intAt in (16, 20))
    return intWidth == intHeight and SMALLEST <= intWidth <= WIDEST


def fetch(strUrl: str, strDigest: str, pthTarget: Path, objEngine: Engine) -> None:
    """Loads a picture, checks it and puts it in its place. Raises DownloadError, or Infected when somebody hid something."""
    _take(
        lambda pthNew: download(strUrl, pthNew, Task("Picture"), strSha256=strDigest, intLimit=LARGEST), pthTarget, objEngine
    )


def keep(bytPicture: bytes, pthTarget: Path, objEngine: Engine) -> None:
    """The same for a picture that came along with a signed answer."""
    _take(lambda pthNew: pthNew.write_bytes(bytPicture[: LARGEST + 1]), pthTarget, objEngine)


def _take(fncGet: Callable[[Path], object], pthTarget: Path, objEngine: Engine) -> None:
    """Gets a picture into a closed folder, looks at it from every side, and only then puts it in its place."""
    with gate.closed(pthTarget.parent) as pthFolder:
        pthNew = pthFolder / "picture.png"
        fncGet(pthNew)
        if strWrong := doubt.picture(pthNew.read_bytes()):
            raise Infected(strWrong)
        if not usable(pthNew):
            raise DownloadError("The picture is not one this app can use.")
        try:
            if objEngine.fncCheckOwn is not None:
                objEngine.fncCheckOwn(pthNew)
        except HeldBack as excError:
            raise Infected(doubt.SAYS["file"]) from excError
        try:
            gate.picture_or_film(pthNew)
        except AirlockError as excError:
            raise DownloadError(str(excError)) from excError
        replace_with_retry(pthNew, pthTarget)
