"""The account, product keys and remote control against a stand-in website, following the agreement word for word."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import Bench, until
from site_standin import CODE, KEY, KEY_TOKEN, TICKET, TOKEN, Site
from test_games_server import add_standin, games  # noqa: F401 - the fixture is used by its name
from xkpal import services
from xkpal.core import account, doorbell, download, free, vault
from xkpal.core import remote as talk
from xkpal.core.games import server as gameserver
from xkpal.core.games.asking import Player
from xkpal.core.parts import remote
from xkpal.core.settings import StandingSettings

DAY = 86400


def sign_in(bench: Bench, site: Site) -> talk.Standing:
    """Signs in with a pair code, as the page does it."""
    objCode = account.ask_code(bench.objEngine)
    site.blnSaidYes = True
    objPass = talk.look_code(objCode)
    assert objPass is not None
    return account.sign_in(bench.objEngine, objPass)


def connect(bench: Bench, site: Site) -> None:
    """Signs in and says yes to remote control."""
    sign_in(bench, site)
    account.allow(bench.objEngine, blnAllowed=True)
    until(lambda: site.named("report"))


def results(site: Site) -> dict[int, dict]:
    """The answer to every order, by its number."""
    return {varItem["id"]: varItem for dicBody in site.named("report") for varItem in dicBody["done"]}


# Signing in


def test_addresses_are_the_agreed_ones() -> None:
    strBase = "https://xkillerclan.com/api/apps/palworld-manager"
    for strAddress, strEnd in (
        (services.PAIR, "pair"),
        (services.PAIR_LOOK, "pair/look"),
        (services.ME, "me"),
        (services.FACE, "face"),
        (services.ACTIVATE, "activate"),
        (services.ACTIVATE_LOOK, "activate/look"),
        (services.REPORT, "report"),
        (services.USE, "use"),
        (services.LEAVE, "leave"),
        (services.SETTINGS, "settings"),
        (services.LOGO, "logo"),
        (services.UPDATE_CHECK, "any"),
    ):
        assert strAddress == f"{strBase}/{strEnd}"


def test_signing_in_happens_on_the_website(bench: Bench, site: Site) -> None:
    objCode = account.ask_code(bench.objEngine)
    assert objCode.strCode == CODE
    assert objCode.page() == "https://xkillerclan.com/#/pair/7KQ2-MXH4"
    assert objCode.page(50123) == "https://xkillerclan.com/#/pair/7KQ2-MXH4/50123"
    assert TICKET not in repr(objCode)
    dicSent = site.named("pair")[0]
    assert set(dicSent) == {"machine", "computer", "version"}
    assert talk.look_code(objCode) is None
    site.blnSaidYes = True
    objPass = talk.look_code(objCode)
    assert objPass is not None and TOKEN not in repr(objPass)
    account.sign_in(bench.objEngine, objPass)
    # The website is asked right away what this account may do now.
    assert site.named("me") == [{"token": TOKEN, "version": talk.__version__}]
    assert account.signed_in(bench.objEngine) and account.activated(bench.objEngine)
    # Signed in, but nobody at this computer allowed remote control.
    bench.enable("remote")
    until(lambda: bench.objEngine.objFeatures.get("remote") is not None)
    time.sleep(1)
    assert not site.named("report")
    account.allow(bench.objEngine, blnAllowed=True)
    until(lambda: site.named("report"))


@pytest.mark.parametrize(("status", "words"), [(403, "refused"), (410, "too long"), (429, "Wait a while"), (500, "500")])
def test_a_sign_in_that_ends_says_why(bench: Bench, site: Site, status: int, words: str) -> None:
    objCode = account.ask_code(bench.objEngine)
    site.dicStatus["pair/look"] = status
    with pytest.raises(talk.RemoteError, match=words):
        talk.look_code(objCode)
    site.dicErrors["pair/look"] = "Words\nfrom the <b>website</b>\u202e."
    with pytest.raises(talk.RemoteError, match=r"Words from the <b>website</b>\.$"):
        talk.look_code(objCode)


def test_remote_control_waits_for_the_website(bench: Bench, site: Site) -> None:
    site.dicMe["remote"] = False
    sign_in(bench, site)
    account.allow(bench.objEngine, blnAllowed=True)
    until(lambda: bench.objEngine.objFeatures.get("remote") is not None)
    assert "cannot control this app yet" in bench.objEngine.objFeatures.get("remote").strProblem
    time.sleep(0.5)
    assert not site.named("report")
    site.dicMe["remote"] = True
    assert account.look(bench.objEngine, blnAll=True)
    until(lambda: site.named("report"))


def test_another_account_needs_its_own_yes(bench: Bench, site: Site) -> None:
    connect(bench, site)
    account.leave(bench.objEngine, account.SIGN_IN)
    site.dicMe["account"] = "Somebody else"
    sign_in(bench, site)
    bench.enable("remote")
    until(lambda: bench.objEngine.objFeatures.get("remote") is not None)
    intCount = len(site.named("report"))
    time.sleep(1)
    assert len(site.named("report")) == intCount
    assert "not allowed" in bench.objEngine.objFeatures.get("remote").strProblem


def test_signed_out_on_the_website(bench: Bench, site: Site) -> None:
    sign_in(bench, site)
    site.dicStatus["me"], site.dicErrors["me"] = 401, "Your password was changed."
    account.look(bench.objEngine, blnAll=True)
    assert not account.signed_in(bench.objEngine) and not account.token(bench.objEngine, account.SIGN_IN)
    assert bench.objEngine.settings.objRemote.strEnded == "Your password was changed."


def test_a_blocked_account_keeps_its_token(bench: Bench, site: Site) -> None:
    connect(bench, site)
    site.dicStatus["me"], site.dicErrors["me"] = 403, "You are blocked until Friday."
    assert account.look(bench.objEngine, blnAll=True)
    assert account.token(bench.objEngine, account.SIGN_IN) == TOKEN
    until(lambda: bench.objEngine.objFeatures.get("remote").strProblem == "You are blocked until Friday.")
    site.dicStatus.clear()
    account.look(bench.objEngine, blnAll=True)
    until(lambda: not bench.objEngine.objFeatures.get("remote").strProblem)


# Product keys


@pytest.mark.parametrize(
    ("status", "words"),
    [(404, "not right"), (409, "another computer"), (410, "taken back"), (429, "Wait a while"), (500, "500")],
)
def test_refused_keys_say_why(bench: Bench, site: Site, status: int, words: str) -> None:
    site.dicStatus["activate"] = status
    with pytest.raises(talk.RemoteError, match=words):
        account.use_key(bench.objEngine, KEY)
    assert not account.has_key(bench.objEngine)


def test_a_key_activates_and_signs_nobody_in(bench: Bench, site: Site) -> None:
    account.use_key(bench.objEngine, " 7kq2m xh4pd ")
    dicSent = site.named("activate")[0]
    assert set(dicSent) == {"key", "machine", "computer", "version"}
    assert dicSent["key"] == "7kq2m xh4pd"
    assert account.activated(bench.objEngine) and not account.signed_in(bench.objEngine)
    bench.enable("remote")
    time.sleep(1)
    assert not site.named("report")
    # Both can be there, and each has its own token.
    sign_in(bench, site)
    assert account.token(bench.objEngine, account.KEY) == KEY_TOKEN
    assert account.leave(bench.objEngine, account.SIGN_IN)
    assert site.named("leave") == [{"token": TOKEN}]
    assert account.activated(bench.objEngine) and account.token(bench.objEngine, account.KEY) == KEY_TOKEN


def test_a_key_that_was_taken_back(bench: Bench, site: Site) -> None:
    account.use_key(bench.objEngine, KEY)
    site.dicStatus["activate/look"], site.dicErrors["activate/look"] = 410, "The owner took this key back."
    account.look(bench.objEngine, blnAll=True)
    assert not account.has_key(bench.objEngine) and not account.token(bench.objEngine, account.KEY)
    assert account.describe(bench.objEngine.settings.objRemote.objKey) == ("The owner took this key back.", "warn")


def test_the_token_is_deleted_when_the_website_is_silent(bench: Bench, site: Site) -> None:
    sign_in(bench, site)
    site.dicStatus["leave"] = 503
    assert account.leave(bench.objEngine, account.SIGN_IN) is False
    assert not account.token(bench.objEngine, account.SIGN_IN)


def test_without_a_password_store_a_closed_file_is_used(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vault, "usable", lambda: False)
    sign_in(bench, site)
    assert account.kept_in_file(bench.objEngine)
    assert account.token(bench.objEngine, account.SIGN_IN) == TOKEN
    pthSecrets = next(bench.objEngine.objPaths.pthRoot.glob("*secret*"))
    assert pthSecrets.stat().st_mode & 0o777 == 0o600
    account.leave(bench.objEngine, account.SIGN_IN)
    assert not account.kept_in_file(bench.objEngine)


# For good, for a while, and without the website


def test_for_good_means_for_good() -> None:
    objSaid = StandingSettings("xKiller", True, 0, dblAnswered=1000.0)
    assert account.counts(objSaid, 1000.0 + 5000 * DAY)
    # Not even a clock that was turned back matters here.
    assert account.counts(objSaid, 1.0)


def test_a_limit_ends_and_comes_back() -> None:
    dblThen = 1_800_000_000.0
    objSaid = StandingSettings("xKiller", True, 30, dblAnswered=dblThen)
    assert account.counts(objSaid, dblThen + 30 * DAY)
    assert not account.counts(objSaid, dblThen + 30.1 * DAY)
    assert account.counts(objSaid, dblThen - 0.9 * DAY)
    assert not account.counts(objSaid, dblThen - 1.1 * DAY)


def test_the_limit_is_told_in_time(bench: Bench, site: Site) -> None:
    site.dicKey["offline_days"] = 30
    account.use_key(bench.objEngine, KEY)
    objOptions = bench.objEngine.settings.objRemote
    dblThen = objOptions.objKey.dblAnswered
    assert account.notices(bench.objEngine, dblThen + 22.9 * DAY) == []
    assert account.notices(bench.objEngine, dblThen + 23.1 * DAY) == [
        "Connect to the internet within 7 days to keep this app activated."
    ]
    assert "within 1 day " in account.notices(bench.objEngine, dblThen + 29.5 * DAY)[0]
    assert "not activated until" in account.notices(bench.objEngine, dblThen + 31 * DAY)[0]
    objOptions.blnOffline = True
    assert account.notices(bench.objEngine, dblThen + 25 * DAY) == [
        "Turn offline mode off for a moment within 5 days to keep this app activated."
    ]
    # Somebody who is signed in for good does not have to care about the key's limit.
    objOptions.blnOffline = False
    sign_in(bench, site)
    assert account.notices(bench.objEngine, dblThen + 31 * DAY) == []


def test_words_from_the_owner_are_shown(bench: Bench, site: Site) -> None:
    site.dicMe["warning"] = "Your subscription\nends on Friday."
    sign_in(bench, site)
    assert account.notices(bench.objEngine) == ["Your subscription ends on Friday."]
    site.dicMe["warning"] = ""
    account.look(bench.objEngine, blnAll=True)
    assert account.notices(bench.objEngine) == []


def test_for_good_is_only_asked_about_with_an_update(bench: Bench, site: Site) -> None:
    from xkpal.core.parts import updater

    sign_in(bench, site)
    account.use_key(bench.objEngine, KEY)
    intAsked, intLooked = len(site.named("me")), len(site.named("activate/look"))
    objWebsite = bench.objEngine.objWebsite
    objWebsite.tick(time.time() + 3 * DAY)
    time.sleep(0.5)
    assert len(site.named("me")) == intAsked and len(site.named("activate/look")) == intLooked
    objUpdates = updater.create(bench.objEngine)
    objUpdates.check()
    assert len(site.named("me")) == intAsked + 1 and len(site.named("activate/look")) == intLooked + 1


def test_a_limit_is_asked_about_every_day(bench: Bench, site: Site) -> None:
    site.dicKey["offline_days"] = 30
    sign_in(bench, site)
    account.use_key(bench.objEngine, KEY)
    intAsked, intLooked = len(site.named("me")), len(site.named("activate/look"))
    for intDay in (1, 2):
        bench.objEngine.objWebsite.tick(time.time() + 1.1 * DAY * intDay)
        until(lambda intDay=intDay: len(site.named("activate/look")) == intLooked + intDay)
    # The account counts for good, so it is left alone.
    assert len(site.named("me")) == intAsked


def test_an_account_that_waits_is_asked_about(bench: Bench, site: Site) -> None:
    site.dicMe["active"] = False
    sign_in(bench, site)
    assert account.signed_in(bench.objEngine) and not account.activated(bench.objEngine)
    assert "Ask the owner" in account.describe(bench.objEngine.settings.objRemote.objAccount)[0]
    site.dicMe["active"] = True
    bench.objEngine.objWebsite.tick(time.time() + 1.1 * DAY)
    until(lambda: account.activated(bench.objEngine))


def test_offline_mode_sends_nothing(bench: Bench, site: Site) -> None:
    site.dicKey["offline_days"] = 30
    account.use_key(bench.objEngine, KEY)
    connect(bench, site)
    bench.objEngine.settings.objRemote.blnOffline = True
    bench.enable("app_updates", "notifications")
    until(lambda: "Offline mode" in bench.objEngine.objFeatures.get("remote").strProblem)
    # A report that was on its way before that may still arrive.
    until(lambda: not any(thrOne.name in ("remote", "website") for thrOne in threading.enumerate()))

    def quiet() -> bool:
        """Says if nothing arrived for a second. On a busy computer the stand-in writes a report down late."""
        intBefore = len(site.lstReceived)
        time.sleep(1)
        return len(site.lstReceived) == intBefore

    until(quiet)
    intCount = len(site.lstReceived)
    bench.objEngine.objWebsite.tick(time.time() + 9 * DAY)
    for fncAsk in (
        lambda: account.ask_code(bench.objEngine),
        lambda: account.use_key(bench.objEngine, KEY),
        lambda: talk.look_account(TOKEN),
    ):
        with pytest.raises(talk.RemoteError, match="Offline mode"):
            fncAsk()
    with pytest.raises(download.DownloadError, match="Offline mode"):
        download.fetch_json(services.SETTINGS)
    # What was activated stays activated.
    account.look(bench.objEngine, blnAll=True)
    assert account.activated(bench.objEngine) and account.signed_in(bench.objEngine)
    time.sleep(1)
    assert len(site.lstReceived) == intCount
    bench.objEngine.settings.objRemote.blnOffline = False
    bench.objEngine.save_settings()
    until(lambda: len(site.lstReceived) > intCount)


# The website's switches


def test_switches_count_until_activated(bench: Bench, site: Site) -> None:
    assert account.works(bench.objEngine, "discord.status")
    site.dicSettings["free"] = {"discord.commands": False, "discord.status": True, "something.else": False}
    bench.enable("discord_bot")
    bench.objEngine.objWebsite.ask_soon()
    until(lambda: not account.works(bench.objEngine, "discord.commands"))
    assert account.works(bench.objEngine, "discord.status") and account.works(bench.objEngine, "discord.alerts")
    assert bench.objEngine.settings.objRemote.dicFree == {"discord.commands": False, "discord.status": True}
    account.use_key(bench.objEngine, KEY)
    assert account.works(bench.objEngine, "discord.commands")


def test_the_owner_can_limit_any_part_or_none(bench: Bench, site: Site) -> None:
    objFeatures = bench.objEngine.objFeatures
    bench.enable("player_log", "world_map", "app_updates")
    bench.objEngine.objWebsite.ask_soon()
    until(lambda: objFeatures.get("player_log") is not None and site.named("settings"))
    # Nothing is limited as long as the owner limits nothing, activated or not.
    assert [strName for strName in free.FREE if not account.works(bench.objEngine, strName)] == [
        "business.customers",
        "business.brand",
    ]
    site.dicSettings["free"] = dict.fromkeys(free.FREE, False)
    bench.objEngine.objWebsite.ask_soon()
    until(lambda: objFeatures.get("player_log") is None)
    assert not objFeatures.is_on("world_map") and objFeatures.get("app_updates") is not None
    # Everything comes back by itself, because the user's own choice was never touched.
    site.dicKey["offline_days"] = 30
    account.use_key(bench.objEngine, KEY)
    until(lambda: objFeatures.get("player_log") is not None)
    bench.objEngine.settings.objRemote.objKey.dblAnswered -= 31 * DAY
    bench.objEngine.objWebsite._dblNext = time.time() + DAY
    until(lambda: objFeatures.get("player_log") is None)


def test_only_the_install_is_asked_about_when_nothing_of_the_website_is_used(bench: Bench, site: Site) -> None:
    bench.objEngine.objWebsite.tick(time.time() + 9 * DAY)
    until(lambda: site.lstReceived)
    time.sleep(0.5)
    assert {strAsked for strAsked, _dicBody in site.lstReceived} == {"settings", "use"}


# The browser comes back


def test_the_doorbell_knows_one_address() -> None:
    objRang = threading.Event()
    objBell = doorbell.open_bell(objRang.set)
    assert objBell is not None
    strBase = f"http://127.0.0.1:{objBell.intPort}"
    for strPath in ("/", "/signed-in/", "/signed-in?token=x", "/../signed-in"):
        with pytest.raises(urllib.error.HTTPError) as objError:
            urllib.request.urlopen(strBase + strPath, timeout=5)
        assert objError.value.code == 404
        objError.value.close()
    assert not objRang.is_set()
    with urllib.request.urlopen(f"{strBase}/signed-in", timeout=5) as objResponse:
        assert objResponse.headers["Cache-Control"] == "no-store"
        assert "default-src 'none'" in objResponse.headers["Content-Security-Policy"]
        assert "You can close this tab" in objResponse.read().decode()
    assert objRang.wait(2)
    objBell.close()

    def closed() -> bool:
        """Says if nobody answers there any more."""
        try:
            urllib.request.urlopen(f"{strBase}/signed-in", timeout=1).close()
        except OSError:
            return True
        return False

    until(closed)


# Remote control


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


def test_a_server_of_another_game_is_told_when_somebody_wants_that(bench: Bench, site: Site, games, tmp_path: Path) -> None:  # noqa: F811
    """It and its ranking go there after one switch. The ranking is only sent again when it changed."""
    objServer = add_standin(games, tmp_path / "mine")
    connect(bench, site)
    assert [dicOne["id"] for dicOne in site.named("report")[0]["servers"]] == ["main"]
    objServer.objOwn.blnWebsite = True
    objServer.objLadder.look([Player("Ann", 5), Player("Bob", 3)], "one", time.time())
    strId = f"game:{objServer.objOwn.strId}"

    def told() -> list[dict]:
        """What was told about it."""
        return [dicOne for dicBody in site.named("report") for dicOne in dicBody["servers"] if dicOne["id"] == strId]

    until(lambda: len(told()) >= 2, 30)
    lstTold = told()
    assert (lstTold[0]["state"], lstTold[0]["game"], lstTold[0]["name"]) == ("down", "minecraft-java", "My world")
    assert [dicOne["name"] for dicOne in lstTold[0]["ranks"]] == ["Ann", "Bob"] and "ranks" not in lstTold[1]
    site.lstOrders = [
        {"id": 31, "server": strId, "do": "start", "text": ""},
        {"id": 32, "server": strId, "do": "save", "text": ""},
        {"id": 33, "server": "game:other", "do": "stop", "text": ""},
    ]
    until(lambda: len(results(site)) == 3, 60)
    assert [results(site)[intNumber]["ok"] for intNumber in (31, 32, 33)] == [True, False, False]
    until(lambda: objServer.strState == gameserver.ON, 30)
    site.lstOrders = [{"id": 34, "server": strId, "do": "stop", "text": ""}]
    until(lambda: objServer.strState == gameserver.OFF and 34 in results(site), 60)
    intBefore = len(told())
    objServer.objOwn.blnWebsite = False
    time.sleep(1)
    intCount = len(site.named("report"))
    until(lambda: len(site.named("report")) > intCount + 1, 30)
    assert len(told()) <= intBefore + 2, "it is told no more"


def test_a_hacked_website_controls_nothing(bench: Bench, site: Site) -> None:
    """Whoever took the website over could send orders, so the app stops asking for them at once, and stays away."""
    connect(bench, site)
    bench.objEngine.objWebsite.go_dark("It offered an update from another website.")
    until(lambda: "hacked" in bench.objEngine.objFeatures.get("remote").strProblem)
    site.lstOrders = [{"id": 12, "server": "main", "do": "start", "text": ""}]
    site.lstReceived.clear()
    # The same feature turned off and on again, or the app started again, changes nothing about it.
    bench.objEngine.objFeatures.get("remote").reload()
    bench.objEngine.objWebsite.tick(time.time() + 60)
    time.sleep(1.5)
    assert not site.lstReceived
    assert bench.objEngine.objProcess.find() is None
    assert "hacked" in bench.objEngine.objFeatures.get("remote").strProblem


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
    # The website notes a report before it answers. The order has to be here before it breaks, or it never comes.
    until(lambda: (objPart := bench.objEngine.objFeatures.get("remote")) and objPart.blnConnected)
    site.dicStatus["report"] = 500
    # After each failure the app waits longer: 20, 40, then 80 seconds. On a slow computer the backup can miss the first two.
    until(lambda: 20 in results(site), 200)
    objRuntime = bench.objEngine.objFeatures.get("remote")
    until(lambda: not objRuntime.blnConnected)
    assert objRuntime._lstUnsent == [20]
    varSaved = json.loads((bench.objEngine.objPaths.pthRoot / "remote-orders.json").read_text())
    assert "20" in varSaved
    site.dicStatus.clear()
    objRuntime._report()
    assert objRuntime._lstUnsent == []


def test_signed_out_while_it_runs(bench: Bench, site: Site) -> None:
    connect(bench, site)
    site.dicStatus["report"] = 401
    until(lambda: not bench.objEngine.settings.dicFeatures["remote"])
    until(lambda: "Signed out" in bench.titles())
    assert not account.token(bench.objEngine, account.SIGN_IN)
    assert not account.signed_in(bench.objEngine)
    assert "signed out" in bench.objEngine.settings.objRemote.strEnded


def test_signing_out_tells_the_website(bench: Bench, site: Site) -> None:
    connect(bench, site)
    assert account.leave(bench.objEngine, account.SIGN_IN)
    assert site.named("leave") == [{"token": TOKEN}]
    assert not account.token(bench.objEngine, account.SIGN_IN)
    until(lambda: bench.objEngine.objFeatures.get("remote") is None)
    intCount = len(site.named("report"))
    time.sleep(6)
    assert len(site.named("report")) == intCount


def test_secrets_never_leave_or_get_written(bench: Bench, site: Site) -> None:
    bench.objEngine.settings.objRemote.intWarnMinutes = 0
    bench.up()
    account.use_key(bench.objEngine, KEY)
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
            assert KEY_TOKEN.encode() not in bytData, pthLocation
            assert KEY.encode() not in bytData, pthLocation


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

    def pause(dblSeconds: float, objHalt: threading.Event) -> None:
        lstPauses.append(dblSeconds)
        if len(lstPauses) == 7:
            objHalt.set()

    site.dicStatus["report"] = 503
    monkeypatch.setattr(objRuntime, "_pause", pause)
    objRuntime._run(threading.Event())
    assert lstPauses == [20, 40, 80, 160, 300, 300, 300]
