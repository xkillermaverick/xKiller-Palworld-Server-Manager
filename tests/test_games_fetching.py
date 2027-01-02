"""Getting servers that Steam does not have: pages, lists, files from Steam, and what is opened on the way."""

from __future__ import annotations

import hashlib
import io
import json
import struct
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from xkpal.core.download import DownloadError
from xkpal.core.games import catalog, fetch, opening
from xkpal.core.tasks import Task


def _game(*tupSteps: dict, **dicMore) -> catalog.Game:
    """A game with these steps."""
    dicForm = {"get": list(tupSteps)}
    return catalog.Game({"id": "one", "name": "One", "win": "one.exe", "linux": "one.exe", "form": dicForm, **dicMore})


def _fetcher(objGame: catalog.Game, pthRoot: Path, fncSteam=lambda *_tupAll: None) -> fetch.Fetcher:
    """What gets it."""
    return fetch.Fetcher(objGame, pthRoot, {}, Task("One"), pthRoot.parent / "7-zip", fncSteam)


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """A web of our own: addresses and what is there."""
    dicWeb: dict[str, bytes] = {}

    def load(strUrl: str, pthTarget: Path, _objTask: Task, **_dicMore) -> Path:
        """Puts it where a download would go."""
        dicWeb["asked"] = dicWeb.get("asked", b"") + strUrl.encode() + b"\n"
        pthTarget.write_bytes(dicWeb[strUrl])
        return pthTarget

    monkeypatch.setattr(fetch, "fetch_bytes", lambda strUrl, **_dicMore: dicWeb[strUrl])
    monkeypatch.setattr(fetch, "peek", lambda strUrl: (strUrl, {"etag": hashlib.sha1(dicWeb[strUrl]).hexdigest()}))
    monkeypatch.setattr(fetch, "download", load)
    return dicWeb


def _zip(**dicFiles: str) -> bytes:
    """A .zip with these files."""
    filOut = io.BytesIO()
    with zipfile.ZipFile(filOut, "w") as filZip:
        for strName, strText in dicFiles.items():
            filZip.writestr(strName.replace("__", "/").replace("_", "."), strText)
    return filOut.getvalue()


def test_only_what_is_wanted() -> None:
    """Every file, only some, or all but some."""
    assert fetch._fits("maps/a.pk3", "")
    assert fetch._fits("assets1.pk3", "assets*.pk3|x") and not fetch._fits("other.pk3", "assets*.pk3|x")
    assert not fetch._fits("games/t4/a.exe", "!games/t4/*|b") and fetch._fits("games/t5/a.exe", "!games/t4/*|b")


def test_the_newest_on_a_page_and_a_link_behind_it(web: dict[str, bytes], tmp_path: Path) -> None:
    """The highest version counts, not the first one, and the link itself may stand on a second page."""
    web["https://a.test/all"] = b"one_9.zip one_10.zip one_2.zip"
    web["https://a.test/get?one_10.zip"] = b'<a href="file?one_10.zip&amp;id=7">'
    web["https://a.test/file?one_10.zip&id=7"] = _zip(one_exe="new")
    dicStep = {"do": "page", "from": "https://a.test/all", "what": r"one_\d+\.zip", "v": "newest", "open": 1}
    dicStep |= {"as": "https://a.test/get?{0}", "then": r"file\?one_\d+\.zip&amp;id=\d+"}
    assert _fetcher(_game(dicStep), tmp_path / "one").run()
    assert (tmp_path / "one" / "one.exe").read_text() == "new"


