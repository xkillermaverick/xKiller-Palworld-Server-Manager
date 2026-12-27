"""Downloads and uploads: the queue, carrying on after a lost connection, pausing, limits and the history."""

from __future__ import annotations

import hashlib
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import until
from xkpal.core import download as fetching
from xkpal.core.engine import Engine
from xkpal.core.paths import AppPaths
from xkpal.core.tasks import Cancelled, Task
from xkpal.core.transfers import Order, Stage, Transfers, free_name

DATA = bytes(range(256)) * 8192  # 2 MB
DIGEST = hashlib.sha256(DATA).hexdigest()


class Shop:
    """A small web server that hands out one file, and can misbehave."""

    def __init__(self) -> None:
        """Starts serving."""
        self.lstAsked: list[str] = []
        self.intBreakAfter = 0  # Closes the connection after this many bytes.
        self.intBreaks = 0
        self.dblSlow = 0.0
        self.strMark = '"one"'
        self.bytData = DATA
        objShop = self

        class Handler(BaseHTTPRequestHandler):
            """Answers one request."""

            def log_message(self, *_tupArguments: object) -> None:
                """Stays quiet."""

            def do_GET(self) -> None:
                """Sends the file, or the part that was asked for."""
                if self.path == "/missing":
                    self.send_error(404)
                    return
                strRange = self.headers.get("Range") or ""
                objShop.lstAsked.append(strRange)
                bytData, intFrom = objShop.bytData, 0
                if strRange and self.headers.get("If-Range") == objShop.strMark:
                    intFrom = int(strRange.removeprefix("bytes=").rstrip("-"))
                self.send_response(206 if intFrom else 200)
                self.send_header("Content-Length", str(len(bytData) - intFrom))
                if objShop.strMark:
                    self.send_header("ETag", objShop.strMark)
                self.end_headers()
                intSent = 0
                for intStart in range(intFrom, len(bytData), 65536):
                    if objShop.intBreaks and intSent >= objShop.intBreakAfter:
                        objShop.intBreaks -= 1
                        self.connection.shutdown(socket.SHUT_RDWR)
                        return
                    bytPiece = bytData[intStart : intStart + 65536]
                    try:
                        self.wfile.write(bytPiece)
                    except OSError:
                        return
                    intSent += len(bytPiece)
                    time.sleep(objShop.dblSlow)

        self.objServer = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.objServer.daemon_threads = True
        threading.Thread(target=self.objServer.serve_forever, daemon=True).start()

    def address(self, strPath: str = "/file.zip") -> str:
        """The address of the file. The app only takes secure ones, so the test turns it into a plain one."""
        return f"https://127.0.0.1:{self.objServer.server_port}{strPath}"


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> Iterator[Shop]:
    """A web server on this computer, reached without a certificate."""
    fncOpen = fetching._objOpener.open

    def plain(objRequest, timeout: float):
        """Asks the same thing without encryption."""
        objRequest.full_url = objRequest.full_url.replace("https://", "http://")
        return fncOpen(objRequest, timeout=timeout)

    monkeypatch.setattr(fetching._objOpener, "open", plain)
    monkeypatch.setattr(fetching, "PAUSE", 0.01)
    objMade = Shop()
    yield objMade
    objMade.objServer.shutdown()
    objMade.objServer.server_close()


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """An engine that is not started, which is enough for the list."""
    objMade = Engine(AppPaths(tmp_path / "data"))
    yield objMade
    objMade.objTransfers.close()


def order(objShop: Shop, objEngine: Engine, strName: str = "file.zip", **dicMore) -> Order:
    """An order for the file of the shop."""
    return Order(strName, objShop.address(), str(objEngine.objTransfers.folder / strName), DIGEST, **dicMore)


def test_a_lost_connection_is_picked_up_where_it_broke(shop: Shop, tmp_path: Path) -> None:
    """The rest is asked for, not the whole file again."""
    shop.intBreaks, shop.intBreakAfter = 2, 512 * 1024
    pthDone = fetching.download(shop.address(), tmp_path / "file.zip", Task("Test"), strSha256=DIGEST)
    assert pthDone.read_bytes() == DATA
    assert len(shop.lstAsked) == 3 and shop.lstAsked[1].startswith("bytes=") and shop.lstAsked[0] == ""
    assert [pthItem.name for pthItem in tmp_path.iterdir()] == ["file.zip"]


def test_a_file_that_changed_meanwhile_is_fetched_from_the_start(shop: Shop, tmp_path: Path) -> None:
    """Two halves of different files are never put together."""
    shop.intBreaks, shop.intBreakAfter = 1, 512 * 1024
    objTask = Task("Test", lambda _objTask: setattr(shop, "strMark", '"two"'))
    assert fetching.download(shop.address(), tmp_path / "file.zip", objTask, strSha256=DIGEST).read_bytes() == DATA
    # Without a mark there is no way to know, so nothing is asked in parts at all.
    shop.strMark, shop.intBreaks = "", 1
    shop.lstAsked.clear()
    fetching.download(shop.address(), tmp_path / "again.zip", Task("Test"), strSha256=DIGEST)
    assert shop.lstAsked == ["", ""]


