"""What is free: the list that comes with the app, the switches on the owner's website, and what somebody sees then."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, spin, until, words
from site_standin import KEY, Site
from test_site_server import Open
from xkpal.core import account, commercial, free, ownfiles
from xkpal.core.paths import asset
from xkpal.core.process import LaunchError
from xkpal.core.versions import Version


def ask(bench: Bench, site: Site, **dicFree: bool) -> None:
    """The owner turns switches, and the app asks."""
    site.dicSettings["free"] = {strName.replace("__", "."): blnFree for strName, blnFree in dicFree.items()}
    assert bench.objEngine.objWebsite.ask_now()


def said(bench: Bench) -> list[tuple[str, str]]:
    """What the app announced about the parts, oldest first."""
    setTitles = {"Free for everybody now", "Moved to the commercial license", "Disabled for everybody", "Works again"}
    return [(objEvent.strTitle, objEvent.strDetail) for objEvent in bench.lstEvents if objEvent.strTitle in setTitles]


# The list


def test_the_file_names_every_part_once() -> None:
    dicListed = json.loads(asset("free.json").read_text(encoding="utf-8"))
    assert list(dicListed) == list(free.FREE)
    assert all(isinstance(blnFree, bool) for blnFree in dicListed.values())
    # Whoever installs the app today gets all of it, except what is for businesses.
    assert [strName for strName, blnFree in dicListed.items() if not blnFree] == ["business.customers", "business.brand"]
    assert all(
        re.fullmatch(r"[a-z0-9._-]{2,41}", strName) and len(strTitle) <= 80 for strName, strTitle in free.FREE.items()
    )


def test_nobody_is_shut_out_of_an_own_server() -> None:
    setNever = {"dashboard", "setup", "about", "settings", "remote", "updates"}
    assert not setNever & set(free.PAGES) and "part.app_updates" not in free.FREE


def test_every_page_with_a_switch_exists() -> None:
    from xkpal.core.site.host import PAGES as SITE
    from xkpal.ui import pages

    setKnown = {*(objEntry.strId for objEntry in pages.PAGES), *(strPage for strPage, _strTitle in SITE)}
    assert set(free.PAGES) <= setKnown


# The website decides


def test_the_website_counts_more_than_the_file(bench: Bench, site: Site) -> None:
    objEngine = bench.objEngine
    assert account.works(objEngine, "page.players") and not commercial.may_use(objEngine, "customers")
    ask(bench, site, page__players=False, business__customers=True)
    assert not account.works(objEngine, "page.players") and commercial.may_use(objEngine, "customers")
    # It is free for everybody now, so using it is no sign of a business and needs no reminder.
    bench.enable("servers", "site", "customers")
    until(lambda: objEngine.objFeatures.get("customers") is not None)
    assert not objEngine.objUsage.signs and commercial.covered(objEngine)
    ask(bench, site)
    assert account.works(objEngine, "page.players") and not commercial.covered(objEngine)


def test_an_old_name_does_not_open_the_business_parts(bench: Bench, site: Site) -> None:
    ask(bench, site, part__customers=True)
    assert not commercial.may_use(bench.objEngine, "customers")


def test_whoever_loses_a_part_reads_about_it_once(bench: Bench, site: Site) -> None:
    bench.enable("backups")
    ask(bench, site, part__backups=False, part__sleep=False, page__world=False)
    lstSaid = [objEvent for objEvent in bench.lstEvents if objEvent.strTitle == "Moved to the commercial license"]
    # What was never turned on is not missed.
    assert [objEvent.strDetail for objEvent in lstSaid] == ["Scheduled backups, World settings."]
    ask(bench, site, part__backups=False, part__sleep=False, page__world=False)
    assert bench.titles().count("Moved to the commercial license") == 1
    until(lambda: bench.objEngine.objFeatures.get("backups") is None)
    ask(bench, site)
    assert bench.titles().count("Free for everybody now") == 1
    until(lambda: bench.objEngine.objFeatures.get("backups") is not None)


def test_a_license_opens_everything(bench: Bench, site: Site) -> None:
    ask(bench, site, **{strName.replace(".", "__"): False for strName in free.FREE})
    assert free.closed_pages(bench.objEngine) == set(free.PAGES)
    account.use_key(bench.objEngine, KEY)
    assert free.closed_pages(bench.objEngine) == set()


def test_older_versions_can_need_a_license(bench: Bench, site: Site) -> None:
    ask(bench, site, tool__versions=False)
    with pytest.raises(LaunchError, match="commercial license"):
        bench.objEngine.fetch_version("1234567890")


# What somebody sees


def test_a_page_that_is_not_free_says_so(bench: Bench, site: Site, window: Any) -> None:
    window.open("backups")
    assert account.NOT_FREE not in words(window)
    site.dicSettings["why"] = {"page.backups": "It pays for the server."}
    ask(bench, site, page__backups=False)
    # It changes while somebody looks at it, and says first that it moved, and why.
    spin(lambda: f"{account.MOVED} It pays for the server." in words(window))
    window.open("dashboard")
    window.open("backups")
    assert account.MOVED in words(window) and account.NOT_FREE not in words(window)
    next(btnOne for btnOne in _buttons(window) if btnOne.text() == "Close" and btnOne.isVisible()).click()
    assert account.NOT_FREE in words(window) and "It pays for the server." not in words(window)
    assert "Open backups" in words(window) and window.strCurrent.partition(":")[0] == "backups"
    window.open("dashboard")
    assert account.NOT_FREE not in words(window)
    window.open("backups")
    assert account.NOT_FREE in words(window)
    ask(bench, site)
    spin(lambda: account.NOT_FREE not in words(window))


def test_the_control_panel_follows_too(bench: Bench, site: Site, tmp_path: Path) -> None:
    objBrowser = Open(bench, tmp_path).browser("admin")
    assert objBrowser.ask("GET", "/api/backups")[0] == 200
    assert not objBrowser.ask("GET", "/api/me")[1]["closed"]
    ask(bench, site, page__backups=False)
    assert objBrowser.ask("GET", "/api/backups")[0] == 403
    dicMe = objBrowser.ask("GET", "/api/me")[1]
    assert "backups" in dicMe["pages"]
    assert dicMe["closed"] == {"backups": {"now": account.NOT_FREE, "first": account.MOVED}}
    account.close_moved(bench.objEngine, "page.backups")
    assert objBrowser.ask("GET", "/api/me")[1]["closed"] == {"backups": {"now": account.NOT_FREE, "first": ""}}
    ask(bench, site)
    assert objBrowser.ask("GET", "/api/backups")[0] == 200


# Asking on demand, and changes to the app itself


def test_somebody_can_ask_at_any_time(bench: Bench, site: Site, window: Any) -> None:
    window.open("about")
    site.strVerdict = "blocked"
    next(btnOne for btnOne in _buttons(window) if btnOne.text() == "Check activation").click()
    spin(lambda: bench.objEngine.objUsage.blocked)
    site.strVerdict = "none"
    spin(lambda: any(btnOne.text() == "Check again" for btnOne in _buttons(window)))
    next(btnOne for btnOne in _buttons(window) if btnOne.text() == "Check again").click()
    spin(lambda: not bench.objEngine.objUsage.blocked)


def _buttons(wgtInside: Any) -> list[Any]:
    """Every button that can be pressed now."""
    from PySide6.QtWidgets import QAbstractButton

    return [btnOne for btnOne in wgtInside.findChildren(QAbstractButton) if btnOne.isVisible()]


def test_offline_mode_asks_nothing(bench: Bench, site: Site) -> None:
    bench.objEngine.settings.objRemote.blnOffline = True
    bench.objEngine.save_settings()
    intBefore = len(site.lstReceived)
    assert not bench.objEngine.objWebsite.ask_now()
    assert len(site.lstReceived) == intBefore


@pytest.fixture
def published(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small app with its list, as a release has it."""
    pthApp = tmp_path / "xkpal"
    for strName, strText in {"core/a.py": "one\n", "core/b.py": "two\n", "assets/c.json": "{}\n"}.items():
        (pthApp / strName).parent.mkdir(parents=True, exist_ok=True)
        (pthApp / strName).write_bytes(strText.encode())
    (pthApp / "assets" / ownfiles.LIST).write_text(json.dumps(ownfiles.fingerprints(pthApp)))
    fncLook: Callable[..., ownfiles.Look] = ownfiles.look
    monkeypatch.setattr(ownfiles, "look", lambda **dicMore: fncLook(pthApp / "assets" / ownfiles.LIST, **dicMore))
    return pthApp


