"""Remote control against a stand-in website, following the agreement word for word."""

from __future__ import annotations

import json
import time

import pytest

from conftest import Bench, until
from site_standin import CODE, SECRET, TOKEN, Site
from xkpal import services
from xkpal.core import remote as talk
from xkpal.core import vault
from xkpal.core.parts import remote


def connect(bench: Bench, site: Site) -> None:
    """Enters a pair code and says yes to remote control."""
    remote.allow(bench.objEngine, remote.pair(bench.objEngine, CODE))
    until(lambda: site.named("report"))


def results(site: Site) -> dict[int, dict]:
    """The answer to every order, by its number."""
    return {varItem["id"]: varItem for dicBody in site.named("report") for varItem in dicBody["done"]}


@pytest.mark.parametrize("typed", [CODE, CODE.lower(), CODE.replace("-", ""), " 7kq2m xh4pd 9rtwa c6vbn e3fgj "])
def test_code_can_be_typed_loosely(typed: str) -> None:
    assert talk.tidy_code(typed) == CODE


def test_a_pair_code_works_like_a_product_key(bench: Bench, site: Site) -> None:
    remote.allow(bench.objEngine, remote.pair(bench.objEngine, "7kq2-mxh4"))
    assert site.named("activate")[0]["key"] == "7KQ2MXH4"
    with pytest.raises(talk.RemoteError, match="A pair code has 6 to 12"):
        talk.tidy_code("7kq2")


def test_signing_in_happens_on_the_website(bench: Bench, site: Site) -> None:
    objSign = remote.ask_sign_in(bench.objEngine)
    assert objSign.page == "https://xkillerclan.com/connect?code=7KQ2-MXH4"
    assert SECRET not in repr(objSign)
    assert talk.check_sign_in(objSign) is None
    site.blnSaidYes = True
    objMade = talk.check_sign_in(objSign)
    assert objMade is not None
    # Signed in, but this person did not allow remote control.
    remote.allow(bench.objEngine, objMade, blnRemote=False)
    time.sleep(1)
    assert not site.named("report")
    assert bench.objEngine.settings.objRemote.strAccount == "xKiller"
    bench.objEngine.settings.dicFeatures["remote"] = True
    bench.objEngine.save_settings()
    until(lambda: site.named("report"))


@pytest.mark.parametrize(("status", "words"), [(403, "refused"), (404, "no longer"), (410, "too long")])
def test_a_sign_in_that_ends_says_why(bench: Bench, site: Site, status: int, words: str) -> None:
    objSign = remote.ask_sign_in(bench.objEngine)
    site.dicStatus["check"] = status
    with pytest.raises(talk.RemoteError, match=words):
        talk.check_sign_in(objSign)


def test_addresses_are_the_agreed_ones() -> None:
    strBase = "https://xkillerclan.com/api/apps/palworld-manager"
    assert (f"{strBase}/activate", f"{strBase}/report", f"{strBase}/leave") == (
        services.ACTIVATE,
        services.REPORT,
        services.LEAVE,
    )


@pytest.mark.parametrize(
    ("status", "words"),
    [(404, "not right"), (409, "another computer"), (410, "taken back"), (429, "Wait a while"), (500, "500")],
)
def test_refused_codes_say_why(bench: Bench, site: Site, status: int, words: str) -> None:
    site.dicStatus["activate"] = status
    with pytest.raises(talk.RemoteError, match=words):
        remote.pair(bench.objEngine, CODE)


def test_nothing_is_sent_without_a_yes(bench: Bench, site: Site) -> None:
    objMade = remote.pair(bench.objEngine, CODE)
    assert TOKEN not in repr(objMade)
    dicSent = site.named("activate")[0]
    assert set(dicSent) == {"key", "machine", "computer", "version"}
    assert dicSent["key"] == CODE
    time.sleep(1)
    assert not site.named("report")
    remote.refuse(objMade)
    assert site.named("leave") == [{"token": TOKEN}]
    assert not vault.get(remote.machine(bench.objEngine))


def test_reports_say_only_what_was_agreed(bench: Bench, site: Site) -> None:
    connect(bench, site)
    dicBody = site.named("report")[0]
    assert set(dicBody) == {"token", "version", "servers", "done"}
    (dicServer,) = dicBody["servers"]
    assert set(dicServer) == {"id", "name", "state", "players", "players_max", "build"}
    assert dicServer["state"] == "down"
    assert dicServer["id"] == "main"


def test_orders_are_done_once_and_answered(bench: Bench, site: Site) -> None:
    site.lstOrders = [
        {"id": 1, "server": "main", "do": "start", "text": ""},
        {"id": 2, "server": "main", "do": "announce", "text": "Restart\nsoon " + "x" * 400},
        {"id": 3, "server": "main", "do": "save", "text": ""},
        {"id": 4, "server": "main", "do": "backup", "text": ""},
        {"id": 5, "server": "main", "do": "format C:", "text": ""},
        {"id": 6, "server": "other", "do": "stop", "text": ""},
    ]
    bench.objEngine.settings.objRemote.intWarnMinutes = 0
    connect(bench, site)
    until(lambda: len(results(site)) == 6, 60)
    dicDone = results(site)
    assert [dicDone[intNumber]["ok"] for intNumber in range(1, 7)][3:] == [True, False, False]
    assert dicDone[1]["ok"]
    lstSaid = (bench.pthRoot / "said.txt").read_text().splitlines() if (bench.pthRoot / "said.txt").exists() else []
    # The website keeps sending the same orders; nothing may happen a second time.
    intCount = len(site.named("report"))
    until(lambda: len(site.named("report")) >= intCount + 2, 30)
    lstAgain = (bench.pthRoot / "said.txt").read_text().splitlines() if (bench.pthRoot / "said.txt").exists() else []
    assert lstAgain == lstSaid
    assert all(len(strLine) <= 200 for strLine in lstSaid)
    assert bench.titles().count("Website: backed up") == 1


