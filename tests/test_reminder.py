"""Reminding a business of its license, in the app, in the game and on the website, and clearing a false alarm."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from conftest import Bench, spin, until, words
from site_standin import KEY, Site
from test_license import Maker, maker  # noqa: F401 - a fixture
from test_site_server import Open
from xkpal.core import account, identity, reminder, usage
from xkpal.core.engine import Engine
from xkpal.core.engine.states import Busy
from xkpal.core.paths import AppPaths
from xkpal.ui.license import Reminding, report
from xkpal.ui.widgets import Ask
from xkpal.ui.window import Window

DAY = 86400


@pytest.fixture(autouse=True)
def _private(monkeypatch: pytest.MonkeyPatch) -> None:
    """A computer at home, whatever the one is that runs the tests."""
    monkeypatch.setattr(usage, "managed", lambda: False)
    monkeypatch.setattr(usage, "renting_panel", lambda: False)


def days_pass(bench: Bench, dblDays: float) -> None:
    """Moves the last reminder back, and lets the app look again."""
    bench.objEngine.settings.objUse.dblReminded -= dblDays * DAY
    bench.objEngine.objReminder._count(time.time())


def ask(bench: Bench) -> bool:
    """Asks the website in its turn, as the app does, so that no earlier question is still on its way."""
    with bench.objEngine.objWebsite._lckLooking:
        return bench.objEngine.objUsage.ask()


def activation(bench: Bench) -> None:
    """The website's owner wants installs to activate themselves."""
    bench.objEngine.settings.objRemote.blnActivation = True


def rents(bench: Bench, strText: str = "Servers for rent") -> None:
    """The app finds a sign of a business."""
    bench.objEngine.settings.objMessages.lstLines.append(strText)
    bench.objEngine.objUsage.look()
    bench.objEngine.objReminder._count(time.time())


def test_playing_for_fun_is_never_reminded(bench: Bench) -> None:
    objReminder = bench.objEngine.objReminder
    bench.objEngine.objUsage.look()
    objReminder._count(time.time())
    assert not (objReminder.needed or objReminder.public or objReminder.notice or objReminder.reported)
    assert not bench.objEngine.settings.objUse.intReminders


def test_it_comes_more_and_more_often(bench: Bench) -> None:
    objReminder, objUse = bench.objEngine.objReminder, bench.objEngine.settings.objUse
    activation(bench)
    rents(bench)
    # The first one is only for the owner, and says why it is there.
    assert objReminder.notice == f"{usage.RENT.strReason} {reminder.WORDS}"
    assert not (objReminder.public or objReminder.reported or objUse.blnPlayersRead)
    for intDays in (30, 20, 10, 1, 1):
        objReminder.read()
        assert not objReminder.notice
        days_pass(bench, intDays - 0.5)
        assert not objReminder.notice
        days_pass(bench, 0.6)
        assert "can be blocked" in objReminder.notice and objReminder.public and objUse.blnPlayersRead
        assert objReminder.reported
    assert objUse.intReminders == 6
    # Visitors do not read it for longer than a day.
    objUse.dblReminded -= 1.1 * DAY
    assert not objReminder.public
    # Taking the text away and putting it back does not begin the count again.
    intBefore = objUse.intReminders
    bench.objEngine.settings.objMessages.lstLines.clear()
    bench.objEngine.objUsage.look()
    objReminder._count(time.time())
    assert not objReminder.notice and objUse.intReminders == intBefore


def test_five_days_in_a_row_are_reported_as_ignored(bench: Bench, site: Site) -> None:
    objReminder, objUse = bench.objEngine.objReminder, bench.objEngine.settings.objUse
    activation(bench)
    rents(bench)
    # At first the website hears no more from a business than from anybody else.
    assert ask(bench)
    assert not set(site.named("use")[-1]) & {"signs", "reports", "reminders", "ignored"}
    for intDays in (30, 20, 10):
        objReminder.read()
        days_pass(bench, intDays + 0.1)
    assert ask(bench) and not objUse.intClosed
    assert site.named("use")[-1]["signs"] == ["rent"] and site.named("use")[-1]["reminders"] == 4
    for _ in range(3):
        objReminder.read()
        days_pass(bench, 1.1)
    assert objUse.intClosed == 2
    # A day when nobody saw it is not a day when somebody ignored it.
    days_pass(bench, 1.1)
    assert not objUse.intClosed
    for _ in range(reminder.IGNORED):
        assert not objReminder.ignored
        objReminder.read()
        objReminder.read()
        days_pass(bench, 1.1)
    assert objReminder.ignored
    ask(bench)
    assert site.named("use")[-1]["ignored"] is True


