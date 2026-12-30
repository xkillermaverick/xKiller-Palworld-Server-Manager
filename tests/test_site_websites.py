"""Checks the user's own websites on the control panel: what the page shows, every change, and what it refuses."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, until
from test_site_server import PASSWORD, Browser, Open
from test_websites_feature import _website
from xkpal.core.access import Role
from xkpal.core.hosting import backends
from xkpal.core.hosting.kit import KitError
from xkpal.core.settings import WebsiteSettings
from xkpal.core.websites import copies
from xkpal.core.websites.php import errors_file


@pytest.fixture
def shown(bench: Bench, tmp_path: Path) -> tuple[Open, WebsiteSettings]:
    """An open control panel, and one website that is turned off so that no web server is needed."""
    objOpen = Open(bench, tmp_path)
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    objSite = _website(tmp_path / "clan")
    objSite.blnOn = False
    bench.objEngine.settings.objWebsites.lstSites.append(objSite)
    return objOpen, objSite


def send(objBrowser: Browser, strWhat: str, **dicMore: Any) -> tuple[int, dict[str, Any]]:
    """One change to a website."""
    return objBrowser.ask("POST", f"/api/websites/{strWhat}", {"id": "one"} | dicMore)


def rows(objBrowser: Browser) -> dict[str, Any]:
    """Everything the page gets."""
    return objBrowser.ask("GET", "/api/websites")[1]


def finished(objBrowser: Browser) -> str:
    """Waits for the job, and gives what the page says about it."""
    until(lambda: not rows(objBrowser)["busy"])
    return rows(objBrowser)["note"]


def test_the_page_shows_every_website_and_nothing_secret(shown: tuple[Open, WebsiteSettings]) -> None:
    """Its folder tells about the computer, so it is not part of the answer."""
    objOpen, objSite = shown
    objBrowser = objOpen.browser("owner")
    dicAll = rows(objBrowser)
    (dicRow,) = dicAll["sites"]
    assert (dicRow["id"], dicRow["name"], dicRow["on"], dicRow["state"]) == ("one", "Site one", False, "Off")
    assert objSite.strFolder not in str(dicAll)
    assert "websites" in objBrowser.ask("GET", "/api/me")[1]["pages"]
    objOpen.objEngine.settings.dicFeatures["websites"] = False
    objOpen.objEngine.save_settings()
    until(lambda: not objOpen.objEngine.objFeatures.get("websites"))
    assert "websites" not in objBrowser.ask("GET", "/api/me")[1]["pages"]
    assert send(objBrowser, "turn", on=True)[0] == 400


def test_only_people_with_the_right_get_in(shown: tuple[Open, WebsiteSettings]) -> None:
    """A moderator looks after players, not after websites."""
    objOpen, objSite = shown
    assert objOpen.browser("moderator").ask("GET", "/api/websites")[0] == 403
    objOpen.objEngine.settings.objAccess.lstRoles.append(Role("web", "Web", ["view", "sites"]))
    objOpen.host.objPeople.add("The web", "web", PASSWORD)
    objBrowser = objOpen.browser("web")
    assert send(objBrowser, "turn", on=True)[0] == 200
    assert objSite.blnOn


def test_what_can_be_changed_from_afar(shown: tuple[Open, WebsiteSettings]) -> None:
    """Everything that is safe there. What opens the computer stays with whoever sits in front of it."""
    objOpen, objSite = shown
    objBrowser, strFolder, intPort = objOpen.browser("owner"), objSite.strFolder, objSite.intPort
    dicNew = {"name": " The clan ", "home": True, "first_page": True, "upload_mb": 999999, "copy_days": 7}
    dicSecret = {
        "folder": "/etc",
        "port": 1,
        "starts_programs": True,
        "php_in_uploads": True,
        "database": "x",
        "address": "x.org",
    }
    assert send(objBrowser, "save", site=dicNew | dicSecret) == (200, {"said": "Saved."})
    objNow = objOpen.objEngine.settings.objWebsites.lstSites[0]
    assert (objNow.strName, objNow.blnHome, objNow.blnFirstPage, objNow.intCopyDays) == ("The clan", True, True, 7)
    assert objNow.intUploadMb == 20480, "the same limit as in the window"
    assert (objNow.strFolder, objNow.intPort, objNow.strDatabase, objNow.strAddress) == (strFolder, intPort, "", "")
    assert not objNow.blnStartsPrograms and not objNow.blnPhpInUploads
    assert send(objBrowser, "save", site={"name": " "}) == (400, {"problem": "Type in a name."})
    assert send(objBrowser, "save", id="two", site=dicNew) == (400, {"problem": "That is not there any more."})


def test_a_php_that_is_not_here_cannot_be_chosen(shown: tuple[Open, WebsiteSettings]) -> None:
    """Installing asks for a password on some systems, and nobody sits there to type it."""
    objOpen, _objSite = shown
    objBrowser, objMissing = objOpen.browser("owner"), backends.ALL_PHPS[0]
    assert [strId for strId, _strName in rows(objBrowser)["phps"]] == [""]
    intStatus, dicSaid = send(objBrowser, "save", site={"php": objMissing.strId})
    assert (intStatus, dicSaid) == (400, {"problem": f"Install {objMissing.strName} in the app first."})


def test_backups_are_made_and_put_back_after_the_password(
    shown: tuple[Open, WebsiteSettings], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page starts it, asks how it goes, and the old files are there again."""
    objOpen, objSite = shown
    objBrowser, pthPage = objOpen.browser("owner"), Path(objSite.strFolder) / "index.html"
    assert send(objBrowser, "copy") == (200, {"said": "Backing up"})
    assert finished(objBrowser) == "Backup finished"
    (dicCopy,) = objBrowser.ask("GET", "/api/websites/copies?id=one")[1]["copies"]
    assert dicCopy["size"] > 0 and dicCopy["at"] <= time.time()
    pthPage.write_text("broken", "utf-8")
    monkeypatch.setattr("xkpal.core.site.host.PROVED_FOR", -1)
    assert send(objBrowser, "restore", copy=dicCopy["id"])[1].get("prove"), "it replaces everything"
    monkeypatch.setattr("xkpal.core.site.host.PROVED_FOR", 600)
    assert objBrowser.ask("POST", "/api/prove", {"password": PASSWORD})[0] == 200
    assert send(objBrowser, "restore", copy="../../other")[0] == 400
    assert send(objBrowser, "restore", copy=dicCopy["id"])[0] == 200
    finished(objBrowser)
    assert pthPage.read_text("utf-8") == "hello from one"
    assert len(copies.all_in(objOpen.objEngine.objFeatures.get("websites").kept(objSite))) == 2


