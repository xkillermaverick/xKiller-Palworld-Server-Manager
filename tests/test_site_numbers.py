"""The numbers for Prometheus: nothing without a key, and every line in the form it can read."""

from __future__ import annotations

import re

import pytest

from conftest import Bench
from test_site_server import Open
from xkpal.core.engine.states import Snapshot
from xkpal.core.rest import Metrics
from xkpal.core.site import numbers


def test_only_a_program_with_the_key_reads_them(bench: Bench, tmp_path) -> None:
    """While it is off, there is nothing at that address. A new key makes the old one worthless."""
    objOpen = Open(bench, tmp_path)
    objBrowser = objOpen.browser("owner")
    assert objBrowser.ask("GET", numbers.PLACE)[0] == 404
    numbers.turn(bench.objEngine, True)
    strOld = bench.objEngine.objSecrets.get(numbers.KEPT_AS)
    assert objBrowser.ask("GET", numbers.PLACE)[0] == 401
    intStatus, bytSaid = objBrowser.ask("GET", numbers.PLACE, Authorization=f"Bearer {strOld}")
    assert intStatus == 200 and b'palworld_up{server="' in bytSaid and b"palworld_players{" not in bytSaid
    numbers.turn(bench.objEngine, True)
    assert objBrowser.ask("GET", numbers.PLACE, Authorization=f"Bearer {strOld}")[0] == 401
    numbers.turn(bench.objEngine, False)
    assert objBrowser.ask("GET", numbers.PLACE, Authorization="Bearer ")[0] == 404


def test_every_line_has_its_form() -> None:
    """A name with quotes and line breaks must not make up a line of its own."""
    objNow = Snapshot(dblStartedAt=1000.0, dblCpu=12.5, intMemory=2**30, objMetrics=Metrics(intPlayers=3, intMaxPlayers=32))
    strAll = numbers.lines(objNow, 'My "own"\nserver\\')
    lstValues = [strLine for strLine in strAll.splitlines() if not strLine.startswith("#")]
    assert 'palworld_players{server="My \\"own\\" server\\\\"} 3' in lstValues
    assert all(re.fullmatch(r'palworld_[a-z_]+\{server="(?:[^"\\]|\\.)*"\} [0-9.e+]+', strLine) for strLine in lstValues)
    assert len(re.findall("^# TYPE ", strAll, re.M)) == len(lstValues) == 11


@pytest.mark.parametrize(("strAddress", "blnOwn"), [("https://10.0.0.5:8480", True), ("http://palworld.example.com", False)])
def test_the_settings_for_prometheus(strAddress: str, blnOwn: bool) -> None:
    """The app's own certificate has to be accepted there. An address without one has none to accept."""
    strSaid = numbers.setup(strAddress, "abc")
    assert ("insecure_skip_verify: true" in strSaid) is blnOwn
    assert f"'{strAddress.split('://')[1]}'" in strSaid and "credentials: abc" in strSaid
