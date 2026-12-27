"""Speed and sleep: every favor asked of the system is harmless when the system refuses."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

import pytest

from conftest import until
from xkpal.core import power


def test_a_copy_is_whole_and_a_copy_of_its_own(tmp_path):
    pthSource, pthTarget = tmp_path / "Level.sav", tmp_path / "copy.sav"
    pthSource.write_bytes(os.urandom(300_000))
    bytBefore = pthSource.read_bytes()
    os.utime(pthSource, (1_700_000_000, 1_700_000_000))
    power.copy_file(pthSource, pthTarget)
    assert pthTarget.read_bytes() == bytBefore and pthTarget.stat().st_mtime == pytest.approx(1_700_000_000, abs=2)
    pthSource.write_bytes(b"changed")
    assert pthTarget.read_bytes() == bytBefore
    # An older file in the way is replaced, and a folder is filled.
    power.copy_file(pthSource, pthTarget)
    (tmp_path / "folder").mkdir()
    power.copy_file(pthSource, tmp_path / "folder")
    assert pthTarget.read_bytes() == b"changed" == (tmp_path / "folder" / "Level.sav").read_bytes()


def test_quiet_work_still_gets_done():
    lstDone = []
    thrWorker = threading.Thread(target=lambda: (power.go_quiet(), lstDone.append(True)))
    thrWorker.start()
    thrWorker.join(10)
    prcOther = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        power.quiet_process(prcOther.pid)
        assert power.full_speed(prcOther.pid) is (sys.platform != "darwin")
    finally:
        prcOther.kill()
        prcOther.wait()
    assert lstDone == [True] and power.full_speed()


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="a Linux computer may not have systemd")
def test_the_computer_is_kept_awake():
    objAwake = power.Awake("Test of the Palworld Server Manager")
    assert objAwake.hold() and objAwake.held
    if sys.platform == "darwin":
        strNow = subprocess.run(["/usr/bin/pmset", "-g", "assertions"], capture_output=True, text=True, check=True).stdout
        assert "Test of the Palworld Server Manager" in strNow
    objAwake.let_go()
    assert not objAwake.held


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux works this way")
def test_linux_lets_go_when_the_app_is_gone(tmp_path, monkeypatch):
    pthTool, pthMark = tmp_path / "systemd-inhibit", tmp_path / "held"
    pthTool.write_text(f'#!/bin/sh\nfor last; do :; done\ntouch "{pthMark}"\n"$last"\nrm "{pthMark}"\n')
    pthTool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    objAwake = power.Awake("Test")
    assert objAwake.hold()
    until(pthMark.exists)
    objAwake.let_go()
    until(lambda: not pthMark.exists())


def test_only_awake_while_it_matters(bench, monkeypatch):
    lstCalls = []
    monkeypatch.setattr(power.Awake, "held", property(lambda self: bool(lstCalls) and lstCalls[-1] == "hold"))
    monkeypatch.setattr(power.Awake, "hold", lambda self: lstCalls.append("hold") or True)
    monkeypatch.setattr(power.Awake, "let_go", lambda self: lstCalls.append("let go"))
    bench.enable("stay_awake")
    time.sleep(1.5)
    assert "hold" not in lstCalls
    bench.up()
    until(lambda: "hold" in lstCalls)
    bench.objEngine.stop_server(0)
    until(lambda: lstCalls[-1] == "let go")
