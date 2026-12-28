"""Paints a picture again, in a small program of its own that has little memory and little time.

Reading a picture is where harmful ones do their work. If one does, it is in a program that knows no passwords, holds
nothing of the app and is over a moment later. What comes back is new: the same dots, and nothing else from the file.
"""

from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import sys
from pathlib import Path

from ..paths import helper_command
from . import AirlockError, pictures

logApp = logging.getLogger(__name__)

FLAG = "--redraw"
SECONDS = 60
MOST_MEMORY = 1536 * 1024 * 1024
_DONE, _DAMAGED, _MISSING = 0, 3, 4
_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".webp": "WEBP"}


def can(strEnding: str) -> bool:
    """Says if pictures of this kind can be painted again."""
    return strEnding in _FORMATS


def redraw(pthFrom: Path, pthTo: Path) -> bool:
    """Paints a picture again. False when this computer has nothing to do that with. A damaged one is refused."""
    try:
        objDone = subprocess.run(
            helper_command(FLAG, str(pthFrom), str(pthTo)),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=SECONDS,
            check=False,
            env=_surroundings(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as excError:
        raise AirlockError("This picture took too long to check, so it was not added.") from excError
    except OSError:
        logApp.warning("The helper that checks pictures did not start", exc_info=True)
        return False
    if objDone.returncode == _DONE and pthTo.is_file():
        return True
    pthTo.unlink(missing_ok=True)
    if objDone.returncode == _MISSING:
        return False
    logApp.warning("A picture was refused: %s", objDone.stderr[-600:].decode("utf-8", "replace").strip())
    raise AirlockError(pictures.DAMAGED)


def _surroundings() -> dict[str, str]:
    """What the helper is told about this computer. Keys and tokens some people keep there are left out."""
    tupNeeded = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "LANG", "PYTHONPATH", "PYTHONHOME")
    dicKept = {strName: strValue for strName, strValue in os.environ.items() if strName.upper() in tupNeeded}
    return dicKept | {"LD_LIBRARY_PATH": strOwn} if (strOwn := os.environ.get("LD_LIBRARY_PATH")) else dicKept


# In the helper


def work(strFrom: str, strTo: str) -> int:
    """What the helper does. Its answer is a number, because nobody reads what it says."""
    try:
        from PySide6.QtCore import QCoreApplication, Qt
        from PySide6.QtGui import QColorSpace, QImage, QImageReader, QImageWriter
    except ImportError:
        return _MISSING
    _hold_back()
    objApp = QCoreApplication([])
    pthTo = Path(strTo)
    QImageReader.setAllocationLimit(512)
    objReader = QImageReader(strFrom)
    # The kind was decided by the first bytes. Nothing else is tried.
    objReader.setAutoDetectImageFormat(False)
    objReader.setFormat(_FORMATS[pthTo.suffix].lower().encode())
    objReader.setAutoTransform(True)
    if not objReader.supportsAnimation() and not objReader.canRead():
        return _DAMAGED if QImageReader.supportedImageFormats().count(_FORMATS[pthTo.suffix].lower().encode()) else _MISSING
    imgPicture = objReader.read()
    if imgPicture.isNull():
        print(objReader.errorString(), file=sys.stderr)
        return _DAMAGED
    objSpace = QColorSpace(QColorSpace.NamedColorSpace.SRgb)
    if imgPicture.colorSpace().isValid() and imgPicture.colorSpace() != objSpace:
        imgPicture.convertToColorSpace(objSpace)
    blnThrough = imgPicture.hasAlphaChannel() and pthTo.suffix != ".jpg"
    enmDots = QImage.Format.Format_RGBA8888 if blnThrough else QImage.Format.Format_RGB888
    # Copied dot by dot into a new picture, so the notes that hang on the old one stay behind.
    imgNew = QImage(imgPicture.size(), enmDots)
    imgOld = imgPicture.convertToFormat(enmDots, Qt.ImageConversionFlag.AutoColor)
    imgNew.bits()[:] = imgOld.constBits()
    objWriter = QImageWriter(strTo, _FORMATS[pthTo.suffix].encode())
    objWriter.setQuality({".jpg": 93, ".webp": 93}.get(pthTo.suffix, -1))
    blnGood = objWriter.write(imgNew)
    del objApp
    return _DONE if blnGood else _DAMAGED


def _hold_back() -> None:
    """Takes away what the helper does not need. Windows and Mac only have the limits of the picture reader itself."""
    if sys.platform != "linux":
        return
    import resource

    for intWhat, intMost in (
        (resource.RLIMIT_DATA, MOST_MEMORY),
        (resource.RLIMIT_CPU, SECONDS),
        (resource.RLIMIT_FSIZE, 512 * 1024 * 1024),
        (resource.RLIMIT_CORE, 0),
    ):
        with contextlib.suppress(OSError, ValueError):
            resource.setrlimit(intWhat, (intMost, intMost))