def test_a_license_ends_it(bench: Bench, maker: Maker) -> None:  # noqa: F811
    objReminder, objUse = bench.objEngine.objReminder, bench.objEngine.settings.objUse
    rents(bench)
    days_pass(bench, 31)
    account.use_key(bench.objEngine, maker.key())
    assert not objReminder.notice and not objReminder.public and not objReminder.reported
    objReminder._count(time.time())
    assert not objUse.intReminders and not objUse.blnPlayersRead


def test_players_read_it_once_each_time(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine = bench.objEngine
    lstSaid: list[str] = []
    monkeypatch.setattr(type(objEngine), "say", lambda _objEngine, strText: lstSaid.append(strText))
    rents(bench)
    days_pass(bench, 31)
    assert not lstSaid
    objEngine.start_server()
    until(lambda: objEngine.objSnapshot.objMetrics and objEngine.objSnapshot.objMetrics.intPlayers)
    objEngine.objReminder._dblNext = 0.0
    until(lambda: lstSaid)
    until(lambda: not objEngine.settings.objUse.blnPlayersRead)
    objEngine.objReminder.tick(time.time() + 3600)
    assert lstSaid == [reminder.WORDS]


# False alarms


def test_the_owner_of_the_website_decides_about_a_false_alarm(bench: Bench, site: Site) -> None:
    objEngine, objUsage, objReminder = bench.objEngine, bench.objEngine.objUsage, bench.objEngine.objReminder
    objUse = objEngine.settings.objUse
    activation(bench)
    rents(bench)
    site.strVerdict = "open"
    objUsage.report("  For my clan \n only ")
    # It counts at once, whether the website is there or not.
    assert not objReminder.needed and not objUsage.can_report
    until(lambda: objUse.strVerdict == "open" and not objUse.dicReports)
    dicSent = next(dicBody for dicBody in site.named("use") if "reports" in dicBody)
    assert dicSent == {
        "install": identity.read(objEngine)[0],
        "version": dicSent["version"],
        **{strName: dicSent[strName] for strName in ("computer", "ticket") if strName in dicSent},
        "reports": [{"sign": "rent", "text": "Servers for rent"}],
        "note": "For my clan only",
    }
    assert not objReminder.needed
    # He does not agree, so the next reminder comes now, and says so.
    site.strVerdict = "business"
    ask(bench)
    objReminder._count(time.time())
    assert "looked at your report" in objReminder.notice and not objUsage.can_report
    # He looked again.
    site.strVerdict, site.lstCleared = "none", ["rent"]
    ask(bench)
    objReminder._count(time.time())
    assert not objReminder.needed and not objReminder.notice and not objUse.intReminders
    # Another sign is another matter.
    rents(bench, "Buy VIP access now at https://bigpals.example/store")
    assert usage.SHOP.strReason in objReminder.notice and objUsage.can_report


def test_a_wrong_choice_is_put_right_without_the_website(bench: Bench, site: Site) -> None:
    objEngine = bench.objEngine
    objEngine.objUsage.choose(usage.BUSINESS)
    assert objEngine.objUsage.signs == [usage.SAID] and objEngine.objUsage.can_report
    objEngine.objUsage.report()
    assert objEngine.settings.objUse.strUse == usage.PERSONAL and not objEngine.objReminder.needed
    assert not objEngine.settings.objUse.dicReports


def test_nothing_is_sent_in_offline_mode_or_with_a_license(bench: Bench, site: Site, maker: Maker) -> None:  # noqa: F811
    objEngine = bench.objEngine
    activation(bench)
    objEngine.settings.objRemote.blnOffline = True
    objEngine.save_settings()
    rents(bench)
    objEngine.objUsage.report()
    intBefore = len(site.named("use"))
    objEngine.objWebsite._dblNext = 0.0
    objEngine.objWebsite.tick(time.time())
    assert not ask(bench) and len(site.named("use")) == intBefore
    # The report waits until then.
    assert objEngine.settings.objUse.dicReports and not objEngine.objReminder.needed
    # The key comes first. The app works on beside this test, and would ask at once if it was online without one.
    account.use_key(objEngine, maker.key())
    objEngine.settings.objRemote.blnOffline = False
    until(lambda: not objEngine.objWebsite._dblNext)
    objEngine.objWebsite.tick(time.time())
    time.sleep(0.3)
    assert len(site.named("use")) == intBefore


def test_every_install_is_activated_at_the_start(bench: Bench, site: Site) -> None:
    objEngine = bench.objEngine
    assert not objEngine.objUsage.standing
    activation(bench)
    objEngine.objWebsite.blnAsked = False
    assert objEngine.objUsage.standing == "Activating…"
    objEngine.objWebsite.first()
    assert objEngine.objWebsite.blnAsked and objEngine.objUsage.standing == "Activated for personal use."
    dicSent = site.named("use")[0]
    assert set(dicSent) - {"computer"} == {"install", "version"}
    # From then on a ticket proves who asks.
    assert ask(bench)
    strInstall, strTicket = identity.read(objEngine)
    assert strInstall == dicSent["install"] and site.named("use")[-1]["ticket"] == strTicket
    # Somebody without it cannot speak for this install, and becomes a new one.
    objEngine.objPaths.install.write_text(f"{strInstall}\n")
    assert ask(bench)
    strOther, strNew = identity.read(objEngine)
    assert strOther != strInstall and strNew and strNew != strTicket
    # A website that does not know the question yet changes nothing.
    site.dicStatus["use"] = 404
    assert ask(bench) and not bench.objEngine.objUsage.blocked


def test_the_website_turns_activation_on_and_off(bench: Bench, site: Site) -> None:
    objEngine = bench.objEngine
    objUse, objWebsite = objEngine.settings.objUse, objEngine.objWebsite
    site.dicSettings["activation"] = False
    objWebsite.first()
    # Off: the switches are read, and no ID of anything is sent. A false alarm simply counts.
    assert site.named("settings") and not site.named("use") and not objEngine.objUsage.standing
    objEngine.settings.objMessages.strWelcome = "Servers for rent, $5 a month"
    objEngine.objUsage.look()
    objUse.intReminders, objUse.intClosed = 7, 9
    assert objEngine.objReminder.needed and not objEngine.objReminder.reported
    objEngine.objUsage.report("nobody reads this")
    assert not objEngine.objReminder.needed and not objUse.dicReports and not objUse.strNote
    # On: every install that asks activates itself, and whatever was closed before does not count against it.
    site.dicSettings["activation"], site.strVerdict = True, "blocked"
    objWebsite.ask_soon()
    until(lambda: objEngine.objUsage.blocked)
    assert set(site.named("use")[0]) >= {"install", "version"} and objUse.intClosed == 0
    # Off again: a block ends with it.
    site.dicSettings["activation"] = False
    objWebsite.ask_soon()
    until(lambda: not objEngine.objUsage.blocked)
    assert objUse.lstReported == ["rent"] and not objUse.dblActivated and not objEngine.objUsage.standing


def test_a_website_without_the_switch_asks_for_nothing(bench: Bench, site: Site) -> None:
    del site.dicSettings["activation"]
    bench.objEngine.objWebsite.first()
    assert site.named("settings") and not site.named("use")


def test_a_blocked_install_starts_nothing_by_itself(bench: Bench, site: Site) -> None:
    bench.objEngine.settings.objServer.blnStartWithApp = True
    bench.objEngine.save_settings()
    bench.close()
    for strVerdict in ("blocked", "none"):
        site.strVerdict = strVerdict
        objEngine = Engine(bench.objEngine.objPaths, dblPoll=0.2)
        lstBegan: list[str] = []
        objEngine.start_server = lambda lstBegan=lstBegan: lstBegan.append("start")
        objEngine.start()
        until(lambda objEngine=objEngine: objEngine.objWebsite.blnAsked)
        time.sleep(1)
        assert objEngine.objUsage.blocked is (strVerdict == "blocked")
        # A blocked install is not called activated.
        assert bool(objEngine.settings.objUse.dblActivated) is (strVerdict == "none")
        assert lstBegan == ([] if objEngine.objUsage.blocked else ["start"])
        objEngine.close()


def test_the_mark_of_the_computer_hides_its_real_id(monkeypatch: pytest.MonkeyPatch) -> None:
    identity.computer.cache_clear()
    monkeypatch.setattr(identity, "WINDOWS", False)
    monkeypatch.setattr(identity, "MAC", False)
    monkeypatch.setattr(identity, "_linux", lambda: b"0123456789abcdef0123456789abcdef")
    strMark = identity.computer()
    assert len(strMark) == 32 and strMark != "0123456789abcdef0123456789abcdef" and strMark == identity.computer()
    # Without an ID of its own, a computer sends none.
    identity.computer.cache_clear()
    monkeypatch.setattr(identity, "_linux", lambda: b"")
    assert not identity.computer()
    identity.computer.cache_clear()


def test_the_mainboard_says_who_it_is() -> None:
    bytId = bytes(range(16))
    bytBios = bytes([0, 24, 0, 0]) + bytes(20) + b"Maker\0Version\0\0"
    bytSystem = bytes([1, 27, 1, 0]) + bytes([1, 2, 3, 4]) + bytId + bytes(3) + b"Maker\0\0"
    assert identity.board_id(bytBios + bytSystem) == bytId.hex().encode()
    # A part without words still ends with two empty bytes, and some makers write no ID at all.
    bytBare = bytes([0, 8, 0, 0]) + b"\1\1\1\1" + b"\0\0"
    assert identity.board_id(bytBare + bytSystem) == bytId.hex().encode()
    assert not identity.board_id(bytBare + bytSystem.replace(bytId, b"\xff" * 16))
    for bytWrong in (b"", b"\1", bytes([1, 0, 0, 0]), bytBare, bytes([1, 27, 1, 0, 1])):
        assert not identity.board_id(bytWrong)


def test_every_server_here_is_the_same_install(bench: Bench, tmp_path: Path) -> None:
    strInstall = identity.read(bench.objEngine)[0]
    assert bench.objEngine.objPaths.install.read_text().split()[0] == strInstall == identity.read(bench.objEngine)[0]
    assert AppPaths(Path("/data/servers/Second"), "Second").install == AppPaths(Path("/data")).install
    bench.objEngine.objPaths.install.write_text("nonsense")
    assert len(identity.read(bench.objEngine)[0]) == 36


# Blocking


def test_a_blocked_install_stops_working_but_keeps_everything(bench: Bench, site: Site, maker: Maker) -> None:  # noqa: F811
    objEngine, objUsage = bench.objEngine, bench.objEngine.objUsage
    bench.enable("backups")
    activation(bench)
    objEngine.start_server()
    until(lambda: objEngine.objSnapshot.running and not objEngine.busy)
    site.strVerdict = "blocked"
    assert ask(bench) and objUsage.blocked and objUsage.block.endswith("This install is blocked.")
    until(lambda: objEngine.objFeatures.get("backups") is None)
    for fncWork in (objEngine.start_server, objEngine.restart_server, lambda: objEngine.begin("Work", print)):
        with pytest.raises(Busy, match="blocked"):
            fncWork()
    # The game goes on until somebody stops it, and a backup is always possible.
    assert objEngine.objSnapshot.running
    objEngine.back_up().objFinished.wait(20)
    objEngine.stop_server().objFinished.wait(20)
    assert list(objEngine.backup_folder.iterdir())
    # Without the internet it stays blocked, and says for whom.
    site.dicStatus["use"] = 500
    assert not ask(bench) and objUsage.blocked
    del site.dicStatus["use"]
    site.strBlockedBy = "address"
    ask(bench)
    assert "This IP address is blocked" in objUsage.block
    # A mistake can be reported from there, once.
    assert objUsage.can_report
    objUsage.report("We share the internet")
    ask(bench)
    assert site.named("use")[-1]["reports"] == [{"sign": "block", "text": ""}] and not objUsage.can_report
    # A license counts more than a block.
    account.use_key(objEngine, maker.key())
    assert not objUsage.blocked
    account.leave(objEngine, account.KEY)
    assert objUsage.blocked
    site.strVerdict = "none"
    ask(bench)
    until(lambda: objEngine.objFeatures.get("backups") is not None)
    assert "block" not in objEngine.settings.objUse.lstReported


# The window


def test_the_window_reminds_once(window: Window, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine = window.objEngine
    lstShown: list[Reminding] = []
    lstPress = ["btnBack", "btnFalse", "btnGo"]

    def answer(objAsk: Reminding) -> int:
        """Presses the next button."""
        lstShown.append(objAsk)
        getattr(objAsk, lstPress[0]).click()
        return objAsk.result()

    monkeypatch.setattr(Reminding, "exec", answer)
    monkeypatch.setattr(type(window), "needs_setup", False)
    objEngine.settings.objRemote.blnActivation = True
    objEngine.settings.objMessages.lstLines.append("Servers for rent")
    objEngine.objUsage.look()
    objEngine.objReminder._count(time.time())
    window._refresh()
    spin(lambda: lstShown)
    assert reminder.WORDS in words(lstShown[0]) and not objEngine.objReminder.notice
    window._refresh()
    spin(lambda: not window._blnReminding)
    assert len(lstShown) == 1
    # Looking at the report and leaving it is the same as closing.
    lstPress.pop(0)
    lstNotes: list[str | None] = [None, "For my clan"]
    monkeypatch.setattr(Ask, "words", lambda *_varAsked, **_dicMore: lstNotes.pop(0))
    for intShown in (2, 3):
        objEngine.settings.objUse.dblReminded = 1.0
        objEngine.objReminder._count(time.time())
        window._refresh()
        spin(lambda intShown=intShown: len(lstShown) == intShown and not window._blnReminding)
        assert not objEngine.objReminder.notice
    assert objEngine.settings.objUse.strNote == "For my clan" and not objEngine.objReminder.needed


def test_nobody_is_asked_what_to_send_when_nothing_is_sent(window: Window, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine = window.objEngine
    monkeypatch.setattr(Ask, "words", lambda *_varAsked, **_dicMore: pytest.fail("There is nothing to ask"))
    objEngine.settings.objMessages.lstLines.append("Servers for rent")
    objEngine.objUsage.look()
    assert report(window) and not objEngine.objUsage.signs and not objEngine.settings.objUse.dicReports


def test_a_blocked_install_has_one_page(window: Window) -> None:
    objEngine = window.objEngine
    window.open("players")
    assert window.wgtSide.isVisible()
    objEngine.settings.objUse.strVerdict = "blocked"
    window._refresh()
    assert not window.wgtSide.isVisible() and not window.wgtTop.isVisible()
    assert "This install is blocked" in words(window.page)
    window.open("world")
    window.page.refresh()
    assert "Ask to be unblocked" in words(window.page)
    objEngine.settings.objUse.lstReported.append("block")
    window.page.refresh()
    assert "waiting for an answer" in words(window.page) and "Ask to be unblocked" not in words(window.page)
    objEngine.settings.objUse.strVerdict = ""
    window._refresh()
    assert window.wgtSide.isVisible() and window.strCurrent == "dashboard" and "blocked" not in words(window.page)


# The website and the control panel


def test_the_website_shows_it(bench: Bench, tmp_path: Path) -> None:
    objOpen = Open(bench, tmp_path)
    objVisitor = objOpen.browser()
    strMark = f'"reminder": "{reminder.WORDS}"'
    assert strMark not in objVisitor.whole("GET", "/").read().decode()
    rents(bench)
    assert strMark not in objVisitor.whole("GET", "/").read().decode()
    days_pass(bench, 31)
    assert strMark in objVisitor.whole("GET", "/").read().decode()


def test_the_control_panel_reminds_and_takes_the_key(bench: Bench, tmp_path: Path, maker: Maker) -> None:  # noqa: F811
    objOpen = Open(bench, tmp_path)
    objEngine = bench.objEngine
    objOwner, objAdmin = objOpen.browser("owner"), objOpen.browser("admin")
    assert objOwner.ask("GET", "/api/me")[1]["license"] is None
    rents(bench)
    assert objOwner.ask("GET", "/api/me")[1]["license"]["sent"] is False
    activation(bench)
    dicRead = objOwner.ask("GET", "/api/me")[1]["license"]
    assert reminder.WORDS in dicRead["words"] and dicRead["report"] is True and dicRead["sent"] is True
    assert objAdmin.ask("GET", "/api/me")[1]["license"] is None
    assert objAdmin.ask("POST", "/api/license/report", {"note": ""})[0] == 403
    assert objOwner.ask("POST", "/api/license/read", {})[0] == 200
    assert objOwner.ask("GET", "/api/me")[1]["license"] is None
    days_pass(bench, 31)
    assert objOwner.ask("POST", "/api/license/report", {"note": "For my clan"})[0] == 200
    assert objEngine.settings.objUse.strNote == "For my clan" and not objEngine.objReminder.needed
    assert objOwner.ask("POST", "/api/license/report", {"note": ""})[0] == 400
    objEngine.objUsage.choose(usage.BUSINESS)
    intStatus, dicSaid = objOwner.ask("POST", "/api/license/use", {"key": Maker().key()})
    assert intStatus == 400 and "not right" in dicSaid["problem"]
    assert objOwner.ask("POST", "/api/license/use", {"key": maker.key()})[0] == 200
    assert not objEngine.objReminder.needed


def test_a_key_of_the_website_ends_it_too(bench: Bench, site: Site) -> None:
    bench.objEngine.objUsage.choose(usage.BUSINESS)
    account.use_key(bench.objEngine, KEY)
    assert not bench.objEngine.objReminder.needed