def test_changes_to_the_app_are_found(published: Path) -> None:
    objWhole = ownfiles.look()
    assert objWhole.blnPublished and not objWhole.tupChanged
    # Another way to end a line, and what Python writes by itself, are no change.
    (published / "core/a.py").write_bytes(b"one\r\n")
    (published / "core/__pycache__").mkdir()
    (published / "core/__pycache__/a.pyc").write_bytes(b"x")
    assert ownfiles.look() == objWhole
    (published / "core/a.py").write_text("changed\n")
    (published / "core/b.py").unlink()
    (published / "core/new.py").write_text("more\n")
    objNow = ownfiles.look()
    assert objNow.tupChanged == ("core/a.py", "core/b.py", "core/new.py") and objNow.strSeal != objWhole.strSeal


def test_the_source_has_nothing_to_compare() -> None:
    assert ownfiles.look() == ownfiles.Look()


def test_the_website_hears_of_changes_only_with_activation(bench: Bench, site: Site, window: Any, published: Path) -> None:
    site.dicSettings["activation"] = False
    assert bench.objEngine.objWebsite.ask_now()
    site.lstReceived.clear()
    (published / "core/a.py").write_text("changed\n")
    assert bench.objEngine.objWebsite.ask_now() and not site.named("use")
    # Whoever looks at About sees it either way, for example after a damaged update.
    window.open("about")
    spin(lambda: "This copy was changed: core/a.py." in words(window))
    site.dicSettings["activation"] = True
    assert bench.objEngine.objWebsite.ask_now()
    dicSent = site.named("use")[-1]
    assert dicSent["changed"] == ["core/a.py"] and dicSent["seal"] == ownfiles.look().strSeal
    assert dicSent["code"] == ownfiles.look().strCode
    # What happens next is decided by the website alone.
    assert not bench.objEngine.objUsage.blocked


