"""Parts of the app that not everybody needs, so they are fetched when somebody first uses them.

So far there is one: the player for a video behind the window. Qt has it in a package of its own, which is larger than the
rest of the app together. Only the few files that are needed are taken out of it. They come from the same place as all other
packages, their fingerprint is checked, and they must be of exactly the version of Qt that is running.
"""

from __future__ import annotations

import contextlib
import ctypes
import fnmatch
import importlib
import importlib.util
import logging
import os
import re
import zipfile
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from . import pieces
from .download import DownloadError, download
from .files import open_zip, remove_tree
from .layout import MAC, WINDOWS
from .tasks import Task

logApp = logging.getLogger(__name__)
READY = "ready.txt"
LARGEST = 400 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Extra:
    """One part: what it is called, which package it is in, and what is taken out of that."""

    strId: str
    strName: str
    # What can be imported when it is there.
    strModule: str
    # The package it extends. Everything that is fetched must have its version.
    strBeside: str
    # Packages, and the files that are taken out of each.
    dicFiles: dict[str, tuple[str, ...]]


VIDEO = Extra(
    "video-player",
    "Video player",
    "PySide6.QtMultimedia",
    "PySide6-Essentials",
    {"PySide6-Addons": (
        # Windows
        "PySide6/QtMultimedia.pyd", "PySide6/Qt6Multimedia.dll", "PySide6/av*-*.dll", "PySide6/sw*-*.dll",
        "PySide6/plugins/multimedia/*.dll",
        # Linux
        "PySide6/QtMultimedia.abi3.so", "PySide6/Qt/lib/libQt6Multimedia.so.6", "PySide6/Qt/lib/libQt6FFmpegStub-*",
        "PySide6/Qt/lib/libav*.so.[0-9]*", "PySide6/Qt/lib/libsw*.so.[0-9]*", "PySide6/Qt/plugins/multimedia/*.so",
        # Mac
        "PySide6/Qt/lib/QtMultimedia.framework/Versions/A/*", "PySide6/Qt/lib/lib*.dylib", "PySide6/Qt/plugins/multimedia/*.dylib",
    )},
)  # fmt: skip
# On Linux the player also wants parts of Qt that are left out of the finished program, because nothing else uses them.
QUICK = tuple(
    f"PySide6/Qt/lib/libQt6{strPart}.so.6"
    for strPart in ("Quick", "Qml", "QmlModels", "QmlMeta", "QmlWorkerScript", "OpenGL", "Concurrent")
)


def _version(objExtra: Extra) -> str:
    """The version it needs: the one of the package it extends."""
    with contextlib.suppress(metadata.PackageNotFoundError):
        return metadata.version(objExtra.strBeside)
    return ""


def _folder(objExtra: Extra, pthTools: Path) -> Path:
    """Where the part for the version of now is."""
    return pthTools / "extras" / f"{objExtra.strId}-{_version(objExtra)}"


def _can_import(objExtra: Extra) -> bool:
    """Says if Python finds it already."""
    with contextlib.suppress(ImportError, ValueError):
        return importlib.util.find_spec(objExtra.strModule) is not None
    return False


def problem(objExtra: Extra) -> str:
    """Tries it. Gives nothing when it works, or what the computer lacks: some Linux systems come without a sound library."""
    try:
        importlib.import_module(objExtra.strModule)
    except ImportError as excError:
        mchLibrary = re.match(r"(lib[\w.+-]+\.so[\d.]*):", str(excError))
        return f"{mchLibrary[1]} is missing" if mchLibrary else str(excError)
    return ""


def wanted_before(objExtra: Extra, pthTools: Path) -> bool:
    """Says if it was fetched for an older version. Then the user has agreed to it already."""
    return any((pthTools / "extras").glob(f"{objExtra.strId}-*/{READY}"))


def use(objExtra: Extra, pthTools: Path) -> bool:
    """Makes a part that was fetched ready to be imported. Says if it is there."""
    if _can_import(objExtra):
        return True
    pthFolder = _folder(objExtra, pthTools)
    if not (pthFolder / READY).is_file():
        return False
    strTop = objExtra.strModule.partition(".")[0]
    objTop, pthPart = importlib.import_module(strTop), pthFolder / strTop
    if WINDOWS:
        _load_libraries(Path(objTop.__path__[0]), pthPart)
    else:
        _link_libraries(Path(objTop.__path__[0]), pthPart)
    objTop.__path__.append(str(pthPart))
    importlib.invalidate_caches()
    if objExtra is VIDEO:
        from PySide6.QtCore import QCoreApplication

        QCoreApplication.addLibraryPath(str(pthPart / ("plugins" if WINDOWS else "Qt/plugins")))
    return _can_import(objExtra)