def test_downloads_that_must_not_be_used(shop: Shop, tmp_path: Path) -> None:
    """A wrong checksum, a wrong size, a missing file and a refused file leave nothing behind."""

    def refuse(_pthFile: Path, strName: str) -> None:
        """Says no to every file."""
        raise fetching.DownloadError(f"{strName} is held back.")

    for strWords, strPath, dicChoice in (
        ("checksum", "/file.zip", {"strSha256": "0" * 64}),
        ("size", "/file.zip", {"intSize": len(DATA) + 5}),
        ("larger", "/file.zip", {"intLimit": 1000}),
        ("404", "/missing", {}),
        ("held back", "/file.zip", {"fncInspect": refuse}),
    ):
        with pytest.raises(fetching.DownloadError, match=strWords):
            fetching.download(shop.address(strPath), tmp_path / "file.zip", Task("Test"), blnKeepPart=True, **dicChoice)
        assert not list(tmp_path.iterdir())


def test_the_queue_pauses_and_carries_on(shop: Shop, engine: Engine) -> None:
    """Only as many run at once as allowed, and a paused one goes on where it was."""
    shop.dblSlow = 0.02
    engine.settings.objTransfers.intAtOnce = 1
    objList, lstDone = engine.objTransfers, []
    objList.dicThen["keep"] = lstDone.append
    objFirst = objList.add(order(shop, engine, strThen="keep", strBy="You"))
    objSecond = objList.add(order(shop, engine, "second.zip"))
    until(lambda: objFirst.objRecord.intDone > 200_000)
    assert objSecond.objRecord.strStage == Stage.WAITING
    objFirst.pause()
    objList.pump()
    until(lambda: objSecond.over)
    assert objFirst.objRecord.strStage == Stage.PAUSED and not lstDone
    objFirst.carry_on()
    until(lambda: objFirst.over)
    assert [pthFile.read_bytes() for pthFile in lstDone] == [DATA]
    assert any(strAsked for strAsked in shop.lstAsked), "It began again instead of carrying on"
    assert not objList.lstItems
    assert {objRecord.strName for objRecord in objList.lstPast} == {"file.zip", "second.zip"}
    assert objList.lstPast[-1].strBy == "You"


def test_an_unfinished_download_is_still_there_next_time(shop: Shop, engine: Engine) -> None:
    """Closing the app loses nothing. An address with a key in it is never written down."""
    shop.dblSlow = 0.02
    objItem = engine.objTransfers.add(order(shop, engine))
    until(lambda: objItem.objRecord.intDone > 200_000)
    engine.objTransfers.close()
    until(lambda: not objItem.blnRunning)
    objNext = Transfers(engine)
    (objAgain,) = objNext.lstItems
    assert objAgain.objRecord.strStage == Stage.PAUSED
    shop.lstAsked.clear()
    shop.dblSlow = 0
    objAgain.carry_on()
    until(lambda: objAgain.over)
    assert shop.lstAsked[0].startswith("bytes=") and Path(objAgain.objRecord.strFile).read_bytes() == DATA
    shop.dblSlow = 0.02
    objNext.add(Order("secret.zip", shop.address("/file.zip?key=hush"), str(objNext.folder / "s.zip"), blnSecret=True))
    objNext.close()
    assert "hush" not in (engine.objPaths.pthRoot / "transfers.json").read_text()


def test_failed_and_cancelled(shop: Shop, engine: Engine) -> None:
    """A failed one can be tried again, and a cancelled one leaves no file."""
    objList = engine.objTransfers
    objItem = objList.add(Order("file.zip", shop.address(), str(objList.folder / "file.zip"), "0" * 64))
    until(lambda: objItem.over)
    assert objItem.objRecord.strStage == Stage.FAILED and "checksum" in objItem.objRecord.strProblem
    assert objItem.objOrder
    objItem.objOrder.strSha256 = DIGEST
    objList.again(objItem)
    until(lambda: objItem.objRecord.strStage == Stage.DONE)
    shop.dblSlow = 0.02
    for blnPaused in (False, True):
        objSecond = objList.add(order(shop, engine, "second.zip"))
        until(lambda objSecond=objSecond: objSecond.objRecord.intDone > 100_000)
        if blnPaused:
            objSecond.pause()
        objSecond.cancel()
        until(lambda objSecond=objSecond: objSecond.objRecord.strStage == Stage.CANCELLED)
        assert not list(objList.folder.glob("second*"))
    with pytest.raises(fetching.DownloadError, match="secure"):
        objList.add(Order("bad", "http://example.com/a.zip", "a.zip"))


def test_a_job_shows_its_download_and_the_limit_holds(shop: Shop, engine: Engine, tmp_path: Path) -> None:
    """Downloads of the app itself are in the same list, and everything shares one limit."""
    engine.settings.objTransfers.intKbPerSecond = 4096
    objTask = Task("Installing")
    objTask.objTransfers = engine.objTransfers
    dblBegan = time.monotonic()
    fetching.download(shop.address(), tmp_path / "a.zip", objTask, strSha256=DIGEST, strName="SteamCMD")
    assert time.monotonic() - dblBegan > 0.35, "The limit was ignored"
    (objRecord,) = engine.objTransfers.lstPast
    assert (objRecord.strName, objRecord.strStage, objRecord.strFile) == ("SteamCMD", Stage.DONE, "")
    engine.objTransfers.forget()
    assert not engine.objTransfers.lstPast
    objTask.cancel()
    with pytest.raises(Cancelled):
        fetching.download(shop.address(), tmp_path / "b.zip", objTask)
    assert engine.objTransfers.lstPast[-1].strStage == Stage.CANCELLED


def test_names_stay_in_their_folder(tmp_path: Path) -> None:
    """A name from the internet can never point somewhere else."""
    assert free_name(tmp_path, "../../etc/passwd").parent == tmp_path
    (tmp_path / "Mod.zip").touch()
    assert free_name(tmp_path, "Mod.zip").name == "Mod (2).zip"
    assert free_name(tmp_path, "...").name == "download"
