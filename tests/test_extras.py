"""Parts that are fetched when somebody first needs them: here the player for a video behind the window."""

from __future__ import annotations

import importlib.util
import time
import zipfile
from pathlib import Path

import pytest

from xkpal.core import extras, pieces
from xkpal.core.download import DownloadError
from xkpal.core.extras import VIDEO
from xkpal.core.files import fingerprint
from xkpal.core.layout import MAC, WINDOWS
from xkpal.core.tasks import Task

VIDEOS = Path(__file__).parent / "videos"
IN_WHEEL = (
    "PySide6/QtMultimedia.abi3.so",
    "PySide6/Qt/lib/libavcodec.so",
    "PySide6/Qt/lib/libavcodec.so.63",
    "PySide6/Qt/lib/libavcodec.so.63.1.102",
    "PySide6/Qt/lib/libavutil.61.dylib",
    "PySide6/Qt/lib/libavutil.61.1.102.dylib",
    "PySide6/Qt/lib/libQt6Charts.so.6",
    "PySide6/avcodec-63.dll",
    "PySide6/Qt3DCore.pyd",
    "PySide6/../outside.dll",
)


@pytest.fixture
def pthWheel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A package as it is on pypi.org, with much more in it than is needed. Nothing is really downloaded."""
    pthFile = tmp_path / "from" / "addons.whl"
    pthFile.parent.mkdir()
    with zipfile.ZipFile(pthFile, "w") as filArchive:
        for strName in IN_WHEEL:
            filArchive.writestr(strName, strName)

    def bring(strUrl: str, pthTarget: Path, _objTask: Task, *, strSha256: str, **_varMore: object) -> Path:
        """Puts the package where it was asked for, and checks it like the real one does."""
        assert strUrl == "https://files.pythonhosted.org/addons.whl"
        if strSha256 != fingerprint(pthFile):
            raise DownloadError("The download is damaged.")
        pthTarget.write_bytes(pthFile.read_bytes())
        return pthTarget

    monkeypatch.setattr(extras, "download", bring)
    monkeypatch.setattr(
        pieces, "file_of", lambda *_varWhat: ("https://files.pythonhosted.org/addons.whl", fingerprint(pthFile))
    )
    monkeypatch.setattr(extras, "_to_fetch", lambda objExtra: objExtra.dicFiles)
    return pthFile


def test_only_what_is_needed_is_taken_out(pthWheel: Path, tmp_path: Path) -> None:
    """The rest of the package, the names nobody asks for and a path that leads outside all stay behind."""
    pthTools = tmp_path / "tools"
    pthOld = pthTools / "extras" / "video-player-1.0"
    pthOld.mkdir(parents=True)
    assert not extras.wanted_before(VIDEO, pthTools)
    (pthOld / extras.READY).write_text("")
    assert extras.wanted_before(VIDEO, pthTools)
    extras.get(VIDEO, pthTools, Task("Video player"))
    pthNew = extras._folder(VIDEO, pthTools)
    assert {pthFile.relative_to(pthNew).as_posix() for pthFile in pthNew.rglob("*") if pthFile.is_file()} == {
        "PySide6/QtMultimedia.abi3.so",
        "PySide6/Qt/lib/libavcodec.so.63",
        "PySide6/Qt/lib/libavutil.61.dylib",
        "PySide6/avcodec-63.dll",
        extras.READY,
    }
    # The one for an older Qt is gone, and so is the download.
    assert list(pthNew.parent.iterdir()) == [pthNew]


def test_a_wrong_or_broken_package_is_not_used(pthWheel: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing is left that looks as if it were there."""
    pthTools = tmp_path / "tools"
    monkeypatch.setattr(pieces, "file_of", lambda *_varWhat: ("https://files.pythonhosted.org/addons.whl", "0" * 64))
    with pytest.raises(DownloadError, match="damaged"):
        extras.get(VIDEO, pthTools, Task("Video player"))
    pthWheel.write_bytes(b"not a package")
    monkeypatch.setattr(
        pieces, "file_of", lambda *_varWhat: ("https://files.pythonhosted.org/addons.whl", fingerprint(pthWheel))
    )
    with pytest.raises(DownloadError, match="could not be unpacked"):
        extras.get(VIDEO, pthTools, Task("Video player"))
    assert not extras.wanted_before(VIDEO, pthTools)
    assert not list((pthTools / "extras").glob("*.whl"))