def test_a_list_of_files(web: dict[str, bytes], tmp_path: Path) -> None:
    """Only what is missing, wanted and whole gets in, and nothing gets out of the folder."""
    dicFiles = {"bin/a": b"a", "bin/b": b"b", "games/other": b"c"}
    lstRows = [{"name": strName, "sum": hashlib.sha1(bytIs).hexdigest()} for strName, bytIs in dicFiles.items()]
    web["https://a.test/top"] = b'{"list":"https://a.test/list"}'
    web["https://a.test/list"] = json.dumps(lstRows).encode()
    web.update({f"https://a.test/f/{hashlib.sha1(bytIs).hexdigest()}": bytIs for bytIs in dicFiles.values()})
    dicStep = {"do": "list", "from": "https://a.test/top", "what": '"list":"([^"]+)"', "to": "P", "only": "!games/*"}
    dicStep |= {"then": r'"name": "(?P<name>[^"]+)", "sum": "(?P<sum>\w+)"', "as": "https://a.test/f/{0}"}
    pthRoot = tmp_path / "one"
    (pthRoot / "P" / "bin").mkdir(parents=True)
    (pthRoot / "P" / "bin" / "a").write_bytes(b"a")
    assert _fetcher(_game(dicStep), pthRoot).run()
    assert (pthRoot / "P" / "bin" / "b").read_bytes() == b"b" and not (pthRoot / "P" / "games").exists()
    assert web["asked"].count(b"\n") == 1
    web["https://a.test/list"] = json.dumps([lstRows[0] | {"name": "../../x"}]).encode()
    with pytest.raises(fetch.FetchError):
        _fetcher(_game(dicStep), pthRoot).run()
    web["https://a.test/list"] = json.dumps([{"name": "bin/c", "sum": "00"}]).encode()
    web["https://a.test/f/00"] = b"changed on the way"
    with pytest.raises(fetch.FetchError, match="checksum"):
        _fetcher(_game(dicStep), pthRoot).run()
    assert not (pthRoot / "P" / "bin" / "c").exists()


def test_files_of_the_own_game(tmp_path: Path) -> None:
    """They come from Steam once, only the wanted ones, and never when somebody brought them."""
    lstAsked = []

    def bring(intApp: int, pthTo: Path, blnFree: bool) -> None:
        """Steam."""
        lstAsked.append((intApp, blnFree))
        (pthTo / "data").mkdir(parents=True)
        (pthTo / "data" / "pak0.pk3").write_text("maps")
        (pthTo / "data" / "movie.roq").write_text("film")

    dicStep = {"do": "steam", "from": "22", "to": "base", "name": "pak0.pk3", "sub": "data", "only": "pak*.pk3"}
    objGame, pthRoot = _game(dicStep), tmp_path / "one"
    assert objGame.needs_account
    assert _fetcher(objGame, pthRoot, bring).run() and not _fetcher(objGame, pthRoot, bring).run()
    assert [pthOne.name for pthOne in (pthRoot / "base").iterdir()] == ["pak0.pk3"]
    assert lstAsked == [(22, False)] and not (pthRoot / ".outpost-steam").exists()
    assert not _game(dicStep | {"v": "free"}).needs_account


def test_a_disc_image_is_no_empty_archive(tmp_path: Path) -> None:
    """Python takes a file that begins with nothing for an empty .tar."""
    pthDisc = tmp_path / "a.iso"
    pthDisc.write_bytes(bytes(40_000) + b"CD001")
    with pytest.raises(DownloadError):
        opening.unpack(pthDisc, tmp_path / "out")
    pthTar = tmp_path / "a.tar.gz"
    with tarfile.open(pthTar, "w:gz") as filTar:
        filTar.add(pthDisc, "disc")
    opening.unpack(pthTar, tmp_path / "out")
    assert (tmp_path / "out" / "disc").stat().st_size == 40_005