def test_only_the_code_counts_as_code(published: Path) -> None:
    objWhole = ownfiles.look()
    (published / "assets/c.json").write_text('{"color": "red"}\n')
    assert ownfiles.look().strCode == objWhole.strCode and ownfiles.look().tupChanged == ("assets/c.json",)
    (published / "core/a.py").write_text("changed\n")
    assert ownfiles.look().strCode != objWhole.strCode


def test_a_changed_copy_is_blocked_until_it_is_the_original_again(
    bench: Bench, site: Site, window: Any, published: Path
) -> None:
    objEngine = bench.objEngine
    (published / "core/a.py").write_text("changed\n")
    site.strVerdict, site.strWhy = "blocked", "changed"
    assert objEngine.objWebsite.ask_now() and objEngine.objUsage.blocked
    spin(lambda: "The code of this copy was changed" in words(window))
    assert "This copy was changed: core/a.py." in words(window)
    lstShown = [btnOne.text() for btnOne in _buttons(window.page)]
    assert "Repair the app" in lstShown and "Ask to be unblocked" in lstShown
    # Somebody asks to be unblocked. The note arrives, and so does the answer.
    objEngine.objUsage.report("I only changed a color")
    assert objEngine.objWebsite.ask_now()
    dicSent = site.named("use")[-1]
    assert dicSent["reports"][0]["sign"] == "block" and dicSent["note"] == "I only changed a color"
    window.page.refresh()
    assert "waiting for an answer" in words(window.page)
    site.blnRefused = True
    assert objEngine.objWebsite.ask_now()
    window.page.refresh()
    assert "It stays blocked." in words(window.page)
    # The original is back, and the website sees it.
    (published / "core/a.py").write_text("one\n")
    site.strVerdict, site.strWhy = "none", ""
    assert objEngine.objWebsite.ask_now() and not objEngine.objUsage.blocked
    assert "changed" not in site.named("use")[-1] or not site.named("use")[-1]["changed"]


def test_a_list_that_was_changed_as_well(published: Path) -> None:
    strRight = ownfiles.look().strSeal
    (published / "core/a.py").write_text("changed\n")
    (published / "assets" / ownfiles.LIST).write_text(json.dumps(ownfiles.fingerprints(published)))
    assert not ownfiles.look().tupChanged
    assert ownfiles.look(strPublished=strRight).tupChanged == (f"assets/{ownfiles.LIST}",)


def test_a_release_brings_its_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import zipfile

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "tools"))
    import build_app

    monkeypatch.setattr(build_app, "OUT", tmp_path)
    build_app.make_package()
    with zipfile.ZipFile(next(tmp_path.glob("*.zip"))) as filArchive:
        filArchive.extractall(tmp_path / "out")
    pthList = next((tmp_path / "out").rglob(ownfiles.LIST))
    objLook = ownfiles.look(pthList)
    assert objLook.blnPublished and not objLook.tupChanged
    dicAbout = json.loads((tmp_path / "palworld-manager.json").read_text(encoding="utf-8"))
    assert dicAbout["any"]["seal"] == objLook.strSeal
    assert dicAbout["usual"] == free.usual() and set(dicAbout["free"]) == set(free.FREE)
    sys.modules.pop("build_app", None)


def test_a_switch_says_that_its_part_is_not_free(bench: Bench, site: Site, window: Any) -> None:
    window.open("automation")
    assert account.NOT_FREE not in words(window)
    ask(bench, site)
    ask(bench, site, part__scheduled_restart=False)
    window.open("dashboard")
    window.open("automation")
    assert account.MOVED in words(window)
    account.close_moved(bench.objEngine, "part.scheduled_restart")
    window.open("dashboard")
    window.open("automation")
    assert account.NOT_FREE in words(window) and account.MOVED not in words(window)


