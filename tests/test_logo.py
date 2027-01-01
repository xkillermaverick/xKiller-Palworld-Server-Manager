"""The logo: from the website, from the app, or painted, but never an empty spot."""

import hashlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from xkpal.core import desktop, webpicture
from xkpal.core import logo as store
from xkpal.core.download import DownloadError
from xkpal.core.paths import AppPaths, asset
from xkpal.ui import logo


@pytest.fixture(autouse=True)
def app():
    """Pictures need a running Qt. Every test starts with the built-in logo."""
    objApp = QApplication.instance() or QApplication([])
    yield objApp
    logo._pthSaved = None
    logo._drawn.cache_clear()


def picture(pthFile, intSize=128, strSecond="#00FF00"):
    """Saves a picture with two colors, and gives its bytes."""
    imgPicture = QImage(intSize, intSize, QImage.Format.Format_ARGB32)
    imgPicture.fill(QColor("#112233"))
    for intLeft in range(intSize // 2):
        for intTop in range(intSize):
            imgPicture.setPixelColor(intLeft, intTop, QColor(strSecond))
    assert imgPicture.save(str(pthFile), "PNG")
    return pthFile.read_bytes()


def green(intSize=64):
    """Says if the logo now in use is the green one of these tests."""
    return logo.picture(intSize).toImage().pixelColor(4, intSize // 2).green() > 200


@pytest.mark.parametrize("size", logo.SIZES)
def test_no_size_is_empty(size):
    assert not logo.empty(logo.icon().pixmap(size, size).toImage())
    assert not logo.empty(logo.picture(size, 1.5).toImage())


@pytest.mark.parametrize("size", logo.SIZES)
def test_our_own_logo_is_a_blue_arrow_and_a_red_letter(size):
    imgLogo = logo.painted(size)
    lstLeft, lstRight = (
        [imgLogo.pixelColor(intLeft, intTop) for intLeft in lstAcross for intTop in range(size)]
        for lstAcross in (range(size * 2 // 5), range(size // 2, size))
    )
    assert any(clrDot.blue() > 200 > 120 > clrDot.red() for clrDot in lstLeft)
    assert any(clrDot.red() > 200 > 130 > clrDot.blue() for clrDot in lstRight)
    assert imgLogo.pixelColor(0, 0).alpha() < 128


@pytest.mark.parametrize(
    "name", ["src/xkpal/assets/images/mark.png", "src/xkpal/assets/images/app.ico", "packaging/app.png"]
)
def test_the_files_show_the_same_logo(name):
    """The website, the setup and the packages take the logo from files."""
    imgFile = QImage(str(Path(__file__).parents[1] / name)).convertToFormat(QImage.Format.Format_ARGB32)
    imgOwn = logo.painted(imgFile.width())
    for dblAt in (0.1, 0.4, 0.5, 0.75):
        intAt = round(imgFile.width() * dblAt)
        clrFile, clrOwn = imgFile.pixelColor(intAt, imgFile.width() // 2), imgOwn.pixelColor(intAt, imgFile.width() // 2)
        assert all(abs(intFile - intOwn) < 8 for intFile, intOwn in zip(clrFile.getRgb(), clrOwn.getRgb(), strict=True))


def test_saved_logo_is_used(tmp_path):
    picture(tmp_path / store.NAME)
    assert not green()
    logo.use(tmp_path)
    assert green()


@pytest.mark.parametrize("kind", ["half", "blank", "text", "tiny"])
def test_bad_saved_logo_is_not_used(tmp_path, kind):
    pthLogo = tmp_path / store.NAME
    bytGood = picture(pthLogo, 8 if kind == "tiny" else 128, "#112233" if kind == "blank" else "#00FF00")
    if kind == "half":
        pthLogo.write_bytes(bytGood[: len(bytGood) // 2])
    elif kind == "text":
        pthLogo.write_text("<html>Not found</html>")
    logo.use(tmp_path)
    assert logo._pthSaved is None and not logo.empty(logo.picture(32).toImage())


def engine(pthRoot):
    """All that is needed to keep a logo."""
    return SimpleNamespace(objPaths=SimpleNamespace(pthRoot=pthRoot), fncCheckOwn=None)


def offered(objPatch, bytData):
    """Lets the website offer this picture. Gives its answer and the addresses that were asked."""
    lstAsked = []

    def download(strUrl, pthTarget, _objTask, *, strSha256, intLimit):
        """Stands in for the real download."""
        lstAsked.append(strUrl)
        assert intLimit == webpicture.LARGEST
        if hashlib.sha256(bytData).hexdigest() != strSha256:
            raise DownloadError("wrong checksum")
        pthTarget.write_bytes(bytData)

    objPatch.setattr(webpicture, "download", download)
    return {"sha256": hashlib.sha256(bytData).hexdigest(), "size": len(bytData)}, lstAsked


def test_website_can_change_the_logo(monkeypatch, tmp_path):
    bytData = picture(tmp_path / "source.png")
    dicAnswer, lstAsked = offered(monkeypatch, bytData)
    assert store.refresh(dicAnswer, engine(tmp_path)) is True
    # It was painted again, so the file is another one and the picture the same.
    assert QImage(str(tmp_path / store.NAME)).pixelColor(4, 64) == QColor("#00FF00")
    # The same one again is not downloaded a second time.
    assert store.refresh(dicAnswer, engine(tmp_path)) is False
    assert lstAsked == ["https://xkillerclan.com/api/apps/palworld-manager/logo"]


@pytest.mark.parametrize(
    "offer", ["logo.png", {}, {"sha256": "short"}, {"sha256": None, "url": "https://elsewhere.example"}]
)
def test_an_offer_without_a_checksum_is_refused(monkeypatch, tmp_path, offer):
    _, lstAsked = offered(monkeypatch, b"x")
    assert store.refresh(offer, engine(tmp_path)) is False
    assert not lstAsked


def test_no_logo_on_the_website_brings_back_the_built_in_one(tmp_path):
    picture(tmp_path / store.NAME)
    assert store.refresh(None, engine(tmp_path)) is True
    assert not (tmp_path / store.NAME).exists()
    assert store.refresh(None, engine(tmp_path)) is False


@pytest.mark.parametrize(
    ("size", "fine"), [((16, 16), True), ((512, 512), True), ((15, 15), False), ((513, 513), False), ((64, 65), False)]
)
def test_the_size_of_a_logo(tmp_path, size, fine):
    imgPicture = QImage(*size, QImage.Format.Format_ARGB32)
    imgPicture.fill(QColor("#112233"))
    assert imgPicture.save(str(tmp_path / "logo.png"), "PNG")
    assert webpicture.usable(tmp_path / "logo.png") is fine


def test_a_bad_picture_does_not_replace_the_old_one(monkeypatch, tmp_path):
    bytOld = picture(tmp_path / store.NAME)
    dicAnswer, _ = offered(monkeypatch, b"\x89PNG\r\n\x1a\n and then nothing")
    with pytest.raises(DownloadError):
        store.refresh(dicAnswer, engine(tmp_path))
    assert (tmp_path / store.NAME).read_bytes() == bytOld
    assert sorted(pthFile.name for pthFile in tmp_path.iterdir()) == [store.NAME]


def test_built_in_logo_passes_the_same_check():
    assert webpicture.usable(asset("images", "mark.png"))


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux has these files")
def test_linux_finds_the_logo_of_the_window(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    objPaths = AppPaths(tmp_path / "data", "Hard mode")
    desktop.introduce(objPaths)
    pthEntry = desktop.menu_entry("Hard mode")
    assert pthEntry.name == f"{desktop.DESKTOP_NAME}.Hard-mode.desktop"
    assert f"Icon={tmp_path / 'data' / 'app.png'}" in pthEntry.read_text()
    assert not desktop.in_menu("Hard mode")
    desktop.set_in_menu(True, objPaths)
    assert desktop.in_menu("Hard mode") and not desktop.in_menu("")
    # Opening the app again keeps the choice.
    desktop.introduce(objPaths)
    assert desktop.in_menu("Hard mode")
    desktop.set_in_menu(False, objPaths)
    assert not desktop.in_menu("Hard mode")


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has shortcuts")
def test_windows_shortcut_has_the_logo(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    objPaths = AppPaths(tmp_path / "data")
    objPaths.pthRoot.mkdir()
    assert logo.write_icon(desktop.icon_file(objPaths))
    desktop.set_in_menu(True, objPaths)
    bytLink = desktop.menu_entry("").read_bytes()
    assert str(desktop.icon_file(objPaths)).encode("utf-16-le") in bytLink
    assert desktop.in_menu("")
    desktop.set_in_menu(False, objPaths)
    assert not desktop.in_menu("")
