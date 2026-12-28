"""Files from outside: what is let in, what is taken out of them, and what is refused."""

from __future__ import annotations

import json
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QByteArray
from PySide6.QtGui import QColor, QImage

from xkpal.core import skin, themefile
from xkpal.core.airlock import AirlockError, films, gate, kinds, parcels, pictures
from xkpal.core.themefile import ThemeError

SECRET = b"N 44.27 W 88.27"


def picture(strFormat: str = "PNG", intWide: int = 40, intHigh: int = 20) -> bytes:
    """A small picture that is red on the left and blue on the right."""
    imgOne = QImage(intWide, intHigh, QImage.Format.Format_RGB888)
    imgOne.fill(QColor("#C02020"))
    for intX in range(intWide // 2, intWide):
        for intY in range(intHigh):
            imgOne.setPixelColor(intX, intY, QColor("#2030C0"))
    bytAll = QByteArray()
    objBuffer = QBuffer(bytAll)
    objBuffer.open(QBuffer.OpenModeFlag.WriteOnly)
    assert imgOne.save(objBuffer, strFormat)
    return bytes(bytAll.data())


def part(bytName: bytes, bytBody: bytes) -> bytes:
    """One part of a PNG picture."""
    return struct.pack(">I", len(bytBody)) + bytName + bytBody + struct.pack(">I", zlib.crc32(bytName + bytBody))


def with_notes(bytPlain: bytes, strEnding: str) -> bytes:
    """The same picture with a note about the place, and with a program behind its end."""
    if strEnding == ".png":
        bytPlain = bytPlain[:33] + part(b"tEXt", b"Comment\0" + SECRET) + bytPlain[33:]
    elif strEnding == ".jpg":
        bytTurned = b"Exif\0\0MM\0*\0\0\0\x08\0\x01" + struct.pack(">HHIHH", 0x0112, 3, 1, 6, 0) + b"\0\0\0\0" + SECRET
        bytPlain = bytPlain[:2] + b"\xff\xe1" + struct.pack(">H", len(bytTurned) + 2) + bytTurned + bytPlain[2:]
    else:
        bytPlain = bytPlain + b"XMP " + struct.pack("<I", len(SECRET) + 1) + SECRET + b"\0\0"
        bytPlain = b"RIFF" + struct.pack("<I", len(bytPlain) - 8) + bytPlain[8:]
    return bytPlain + b"<script>" + SECRET


@pytest.mark.parametrize(("strFormat", "strEnding"), [("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp")])
@pytest.mark.parametrize("blnRedraw", [True, False])
def test_only_the_picture_gets_through(tmp_path: Path, strFormat: str, strEnding: str, blnRedraw: bool) -> None:
    pthFile = tmp_path / "in"
    pthFile.write_bytes(with_notes(picture(strFormat), strEnding))
    objChecked = gate.picture_or_film(pthFile, blnRedraw=blnRedraw)
    assert objChecked.strEnding == strEnding
    assert objChecked.lstDone == ["Hidden details removed", *(["Picture redrawn"] if blnRedraw else [])]
    bytAfter = pthFile.read_bytes()
    assert SECRET not in bytAfter
    assert b"<script>" not in bytAfter
    imgAfter = QImage.fromData(bytAfter)
    assert imgAfter.pixelColor(2, 2).red() > 150 or strEnding == ".jpg"
    if strEnding == ".jpg" and blnRedraw:
        # The camera was held on its side. The new picture is upright without a note that says so.
        assert (imgAfter.width(), imgAfter.height()) == (20, 40)
    assert [pthOne.name for pthOne in tmp_path.iterdir()] == ["in"]


def gif(intPictures: int) -> bytes:
    """A GIF picture of one dot that changes, with a comment."""
    bytHead = b"GIF89a" + struct.pack("<HH", 1, 1) + b"\x80\0\0" + b"\0\0\0\xff\xff\xff"
    bytLoop = b"!\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"
    bytOne = b"!\xf9\x04\0\x0a\0\0\0" + b"," + struct.pack("<HHHH", 0, 0, 1, 1) + b"\0" + b"\x02\x02D\x01\0"
    return bytHead + bytLoop + b"!\xfe" + bytes([len(SECRET)]) + SECRET + b"\0" + bytOne * intPictures + b";" + SECRET


def test_a_moving_picture_still_moves() -> None:
    bytClean = pictures.clean(gif(3), ".gif")
    assert SECRET not in bytClean
    assert b"NETSCAPE2.0" in bytClean
    assert pictures.moves(bytClean, ".gif")
    assert not pictures.moves(pictures.clean(gif(1), ".gif"), ".gif")


@pytest.mark.parametrize(
    "bytData",
    [
        picture()[:-20],
        picture()[:40] + b"\0" + picture()[41:],
        b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 60000, 60000, 8, 2, 0, 0, 0)) + part(b"IEND", b""),
        b"\xff\xd8\xff\xe0\0\x10JFIF",
        b"GIF89a\x01\0\x01\0\0\0\0?",
        b"RIFF\xff\xff\xff\0WEBPVP8 ",
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"MZ\x90\0" + b"\0" * 60,
        b"\0\0\0\x18ftypheic\0\0\0\0",
        b"",
    ],
)
def test_what_is_no_whole_picture_is_refused(tmp_path: Path, bytData: bytes) -> None:
    pthFile = tmp_path / "in"
    pthFile.write_bytes(bytData)
    with pytest.raises(AirlockError):
        gate.picture_or_film(pthFile)


