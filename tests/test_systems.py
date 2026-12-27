"""A server on another computer, and the parts that differ between Windows, Linux and a Mac."""

import plistlib
import sys

import pytest

from conftest import Bench, until
from xkpal.core import autostart, vault
from xkpal.core.engine import Link, State
from xkpal.core.rest import RestError, WrongPassword


@pytest.fixture
def away(bench: Bench) -> Bench:
    """The stand-in server is running, and the app only knows its address."""
    bench.up()
    connection = bench.engine.world.connection()
    bench.engine.use_distant("127.0.0.1", connection.port, connection.password)
    until(lambda: bench.engine.snapshot.link is Link.READY)
    yield bench
    if bench.engine.distant:
        bench.engine.leave_distant()
    bench.engine.use_server(bench.root)


def test_distant_server_is_watched_and_closed(away: Bench) -> None:
    engine = away.engine
    now = engine.snapshot
    assert engine.distant and now.running and now.metrics and now.info
    engine.stop_server()
    until(lambda: engine.snapshot.state is State.AWAY and not engine.busy, 60)
    assert "The server stopped answering" not in away.titles()


def test_distant_server_refuses_what_needs_its_files(away: Bench) -> None:
    for count, work in enumerate((away.engine.start_server, away.engine.back_up), 1):
        work()
        until(lambda: not away.engine.busy)
        refused = [event for event in away.events if "on another computer" in event.detail]
        assert len(refused) == count
    assert away.engine.snapshot.running


def test_distant_password_is_not_in_the_settings_file(away: Bench) -> None:
    engine = away.engine
    password = engine.secrets.get("server_password")
    assert password
    for file in engine.paths.root.rglob("*"):
        if file.is_file():
            assert password.encode() not in file.read_bytes(), file
    engine.leave_distant()
    assert not engine.secrets.get("server_password")


def test_nothing_is_kept_when_the_other_computer_does_not_answer(bench: Bench) -> None:
    engine = bench.engine
    bench.up()
    connection = engine.world.connection()
    with pytest.raises(WrongPassword):
        engine.use_distant("127.0.0.1", connection.port, "wrong")
    with pytest.raises(RestError):
        engine.use_distant("127.0.0.1", 1, "wrong")
    for address in ("http://example.com", "a/b", "a@b", ""):
        with pytest.raises(ValueError):
            engine.use_distant(address, 8212, "x")
    assert not engine.distant and not engine.secrets.get("server_password")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps this in the registry")
@pytest.mark.parametrize("mac", [False, True])
def test_opening_at_sign_in(tmp_path, monkeypatch, mac: bool) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(autostart, "MAC", mac)
    autostart.set_on(True)
    autostart.set_on(True, "Second")
    assert autostart.is_on() and autostart.is_on("Second")
    files = [file for file in tmp_path.rglob("*") if file.is_file()]
    assert len(files) == 2
    if mac:
        wanted = plistlib.loads(autostart._file("Second").read_bytes())
        assert wanted["ProgramArguments"] == autostart.command("Second") and wanted["RunAtLoad"]
    else:
        assert '"--profile" "Second"' in autostart._file("Second").read_text()
    autostart.set_on(False)
    assert not autostart.is_on() and autostart.is_on("Second")


@pytest.mark.skipif(sys.platform != "win32", reason="Only for Windows")
def test_opening_at_sign_in_on_windows() -> None:
    autostart.set_on(True, "Test only")
    assert autostart.is_on("Test only")
    autostart.set_on(False, "Test only")
    assert not autostart.is_on("Test only")


def test_the_password_store_is_named() -> None:
    assert vault.NAME
