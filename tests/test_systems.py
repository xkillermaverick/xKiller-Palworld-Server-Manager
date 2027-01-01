"""A server on another computer, and the parts that differ between Windows, Linux and a Mac."""

import plistlib
import sys
from pathlib import Path

import pytest

from conftest import Bench, until
from xkpal.core import autostart, desktop, paths, vault
from xkpal.core.engine import Link, State
from xkpal.core.rest import RestError, WrongPassword


@pytest.fixture
def away(bench: Bench) -> Bench:
    """The stand-in server is running, and the app only knows its address."""
    bench.up()
    objConnection = bench.objEngine.objWorld.connection()
    bench.objEngine.use_distant("127.0.0.1", objConnection.intPort, objConnection.strPassword)
    until(lambda: bench.objEngine.objSnapshot.enmLink is Link.READY)
    yield bench
    if bench.objEngine.distant:
        bench.objEngine.leave_distant()
    bench.objEngine.use_server(bench.pthRoot)


def test_distant_server_is_watched_and_closed(away: Bench) -> None:
    objEngine = away.objEngine
    objNow = objEngine.objSnapshot
    assert objEngine.distant and objNow.running and objNow.objMetrics and objNow.objInfo
    objEngine.stop_server()
    until(lambda: objEngine.objSnapshot.enmState is State.AWAY and not objEngine.busy, 60)
    assert "The server stopped answering" not in away.titles()


def test_distant_server_refuses_what_needs_its_files(away: Bench) -> None:
    for intCount, fncWork in enumerate((away.objEngine.start_server, away.objEngine.back_up), 1):
        fncWork()
        until(lambda: not away.objEngine.busy)
        lstRefused = [objEvent for objEvent in away.lstEvents if "on another computer" in objEvent.strDetail]
        assert len(lstRefused) == intCount
    assert away.objEngine.objSnapshot.running


def test_distant_password_is_not_in_the_settings_file(away: Bench) -> None:
    objEngine = away.objEngine
    strPassword = objEngine.objSecrets.get("server_password")
    assert strPassword
    for pthFile in objEngine.objPaths.pthRoot.rglob("*"):
        if pthFile.is_file():
            assert strPassword.encode() not in pthFile.read_bytes(), pthFile
    objEngine.leave_distant()
    assert not objEngine.objSecrets.get("server_password")


def test_nothing_is_kept_when_the_other_computer_does_not_answer(bench: Bench) -> None:
    objEngine = bench.objEngine
    bench.up()
    objConnection = objEngine.objWorld.connection()
    with pytest.raises(WrongPassword):
        objEngine.use_distant("127.0.0.1", objConnection.intPort, "wrong")
    with pytest.raises(RestError):
        objEngine.use_distant("127.0.0.1", 1, "wrong")
    for strAddress in ("http://example.com", "a/b", "a@b", ""):
        with pytest.raises(ValueError):
            objEngine.use_distant(strAddress, 8212, "x")
    assert not objEngine.distant and not objEngine.objSecrets.get("server_password")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps this in the registry")
@pytest.mark.parametrize("mac", [False, True])
def test_opening_at_sign_in(tmp_path, monkeypatch, mac: bool) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(autostart, "MAC", mac)
    autostart.set_on(True)
    autostart.set_on(True, "Second")
    assert autostart.is_on() and autostart.is_on("Second")
    lstFiles = [pthFile for pthFile in tmp_path.rglob("*") if pthFile.is_file()]
    assert len(lstFiles) == 2
    if mac:
        varWanted = plistlib.loads(autostart._file("Second").read_bytes())
        assert varWanted["ProgramArguments"] == autostart.command("Second") and varWanted["RunAtLoad"]
    else:
        assert '"--profile" "Second"' in autostart._file("Second").read_text()
    autostart.set_on(False)
    assert not autostart.is_on() and autostart.is_on("Second")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps this in the registry")
def test_what_the_app_made_before_gets_its_new_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The start at sign-in and a shortcut from the time when the app had another name."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(autostart, "MAC", False)
    autostart.set_on(True, strApp=paths.BEFORE)
    assert not autostart.is_on()
    autostart.refresh()
    assert autostart.is_on()
    assert not autostart.is_on(strApp=paths.BEFORE)

    # As on Windows, where the shortcut has the name of the app.
    monkeypatch.setattr(desktop, "menu_entry", lambda strProfile: tmp_path / f"menu/{paths.PROGRAM} ({strProfile}).lnk")
    monkeypatch.setattr(
        desktop, "set_in_menu", lambda _blnOn, _objPaths: (tmp_path / f"menu/{paths.PROGRAM} (B).lnk").touch()
    )
    monkeypatch.setattr(desktop, "put", lambda pthEntry, _objPaths: pthEntry.touch())
    monkeypatch.setattr(desktop, "take", lambda pthEntry: pthEntry.unlink())
    for strFolder in ("menu", "desk"):
        (tmp_path / strFolder).mkdir()
        (tmp_path / strFolder / f"{paths.BEFORE} (B).lnk").touch()
    desktop.rename(tmp_path / "desk", paths.AppPaths(tmp_path, "B"))
    for strFolder in ("menu", "desk"):
        assert [pthFile.name for pthFile in (tmp_path / strFolder).iterdir()] == [f"{paths.PROGRAM} (B).lnk"]


def test_the_folder_from_before_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody loses settings because the app is called something else now."""
    monkeypatch.delenv("XKPAL_DATA", raising=False)
    for strName in ("XDG_DATA_HOME", "LOCALAPPDATA", "HOME"):
        monkeypatch.setenv(strName, str(tmp_path))
    assert paths.default_data_folder().name == paths.PROGRAM
    (paths.default_data_folder().parent / paths.BEFORE).mkdir(parents=True)
    assert paths.default_data_folder().name == paths.BEFORE


@pytest.mark.skipif(sys.platform != "win32", reason="Only for Windows")
def test_opening_at_sign_in_on_windows() -> None:
    autostart.set_on(True, "Test only")
    assert autostart.is_on("Test only")
    autostart.set_on(False, "Test only")
    assert not autostart.is_on("Test only")


def test_the_password_store_is_named() -> None:
    assert vault.NAME
