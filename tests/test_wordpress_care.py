"""Keeping a WordPress up to date: what is updated, when the app goes back, and who a new one belongs to."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import until
from xkpal.core.events import Kind
from xkpal.core.hosting.kit import KitError
from xkpal.core.settings import WebsiteSettings
from xkpal.core.tasks import Task
from xkpal.core.websites import care, copies, php


class PlayedHouse:
    """A house with one website. It breaks as soon as a bad version is in it."""

    def __init__(self, pthData: Path) -> None:
        """Everything is old and works."""
        self.pthData = pthData
        self.dicHave = {"core": "6.8", "plugin:a": "1", "plugin:b": "1"}

    def own(self, strId: str) -> Path:
        """The folder of the app for it."""
        return self.pthData / strId

    def works(self, _strId: str) -> bool:
        """It answers."""
        return True

    def visit(self, _strId: str) -> str:
        """What a visitor gets."""
        return "It answers with an error." if self.dicHave["plugin:b"] == "2" else ""


@pytest.fixture
def press(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A WordPress that plays its updates, and what looks after it."""
    objHouse = PlayedHouse(tmp_path / "data")
    dicNew = {"core": "7.2", "plugin:a": "2", "plugin:b": "2"}
    (tmp_path / "site" / "wp-includes").mkdir(parents=True)
    objSite = WebsiteSettings("one", "Clan", str(tmp_path / "site"), strPhp="php-8.4", strDatabase="clan")
    lstAsked: list[dict] = []

    def answer(_objCare: care.Care, _objSite: WebsiteSettings, dicAsked: dict) -> dict:
        """What the script in WordPress would say."""
        lstAsked.append(dicAsked)
        dicSkip, lstOnly = dicAsked["skip"] or {}, dicAsked.get("only")
        dicTodo = {
            strMark: {"name": strMark, "version": strNew, "well": True, "why": ""}
            for strMark, strNew in dicNew.items()
            if objHouse.dicHave[strMark] != strNew and dicSkip.get(strMark) != strNew and (not lstOnly or strMark in lstOnly)
        }
        if dicAsked["do"] == "look":
            return {"newer": dicTodo}
        objHouse.dicHave |= {strMark: dicOne["version"] for strMark, dicOne in dicTodo.items()}
        return {"done": dicTodo}

    def back(_objSite: WebsiteSettings, dicCopy: dict, _objTask: Task) -> None:
        """Goes back to a backup."""
        objHouse.dicHave = dict(dicCopy)

    monkeypatch.setattr(care.Care, "_ask", answer)
    objCare = care.Care(objHouse, lambda _objSite, _objTask: dict(objHouse.dicHave), back)
    return SimpleNamespace(objHouse=objHouse, objSite=objSite, objCare=objCare, dicNew=dicNew, lstAsked=lstAsked)


def test_only_the_one_that_breaks_it_stays_old(press) -> None:
    """The others are updated all the same, and the bad version is left out until there is a newer one."""
    assert press.objCare.due(press.objSite)
    objResult = press.objCare.keep_new(press.objSite, Task("Updating"))
    assert [dicOne["name"] for dicOne in objResult.lstWell] == ["core", "plugin:a"]
    assert [(dicOne["name"], dicOne["why"]) for dicOne in objResult.lstBad] == [("plugin:b", "It answers with an error.")]
    assert press.objHouse.dicHave == {"core": "7.2", "plugin:a": "2", "plugin:b": "1"}
    assert not press.objCare.due(press.objSite), "the next look is tomorrow"

    # Another start of the app still knows which one it was.
    objNext = care.Care(press.objHouse, press.objCare._fncCopy, press.objCare._fncBack)
    assert objNext.notes("one").dicSkip == {"plugin:b": "2"}
    assert objNext.keep_new(press.objSite, Task("Updating")) == care.Result()
    press.dicNew["plugin:b"] = "3"
    assert care.words_for(objNext.keep_new(press.objSite, Task("Updating")).lstWell) == "plugin:b 3"


