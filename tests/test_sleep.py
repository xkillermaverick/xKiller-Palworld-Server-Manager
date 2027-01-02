"""The Palworld server that closes when nobody plays, and opens when somebody knocks at its port."""

from __future__ import annotations

import json
import socket
import time

from conftest import Bench, until


def test_it_sleeps_and_wakes(bench: Bench) -> None:
    """One packet is somebody who searches the internet. Three in a row are a player."""
    objEngine = bench.objEngine
    (bench.pthRoot / "players.json").write_text(json.dumps([]))
    bench.up()
    objEngine.settings.objSleep.intMinutes = 0
    bench.enable("sleep")
    until(lambda: objEngine.objFeatures.get("sleep") is not None and objEngine.objFeatures.get("sleep").blnAsleep, 40)
    objSleep = objEngine.objFeatures.get("sleep")
    objEngine.settings.objSleep.intMinutes = 30
    tupDoor = ("127.0.0.1", objEngine.settings.objServer.objLaunch.intPort)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckOne:
        sckOne.sendto(b"hello", tupDoor)
        time.sleep(0.7)
        assert objSleep.blnAsleep
        for _intAt in range(3):
            sckOne.sendto(b"hello", tupDoor)
            time.sleep(0.1)
    until(lambda: not objSleep.blnAsleep and objEngine.objSnapshot.running, 40)