def test_an_app_image_and_what_an_installer_leaves(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its files begin right behind its small program. A link out of the folder and an installer's own parts go."""
    bytHead = bytearray(64)
    bytHead[:4] = b"\x7fELF"
    struct.pack_into("<Q", bytHead, 40, 100)
    struct.pack_into("<HH", bytHead, 58, 64, 2)
    pthApp = tmp_path / "a.AppImage"
    pthApp.write_bytes(bytes(bytHead) + bytes(100 + 2 * 64 - 64) + b"hsqs and so on")
    lstSeen = []

    def run(_objSelf, strDo: str, *tupWords: str, pthTo: Path) -> None:
        """In place of 7-Zip."""
        lstSeen.append((strDo, Path(tupWords[-1]).read_bytes()))
        (pthTo / "$PLUGINSDIR").mkdir()
        (pthTo / "good").write_text("good")
        (pthTo / "near").symlink_to("good")
        (pthTo / "bad").symlink_to("../../outside")

    monkeypatch.setattr(opening.Opener, "_run", run)
    pthTo = tmp_path / "out"
    pthTo.mkdir()
    try:
        opening.Opener(tmp_path / "7-zip", Task("One")).unpack(pthApp, pthTo)
    except OSError:
        pytest.skip("Windows lets only some people make links")
    assert lstSeen == [("x", b"hsqs and so on")]
    assert sorted(pthOne.name for pthOne in pthTo.iterdir()) == ["good", "near"]


def test_every_step_is_known() -> None:
    """No game has a step that the app does not know, and only https is asked."""
    setKnown = {"dir", "file", "copy", "move", "run", "open", "java", "net", "steam", "list", "url", "git", "jq", "page"}
    for objGame in catalog.all_games():
        for objStep in objGame.steps:
            assert objStep.strDo in setKnown, objGame.strId
            if objStep.strDo in ("url", "jq", "page", "list"):
                assert objStep.strFrom.startswith(("https://", "{{")), objGame.strId


def test_a_link_out_of_the_folder_and_a_script_with_files(tmp_path: Path) -> None:
    """One bad link does not end everything, and the files behind a script come out without running it."""
    filPacked = io.BytesIO()
    with tarfile.open(fileobj=filPacked, mode="w:gz") as filTar:
        for strName, strLink in (("server", ""), ("bin", "/bin/busybox"), ("up", "../../x")):
            objMember = tarfile.TarInfo(strName)
            if strLink:
                objMember.type, objMember.linkname = tarfile.SYMTYPE, strLink
            filTar.addfile(objMember, None if strLink else io.BytesIO(b""))
    pthTar, pthScript = tmp_path / "a.tar.gz", tmp_path / "a.run"
    pthTar.write_bytes(filPacked.getvalue())
    pthScript.write_bytes(b"#!/bin/sh\necho no\nexit 1\n" + filPacked.getvalue())
    for pthPacked in (pthTar, pthScript):
        pthTo = tmp_path / f"{pthPacked.stem}-out{pthPacked.suffix}"
        pthTo.mkdir()
        opening.Opener(tmp_path / "7-zip", Task("One")).unpack(pthPacked, pthTo)
        assert [pthOne.name for pthOne in pthTo.iterdir()] == ["server"]


@pytest.mark.skipif(sys.platform == "darwin", reason="the app has no such server for a Mac")
def test_opened_once_is_enough(web: dict[str, bytes], tmp_path: Path) -> None:
    """An update without anything new does not miss the archive that was opened the last time."""
    filInner = io.BytesIO()
    with zipfile.ZipFile(filInner, "w") as filZip:
        filZip.writestr("one.exe", "one")
    filOuter = io.BytesIO()
    with zipfile.ZipFile(filOuter, "w") as filZip:
        filZip.writestr("inner.zip", filInner.getvalue())
    web["https://a.test/a.zip"] = filOuter.getvalue()
    tupSteps = (
        {"do": "url", "from": "https://a.test/a.zip", "to": ".in", "open": 1},
        {"do": "open", "from": ".in/inner.zip", "to": ""},
    )
    assert _fetcher(_game(*tupSteps), tmp_path / "one").run()
    assert not _fetcher(_game(*tupSteps), tmp_path / "one").run()
    assert (tmp_path / "one" / "one.exe").read_text() == "one"