def test_only_one_job_at_a_time_and_problems_are_told(
    shown: tuple[Open, WebsiteSettings], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two people press at once, or the disk is full."""
    objOpen, _objSite = shown
    objBrowser, objPart, lstGo = objOpen.browser("owner"), objOpen.objEngine.objFeatures.get("websites"), []

    def slow(*_tupAny: object) -> None:
        """A backup that waits, and then fails."""
        until(lambda: lstGo)
        raise KitError("The disk is full.")

    monkeypatch.setattr(objPart, "copy_now", slow)
    assert send(objBrowser, "copy")[0] == 200
    assert send(objBrowser, "copy") == (400, {"problem": "Something else is still being done. Try again in a moment."})
    lstGo.append(True)
    assert finished(objBrowser) == "The disk is full."


def test_the_check_and_the_errors(shown: tuple[Open, WebsiteSettings]) -> None:
    """A back door is found, the permissions are part of it, and the last errors of PHP can be read."""
    objOpen, objSite = shown
    objBrowser = objOpen.browser("owner")
    (Path(objSite.strFolder) / "x.php").write_text("<?php eval($_POST['a']);", "utf-8")
    dicFound = objBrowser.ask("GET", "/api/websites/check?id=one")[1]
    assert dicFound["found"][0]["title"] == "Looks like a back door"
    assert dicFound["found"][0]["path"] == "x.php"
    assert isinstance(dicFound["wrong"], list)
    assert objBrowser.ask("GET", "/api/websites/errors?id=one") == (200, {"lines": []})
    pthErrors = errors_file(objOpen.objEngine.objFeatures.get("websites").objHouse.own("one"))
    pthErrors.parent.mkdir(parents=True, exist_ok=True)
    pthErrors.write_text("\n".join(f"line {intOne}" for intOne in range(500)), "utf-8")
    lstLines = objBrowser.ask("GET", "/api/websites/errors?id=one")[1]["lines"]
    assert (len(lstLines), lstLines[-1]) == (200, "line 499")