def test_one_that_was_broken_before_is_updated(press, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody can tell if it was the update, and the update may be what it needs."""
    monkeypatch.setattr(press.objHouse, "visit", lambda _strId: "It answers with an error.")
    assert len(press.objCare.keep_new(press.objSite, Task("Updating")).lstWell) == 3


def test_what_is_looked_after(press) -> None:
    """Not while somebody turned it off or has not set it up, and nothing that is no WordPress."""
    press.objSite.strKeepNew = ""
    assert not press.objCare.due(press.objSite)
    press.objSite.strKeepNew, press.objSite.blnSetup = "small", True
    assert not press.objCare.due(press.objSite)
    press.objSite.blnSetup = False
    assert press.objCare.due(press.objSite)
    press.objCare.keep_new(press.objSite, Task("Updating"))
    assert press.lstAsked[0]["small"] is True
    (Path(press.objSite.strFolder) / "wp-includes").rmdir()
    assert not care.fits(press.objSite)
    (press.objHouse.own("two")).mkdir(parents=True)
    (press.objHouse.own("two") / "care.json").write_text('{"at": "x", "skip": 5}', "utf-8")
    assert press.objCare.notes("two") == care.Notes()


@pytest.fixture
def websites(bench, monkeypatch: pytest.MonkeyPatch):
    """The feature, without a real program."""
    monkeypatch.setattr("xkpal.core.parts.websites.Websites._bring", lambda _objSelf: None)
    monkeypatch.setattr("xkpal.core.parts.websites.Websites._lead", lambda _objSelf: None)
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    return bench.objEngine.objFeatures.get("websites")


def test_everybody_is_told(bench, websites, press, monkeypatch: pytest.MonkeyPatch) -> None:
    """What was updated, and what was not. The backup before it has a name of its own."""
    lstTold: list[tuple[str, str]] = []
    monkeypatch.setattr(
        bench.objEngine, "announce_event", lambda strKind, strTitle, *_tupMore: lstTold.append((strKind, strTitle))
    )
    objGood, objBad = {"name": "WordPress", "version": "7.2"}, {"name": "Shop", "version": "3", "why": "No."}
    monkeypatch.setattr(websites.objCare, "keep_new", lambda *_tupMore: care.Result([objGood], []))
    assert websites.keep_new(press.objSite, Task("Updating")) == "Updated"
    monkeypatch.setattr(websites.objCare, "keep_new", lambda *_tupMore: care.Result([objGood], [objBad]))
    with pytest.raises(KitError, match="Shop 3"):
        websites.keep_new(press.objSite, Task("Updating"))
    assert lstTold == [
        (Kind.UPDATED, "The website Clan was updated"),
        (Kind.UPDATED, "The website Clan was updated"),
        (Kind.TASK_FAILED, "The website Clan was not updated"),
    ]
    websites.objCare.strNow = "one"
    with pytest.raises(KitError, match="being updated"):
        websites.put_back(press.objSite, copies.Copy(Path("x"), 0, "", 0), Task("Restoring"))


def test_a_new_one_gets_its_owner(bench, websites, press, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app sets it up and forgets the password. When that fails, the owner does it in the browser."""
    lstOwners: list[care.Owner] = []
    monkeypatch.setattr(websites.objCare, "install", lambda _objSite, objOwner: lstOwners.append(objOwner))
    monkeypatch.setattr(type(websites.objHouse.objDatabase), "running", property(lambda _objSelf: True))
    monkeypatch.setattr("xkpal.core.websites.wordpress.has_owner", lambda *_tupMore: bool(lstOwners))
    press.objSite.blnSetup = True
    websites.options.lstSites = [press.objSite]
    objOwner = care.Owner("Clan", "boss", "boss@example.com", "Long-Password-7731")
    websites.dicOwners["one"] = objOwner
    websites._open_finished()
    assert not lstOwners, "it does not run yet"
    websites.objHouse.dicStates = {"one": ""}
    websites._open_finished()
    assert (lstOwners, websites.dicOwners, press.objSite.blnSetup) == ([objOwner], {}, False)

    def refuse(*_tupMore: object) -> None:
        """Something is wrong."""
        raise KitError("PHP does not start.")

    lstOwners.clear()
    press.objSite.blnSetup, websites.dicOwners["one"] = True, objOwner
    monkeypatch.setattr(websites.objCare, "install", refuse)
    websites._open_finished()
    assert (websites.dicOwners, press.objSite.blnSetup) == ({}, True)


def test_what_a_wordpress_closes(tmp_path: Path) -> None:
    """Without touching its files, and never twice."""
    objSite = WebsiteSettings("one", "Clan", str(tmp_path))
    assert php._first(objSite) == ""
    objSite.blnOldApps = objSite.blnEditsCode = False
    assert "xmlrpc.php" in php._first(objSite) and "DISALLOW_FILE_EDIT" in php._first(objSite)
    (tmp_path / "wp-config.php").write_text("<?php define('DISALLOW_FILE_EDIT', true);", "utf-8")
    assert "DISALLOW_FILE_EDIT" not in php._first(objSite)