# What everybody hears


def test_everybody_hears_about_a_change(bench: Bench, site: Site) -> None:
    ask(bench, site)
    assert not said(bench)
    # Nobody here uses either of them, and still everybody is told, with the owner's reason.
    site.dicSettings["why"] = {"part.sleep": "It is part of  the license from today."}
    ask(bench, site, part__sleep=False, part__theme_days=False)
    assert said(bench) == [
        ("Moved to the commercial license", "Sleep when empty. It is part of the license from today."),
        ("Moved to the commercial license", "Theme days."),
    ]
    ask(bench, site, part__sleep=False, part__theme_days=False)
    assert len(said(bench)) == 2
    site.dicSettings["why"] = {}
    ask(bench, site)
    assert said(bench)[2:] == [("Free for everybody now", "Sleep when empty, Theme days.")]


def test_a_disabled_part_stops_for_everybody(bench: Bench, site: Site, window: Any) -> None:
    objEngine = bench.objEngine
    bench.enable("sleep")
    account.use_key(objEngine, KEY)
    ask(bench, site)
    until(lambda: objEngine.objFeatures.get("sleep") is not None)
    site.dicSettings |= {"disabled": ["part.sleep", "page.world"], "why": {"part.sleep": "It fails with Palworld 1.2."}}
    ask(bench, site)
    # A license does not help here, and what was turned on stays turned on.
    until(lambda: objEngine.objFeatures.get("sleep") is None)
    assert objEngine.settings.dicFeatures["sleep"]
    assert account.refusal(objEngine, "part.sleep") == f"{account.DISABLED} It fails with Palworld 1.2."
    assert ("Disabled for everybody", "Sleep when empty. It fails with Palworld 1.2.") in said(bench)
    window.open("world")
    assert account.DISABLED in words(window) and "Product key" not in words(window)
    site.dicSettings |= {"disabled": [], "why": {}}
    ask(bench, site)
    until(lambda: objEngine.objFeatures.get("sleep") is not None)
    assert said(bench)[-1] == ("Works again", "Sleep when empty, World settings.")


def test_a_part_works_again_when_the_website_is_gone(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.dicSettings["disabled"] = ["part.sleep", "part.app_updates", 7]
    ask(bench, site)
    assert free.disabled(bench.objEngine) == {"part.sleep"}
    dblNow = time.time()
    monkeypatch.setattr(time, "time", lambda: dblNow + 15 * 86400)
    assert not free.disabled(bench.objEngine)


def test_disabled_for_some_versions_only(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine = bench.objEngine
    site.dicSettings["disabled"] = [
        {"name": "part.sleep", "palworld": "1.2.0"},
        {"name": "part.mods", "app": "2.0.0"},
        {"name": "part.guests", "app": "99.0.0"},
        {"name": "part.sleep", "palworld": 7},
        {"palworld": "1.0"},
    ]
    ask(bench, site)
    # Nobody knows which Palworld this is, so it counts.
    assert free.disabled(objEngine) == {"part.sleep", "part.guests"}
    for strHave, blnDisabled in (("1.1.1.5", False), ("1.2.0.9", True), ("1.10.0", True)):
        monkeypatch.setattr(objEngine.objVersions, "know", lambda _objSeen, strHave=strHave: Version(strName=strHave))
        assert ("part.sleep" in free.disabled(objEngine)) is blnDisabled


def test_a_world_is_not_changed_by_a_part_that_was_just_disabled(bench: Bench, site: Site) -> None:
    objEngine = bench.objEngine
    ask(bench, site)
    site.dicSettings["disabled"] = ["page.worldtools"]
    lstDone: list[bool] = []
    # The app looked a moment ago, so it does not ask again.
    objTask = objEngine.objWorlds._begin("Trying", lambda _objTask: lstDone.append(True))
    assert objTask.objFinished.wait(20) and lstDone == [True]
    objEngine.objWebsite._dblLooked -= 3600
    objTask = objEngine.objWorlds._begin("Trying", lambda _objTask: lstDone.append(True))
    assert objTask.objFinished.wait(20) and lstDone == [True]
    assert objTask.strProblem.startswith(account.DISABLED)


def test_a_license_covers_what_is_not_free_any_more(bench: Bench, site: Site) -> None:
    account.use_key(bench.objEngine, KEY)
    ask(bench, site)
    ask(bench, site, part__sleep=False)
    assert said(bench) == [("Moved to the commercial license", "Sleep when empty. Your license covers it.")]