def test_stop_and_restart(bench: Bench, site: Site) -> None:
    bench.objEngine.settings.objRemote.intWarnMinutes = 0
    bench.up()
    intPid = bench.objEngine.objProcess.find().pid
    site.lstOrders = [{"id": 10, "server": "main", "do": "restart", "text": ""}]
    connect(bench, site)
    until(lambda: 10 in results(site), 60)
    assert results(site)[10] == {"id": 10, "ok": True, "text": "Restarted"}
    assert bench.objEngine.objProcess.find().pid != intPid
    site.lstOrders = [{"id": 11, "server": "main", "do": "stop", "text": ""}]
    until(lambda: 11 in results(site), 60)
    assert bench.objEngine.objProcess.find() is None


def test_results_are_kept_until_the_website_has_them(bench: Bench, site: Site) -> None:
    site.lstOrders = [{"id": 20, "server": "main", "do": "backup", "text": ""}]
    connect(bench, site)
    site.dicStatus["report"] = 500
    until(lambda: 20 in results(site), 40)
    objRuntime = bench.objEngine.objFeatures.get("remote")
    until(lambda: not objRuntime.blnConnected)
    assert objRuntime._lstUnsent == [20]
    varSaved = json.loads((bench.objEngine.objPaths.pthRoot / "remote-orders.json").read_text())
    assert "20" in varSaved
    site.dicStatus.clear()
    objRuntime._report()
    assert objRuntime._lstUnsent == []


def test_a_removed_code_turns_it_off(bench: Bench, site: Site) -> None:
    connect(bench, site)
    site.dicStatus["report"] = 401
    until(lambda: not bench.objEngine.settings.dicFeatures["remote"])
    until(lambda: "Remote control ended" in bench.titles())
    assert not vault.get(remote.machine(bench.objEngine))
    assert not bench.objEngine.settings.objRemote.strAccount
    assert "removed" in bench.objEngine.settings.objRemote.strEnded


def test_disconnect_tells_the_website(bench: Bench, site: Site) -> None:
    connect(bench, site)
    assert remote.disconnect(bench.objEngine)
    assert site.named("leave") == [{"token": TOKEN}]
    assert not vault.get(remote.machine(bench.objEngine))
    until(lambda: bench.objEngine.objFeatures.get("remote") is None)
    intCount = len(site.named("report"))
    time.sleep(6)
    assert len(site.named("report")) == intCount


def test_secrets_never_leave_or_get_written(bench: Bench, site: Site) -> None:
    bench.objEngine.settings.objRemote.intWarnMinutes = 0
    bench.up()
    site.lstOrders = [{"id": 30, "server": "main", "do": "backup", "text": ""}]
    connect(bench, site)
    until(lambda: 30 in results(site), 40)
    strPassword = bench.objEngine.objWorld.connection().strPassword
    strSent = json.dumps([dicBody for _, dicBody in site.lstReceived])
    for strSecret in (strPassword, "203.0.113.9", str(bench.pthRoot), str(bench.objEngine.objPaths.pthRoot)):
        assert strSecret not in strSent
    for pthLocation in bench.objEngine.objPaths.pthRoot.rglob("*"):
        if pthLocation.is_file():
            bytData = pthLocation.read_bytes()
            assert TOKEN.encode() not in bytData, pthLocation
            assert CODE.encode() not in bytData, pthLocation


@pytest.mark.parametrize(
    "message", [r"C:\Games\Pal is missing", r"\\pc\share is gone", "No route to 10.0.0.4", "/srv/pal is missing"]
)
def test_results_hide_folders_and_addresses(bench: Bench, message: str) -> None:
    assert "app on the server PC" in remote.Remote(bench.objEngine).clean(message)


def test_redirects_and_unknown_certificates_are_refused(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.dicStatus["report"] = 302
    with pytest.raises(talk.RemoteError, match="302"):
        talk.report(TOKEN, [], [])
    assert len(site.lstReceived) == 1
    monkeypatch.setattr(talk, "_objOpener", talk.urllib.request.build_opener(talk._NoRedirects))
    with pytest.raises(talk.RemoteError, match="not answering"):
        talk.report(TOKEN, [], [])
    monkeypatch.setattr(services, "REPORT", "http://localhost/report")
    with pytest.raises(talk.RemoteError, match="secure"):
        talk.report(TOKEN, [], [])
    assert len(site.lstReceived) == 1


def test_waits_longer_each_time(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    objRuntime = remote.Remote(bench.objEngine)
    lstPauses: list[float] = []

    def pause(dblSeconds: float) -> None:
        lstPauses.append(dblSeconds)
        if len(lstPauses) == 7:
            objRuntime._objHalt.set()

    site.dicStatus["report"] = 503
    monkeypatch.setattr(objRuntime, "_pause", pause)
    objRuntime._run()
    assert lstPauses == [20, 40, 80, 160, 300, 300, 300]