def test_links_lead_to_the_app_even_after_it_moved(tmp_path: Path) -> None:
    """An AppImage is in another place at each start."""
    if WINDOWS:
        pytest.skip("Windows needs no links.")
    pthPart = tmp_path / "part"
    (pthPart / "Qt" / "lib").mkdir(parents=True)
    (pthPart / "Qt" / "lib" / "libavutil.so.61").write_text("own")
    for strPlace in ("first", "second"):
        pthLib = tmp_path / strPlace / "Qt" / "lib"
        pthLib.mkdir(parents=True)
        (pthLib / "libQt6Core.so.6").write_text(strPlace)
        extras._link_libraries(tmp_path / strPlace, pthPart)
        assert (pthPart / "Qt" / "lib" / "libQt6Core.so.6").read_text() == strPlace
    assert (pthPart / "Qt" / "lib" / "libavutil.so.61").read_text() == "own"


def test_linux_gets_the_parts_the_finished_program_leaves_out(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """They are only fetched where they are missing."""
    import PySide6

    monkeypatch.setattr(PySide6, "__path__", [str(tmp_path / "PySide6")])
    dicFetch = extras._to_fetch(VIDEO)
    assert ("PySide6-Essentials" in dicFetch) == (not WINDOWS and not MAC)
    for strFile in extras.QUICK:
        pthFile = tmp_path / strFile
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        pthFile.write_text("")
    assert list(extras._to_fetch(VIDEO)) == ["PySide6-Addons"]


def test_the_window_asks_before_it_fetches_the_player(window, monkeypatch, tmp_path) -> None:
    """No is no. Yes fetches it and then goes on. The button waits as long as it takes."""
    from xkpal.ui.look import player

    lstDone, lstAsked, setThere = [], [], set()
    objPlayer = window.objPlayer
    monkeypatch.setattr(player.extras, "use", lambda *_varWhat: bool(setThere))
    monkeypatch.setattr(player.extras, "get", lambda *_varWhat: setThere.add("player"))
    monkeypatch.setattr(player.extras, "problem", lambda _objWhat: "")

    def answer(blnYes: bool):
        """Somebody who always says the same."""
        return lambda *varWords, **_varMore: lstAsked.append(varWords[1]) or blnYes

    monkeypatch.setattr(player.Ask, "sure", answer(False))
    objPlayer.offer(lambda: lstDone.append("no"))
    assert not lstDone and lstAsked == ["Get the video player?"]
    monkeypatch.setattr(player.Ask, "sure", answer(True))
    lstWorking = []
    objPlayer.sigWorking.connect(lstWorking.append)
    objPlayer.offer(lambda: lstDone.append("yes"))
    assert objPlayer.blnWorking
    dblEnd = time.monotonic() + 10
    while not lstDone and time.monotonic() < dblEnd:
        _spin()
    assert lstDone == ["yes"] and lstWorking == [True, False]
    objPlayer.offer(lambda: lstDone.append("again"))
    assert lstDone == ["yes", "again"] and len(lstAsked) == 2


def _spin() -> None:
    """Lets the window work for a moment."""
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    time.sleep(0.01)


@pytest.mark.skipif(importlib.util.find_spec("PySide6.QtMultimedia") is None, reason="The player is not here.")
@pytest.mark.parametrize("strName", ["small.mp4", "small.webm"])
def test_a_video_plays(window, strName: str) -> None:
    """Where the player is there, frames arrive."""
    from xkpal.ui.scenery import media

    objFilm = media.load(VIDEOS / strName)
    objFilm.play(True)
    dblEnd = time.monotonic() + 10
    while objFilm.pixFrame.isNull() and not objFilm.strTrouble and time.monotonic() < dblEnd:
        _spin()
    assert not objFilm.strTrouble and objFilm.pixFrame.width() == 96
    objFilm.end()