def _load_libraries(pthMain: Path, pthPart: Path) -> None:
    """Windows takes a library that is loaded already, so all are loaded here. The order is who needs whom.

    One of them needs a part of Qt that the app itself does not use, so Windows is told where the rest of Qt is.
    """
    os.add_dll_directory(str(pthMain))
    for strPattern in ("avutil-*.dll", "swresample-*.dll", "swscale-*.dll", "avcodec-*.dll", "avformat-*.dll", "Qt6*.dll"):
        for pthLibrary in pthPart.glob(strPattern):
            try:
                ctypes.WinDLL(str(pthLibrary))
            except OSError as excError:
                logApp.warning("%s does not load: %s", pthLibrary.name, excError)


def _link_libraries(pthMain: Path, pthPart: Path) -> None:
    """On Linux and a Mac the part looks for the rest of Qt beside itself, so links lead there.

    The app may be in another place since the last start: an AppImage always is.
    """
    for pthLibrary in (pthMain / "Qt" / "lib").iterdir():
        pthLink = pthPart / "Qt" / "lib" / pthLibrary.name
        if pthLink.is_symlink() and pthLink.readlink() != pthLibrary:
            pthLink.unlink()
        if not pthLink.exists():
            pthLink.symlink_to(pthLibrary)


def _to_fetch(objExtra: Extra) -> dict[str, tuple[str, ...]]:
    """The packages for this computer, and what is needed from each."""
    if WINDOWS or MAC or objExtra is not VIDEO:
        return objExtra.dicFiles
    pthQt = Path(importlib.import_module("PySide6").__path__[0]).parent
    tupMissing = tuple(strFile for strFile in QUICK if not (pthQt / strFile).exists())
    return {**objExtra.dicFiles, objExtra.strBeside: tupMissing} if tupMissing else objExtra.dicFiles


def get(objExtra: Extra, pthTools: Path, objTask: Task) -> None:
    """Fetches a part, checks it, and takes out what is needed."""
    strVersion, pthFolder = _version(objExtra), _folder(objExtra, pthTools)
    if not strVersion:
        raise DownloadError("This copy of the app was set up by hand, so its packages are updated by hand too.")
    pthFolder.parent.mkdir(parents=True, exist_ok=True)
    remove_tree(pthFolder)
    for strPackage, tupFiles in _to_fetch(objExtra).items():
        objTask.update("Looking for the right version")
        strUrl, strPrint = pieces.file_of(strPackage, strVersion)
        objTask.check()
        pthWheel = pthFolder.parent / f"{objExtra.strId}.whl"
        try:
            download(strUrl, pthWheel, objTask, strSha256=strPrint, intLimit=LARGEST, strName=objExtra.strName)
            objTask.update("Unpacking")
            _take_out(pthWheel, pthFolder, tupFiles)
        finally:
            pthWheel.unlink(missing_ok=True)
    # Only now everything is there. Without this file the folder counts for nothing.
    (pthFolder / READY).write_text("", encoding="utf-8")
    for pthOld in pthFolder.parent.glob(f"{objExtra.strId}-*"):
        if pthOld != pthFolder:
            # Windows keeps files that are in use. They go the next time.
            with contextlib.suppress(OSError):
                remove_tree(pthOld)


def _take_out(pthWheel: Path, pthFolder: Path, tupFiles: tuple[str, ...]) -> None:
    """Unpacks only the files that are needed."""
    try:
        with open_zip(pthWheel) as filArchive:
            lstNames = [
                strName
                for strName in filArchive.namelist()
                if ".." not in strName.split("/")
                and any(fnmatch.fnmatchcase(strName, strPattern) for strPattern in tupFiles)
                # Libraries are in there under up to three names. The long one, with the full version, is asked for by nobody.
                and re.search(r"\d+\.\d+\.\d+(\.dylib)?$", strName) is None
            ]
            for strName in lstNames:
                pthFile = Path(filArchive.extract(strName, pthFolder))
                if not WINDOWS:
                    pthFile.chmod(0o755)
    except (OSError, zipfile.BadZipFile, RuntimeError) as excError:
        remove_tree(pthFolder)
        raise DownloadError(f"The part could not be unpacked: {excError}") from excError
    if not lstNames:
        raise DownloadError("The package does not hold what is needed.")
