"""A computer without a screen: choices from the environment, and the first account for the control panel."""

from __future__ import annotations

import json
import os
import re
import signal
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from conftest import free_port
from xkpal.core import agreement
from xkpal.core.paths import AppPaths
from xkpal.core.service import firststart
from xkpal.core.settings import SettingsStore
from xkpal.core.site import server


def test_choices_from_the_environment(tmp_path: Path) -> None:
    """Only what is there counts, a wrong number is told, and what somebody changed later in the app stays."""
    objPaths = AppPaths(tmp_path / "data").ensure()
    dicSaid = {
        "XKPAL_ACCEPT_AGREEMENT": "yes",
        "XKPAL_PANEL": "on",
        "XKPAL_PANEL_PORT": "9480",
        "XKPAL_PANEL_NAME": "panel.example.com",
        "XKPAL_SERVER_FOLDER": str(tmp_path / "server"),
    }
    assert firststart.take(objPaths, dicSaid) == []
    objNow = SettingsStore(objPaths.settings).objValue
    assert objNow.dicFeatures["site"] and (objNow.objSite.intPort, objNow.objSite.strReach) == (9480, "everywhere")
    assert (objNow.objSite.lstNames, objNow.objServer.strFolder) == (["panel.example.com"], str(tmp_path / "server"))
    assert agreement.accepted(objPaths)
    objStore = SettingsStore(objPaths.settings)
    objStore.objValue.objSite.intPort, objStore.objValue.objSite.strTitle = 9999, "Ours"
    objStore.save()
    assert firststart.take(objPaths, dicSaid) == []
    objNow = SettingsStore(objPaths.settings).objValue
    assert (objNow.objSite.intPort, objNow.objSite.strTitle) == (9480, "Ours"), "the environment is the last word"
    assert "XKPAL_PANEL_PORT" in firststart.take(objPaths, {"XKPAL_PANEL_PORT": "many"})[0]
    assert "XKPAL_PANEL_PROT" in firststart.take(objPaths, {"XKPAL_PANEL_PROT": "80"})[0], "a typing mistake is named"
    assert SettingsStore(objPaths.settings).objValue.objSite.intPort == 9480


def test_nothing_is_accepted_for_somebody(tmp_path: Path) -> None:
    """Only the clear word counts."""
    objPaths = AppPaths(tmp_path / "data").ensure()
    firststart.take(objPaths, {"XKPAL_ACCEPT_AGREEMENT": "maybe", "XKPAL_PANEL": "on"})
    assert not agreement.accepted(objPaths)


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C from another program works differently there")
def test_the_whole_way(tmp_path: Path) -> None:
    """One line starts it, the link on the screen makes the first account, and the next start gives none any more."""
    intPort = free_port()
    dicAll = {
        **os.environ,
        "XKPAL_DATA": str(tmp_path / "data"),
        "XKPAL_ACCEPT_AGREEMENT": "yes",
        "XKPAL_PANEL_PORT": str(intPort),
    }
    dicAll |= {"PYTHONUNBUFFERED": "1", "XKPAL_PANEL_NAME": "localhost"}

    def begin() -> tuple[subprocess.Popen[bytes], str]:
        """Starts it and reads until the link is there, or until it had time enough."""
        pthSaid = tmp_path / "said.txt"
        with pthSaid.open("w") as filSaid:
            prcApp = subprocess.Popen(
                [sys.executable, "-m", "xkpal", "--no-window", "--control-panel"],
                env=dicAll,
                stdout=filSaid,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
        strSaid, dblEnd = "", time.monotonic() + 40
        while time.monotonic() < dblEnd and "/control" not in strSaid:
            strSaid = pthSaid.read_text()
            time.sleep(0.2)
        return prcApp, strSaid

    prcApp, strSaid = begin()
    try:
        objFound = re.search(rf"(https://localhost:{intPort}/control)#invite=([\w-]+)", strSaid)
        assert objFound, strSaid
        objContext = ssl._create_unverified_context()
        bytBody = json.dumps({"invite": objFound[2], "password": "seven quiet lamps"}).encode()
        dicHeaders = {
            "Content-Type": "application/json",
            "Origin": f"https://localhost:{intPort}",
            server.MARK: "1",
            "Sec-Fetch-Site": "same-origin",
        }
        objAsk = urllib.request.Request(f"https://localhost:{intPort}/api/accept", bytBody, dicHeaders)
        objOpener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=objContext)
        )
        with objOpener.open(objAsk) as objAnswer:
            assert objAnswer.status == 200
    finally:
        prcApp.send_signal(signal.SIGINT)
        assert prcApp.wait(60) == 0
    prcApp, strSaid = begin()
    prcApp.send_signal(signal.SIGINT)
    assert prcApp.wait(60) == 0
    assert "#invite=" not in strSaid and f"Control panel: https://localhost:{intPort}/control" in strSaid