def test_a_picture_that_looks_whole_but_is_not_is_refused_by_the_helper(tmp_path: Path) -> None:
    bytHead = b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 40, 40, 8, 2, 0, 0, 0))
    (tmp_path / "in").write_bytes(bytHead + part(b"IDAT", b"nothing that can be unpacked") + part(b"IEND", b""))
    with pytest.raises(AirlockError, match="damaged"):
        gate.picture_or_film(tmp_path / "in")


# Videos


def box(bytName: bytes, *lstInside: bytes) -> bytes:
    """One box of an MP4 video."""
    bytBody = b"".join(lstInside)
    return struct.pack(">I", len(bytBody) + 8) + bytName + bytBody


def track(bytKind: bytes, bytWhere: bytes = b"\0\0\0\x01") -> bytes:
    """A track, with the place its pictures are in."""
    bytPlaces = box(b"dref", b"\0\0\0\0\0\0\0\x01", box(b"url ", bytWhere))
    bytHandler = box(b"hdlr", b"\0" * 8 + bytKind + b"\0" * 12)
    return box(b"trak", box(b"mdia", bytHandler, box(b"minf", box(b"dinf", bytPlaces))))


def film(*lstInside: bytes) -> bytes:
    """An MP4 video with this index."""
    return box(b"ftyp", b"isom\0\0\0\0") + box(b"moov", *lstInside) + box(b"mdat", b"dots" * 10)


def test_a_video_loses_the_place_it_was_filmed_at(tmp_path: Path) -> None:
    pthFile = tmp_path / "in"
    bytBefore = film(track(b"vide"), box(b"udta", box(b"\xa9xyz", SECRET)), track(b"meta", b"\0\0\0\x01" + SECRET))
    pthFile.write_bytes(bytBefore)
    assert gate.picture_or_film(pthFile).lstDone == ["Hidden details removed"]
    bytAfter = pthFile.read_bytes()
    assert SECRET not in bytAfter
    # Nothing moved, because the index says where each picture begins.
    assert len(bytAfter) == len(bytBefore)
    assert bytAfter.index(b"dots") == bytBefore.index(b"dots")
    assert bytAfter.count(b"trak") == 1


@pytest.mark.parametrize(
    "bytData",
    [
        film(track(b"vide", b"\0\0\0\0http://203.0.113.9/more.mp4\0")),
        film(track(b"vide"), box(b"rmra", b"")),
        film(),
        film(track(b"vide"))[:-3],
        box(b"ftyp", b"isom") + box(b"evil", b""),
        b"\0\0\0\x08ftyp" + b"\0\0\0\x09moov" * 3,
    ],
)
def test_a_video_that_loads_something_or_is_broken_is_refused(tmp_path: Path, bytData: bytes) -> None:
    (tmp_path / "in").write_bytes(bytData)
    with pytest.raises(AirlockError):
        films.clean(tmp_path / "in", ".mp4")


def ebml(strName: str, *lstInside: bytes) -> bytes:
    """One part of a WebM video."""
    bytBody = b"".join(lstInside)
    return bytes.fromhex(strName) + (1 << 28 | len(bytBody)).to_bytes(4) + bytBody


def webm(*lstInside: bytes) -> bytes:
    """A WebM video with a track, and these parts."""
    return ebml("1A45DFA3", ebml("4282", b"webm")) + ebml("18538067", ebml("1654AE6B", b""), *lstInside)


def test_a_webm_video_loses_its_notes_and_cannot_carry_files(tmp_path: Path) -> None:
    pthFile = tmp_path / "in"
    bytBefore = webm(ebml("1549A966", ebml("7BA9", SECRET)), ebml("1254C367", SECRET * 20), ebml("1F43B675", b"dots"))
    pthFile.write_bytes(bytBefore)
    assert kinds.of_file(pthFile) == ".webm"
    assert films.clean(pthFile, ".webm")
    assert SECRET not in pthFile.read_bytes()
    assert pthFile.stat().st_size == len(bytBefore)
    # The empty room is still readable, so a second look finds nothing to do.
    assert not films.clean(pthFile, ".webm")
    pthFile.write_bytes(webm(ebml("1941A469", b"program")))
    with pytest.raises(AirlockError, match="packed inside"):
        films.clean(pthFile, ".webm")


# Packed files


def packed(pthFile: Path, dicInside: dict[str, bytes], intHow: int = zipfile.ZIP_DEFLATED) -> Path:
    """A packed file with these files in it."""
    with zipfile.ZipFile(pthFile, "w", intHow) as filAll:
        for strName, bytOne in dicInside.items():
            filAll.writestr(strName, bytOne)
    return pthFile


@pytest.mark.parametrize(
    "strName",
    [
        "../x.txt",
        "/x.txt",
        "a/../x.txt",
        "C:/x.txt",
        "a\\x.txt",
        "con.txt",
        "a./x.txt",
        "x.txt ",
        "a//x.txt",
        "x\u202egpj.txt",
    ],
)
def test_a_name_that_leads_elsewhere_is_refused(tmp_path: Path, strName: str) -> None:
    pthFile = packed(tmp_path / "x.zip", {"theme.json": b"{}"})
    pthFile.write_bytes(pthFile.read_bytes())
    with zipfile.ZipFile(pthFile, "a") as filAll:
        objOne = zipfile.ZipInfo("placeholder")
        objOne.filename = strName
        filAll.writestr(objOne, b"x")
    with zipfile.ZipFile(pthFile) as filAll, pytest.raises(AirlockError):
        parcels.contents(filAll, parcels.Limits(10, 1000), lambda _strName: True)


def test_links_doubles_and_bombs_are_refused(tmp_path: Path) -> None:
    objLimits = parcels.Limits(10, 100 * 1024 * 1024)
    pthLink = tmp_path / "link.zip"
    with zipfile.ZipFile(pthLink, "w") as filAll:
        objOne = zipfile.ZipInfo("theme.json")
        objOne.external_attr = 0o120777 << 16
        filAll.writestr(objOne, "/etc/passwd")
    lstBad = [
        pthLink,
        packed(tmp_path / "double.zip", {"Theme.json": b"1", "theme.JSON": b"2"}),
        packed(tmp_path / "bomb.zip", {"theme.json": bytes(20 * 1024 * 1024)}),
        packed(tmp_path / "many.zip", {f"{intOne}.txt": b"" for intOne in range(11)}),
    ]
    for pthBad in lstBad:
        with zipfile.ZipFile(pthBad) as filAll, pytest.raises(AirlockError):
            parcels.contents(filAll, objLimits, lambda _strName: True)


# Words


@pytest.mark.parametrize("bytData", [b"[" * 50000, b"[" * 40 + b"]" * 40, b'{"a": Infinity}', b"\xff", b" " * 2000])
def test_words_that_cannot_be_read_are_refused(bytData: bytes) -> None:
    with pytest.raises(AirlockError):
        gate.words(bytData, 60000 if bytData[:1] == b"[" else 1000)


def test_a_theme_can_only_name_its_own_background() -> None:
    for strFile in ("/etc/passwd", "../background.png", "https://203.0.113.9/x.png", "background.svg", "background.exe"):
        with pytest.raises(ThemeError):
            themefile.parse(json.dumps({"background": {"file": strFile}}).encode(), "x")
    assert "background.kind" in skin.BY_KEY
