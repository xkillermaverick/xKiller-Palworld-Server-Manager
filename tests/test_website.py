"""The website for visitors: what a design may hold, drafts and versions, files, the pages, and the page maker's questions."""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import Bench
from test_airlock import picture
from test_site_server import Browser, Open
from xkpal.core.airlock import AirlockError
from xkpal.core.settings import AppSettings, SettingsStore, to_dict
from xkpal.core.site import folder
from xkpal.core.site.design import bundle, check, elements, looks, outside, starts
from xkpal.core.site.design.kept import Kept, ending_of
from xkpal.core.site.here import Here
from xkpal.core.site.people import SiteError

PNG = picture()


@pytest.fixture
def kept(tmp_path: Path) -> Kept:
    """An empty folder for a website."""
    return Kept(tmp_path / "website")


@pytest.fixture
def opened(bench: Bench, tmp_path: Path) -> Open:
    """An open site with its website."""
    return Open(bench, tmp_path)


def block(strKind: str, **dicWith: object) -> dict[str, object]:
    """One element as the page maker sends it."""
    return {"kind": strKind, "with": dicWith}


def site(*tupBlocks: dict[str, object], **dicMore: object) -> dict[str, object]:
    """A design with one page."""
    return {"pages": [{"title": "Home", "slug": "", "blocks": list(tupBlocks)}], **dicMore}


def holds(varKept: object, varMade: object) -> bool:
    """Whether everything that was written is still there. A row may have gained the fields that were left out."""
    if isinstance(varMade, list):
        return len(varKept) == len(varMade) and all(map(holds, varKept, varMade))
    if isinstance(varMade, dict):
        return all(holds(varKept[strName], varValue) for strName, varValue in varMade.items())
    return varKept == varMade


def page_of(objBrowser: Browser, strPath: str) -> str:
    """A page as text, also when it says that there is nothing."""
    return objBrowser.whole("GET", strPath).read().decode()


# What a design may hold


@pytest.mark.parametrize("strId", [strId for strId, _strTitle, _fncMake in starts.STARTS])
def test_every_ready_made_website_is_complete(strId: str) -> None:
    """Checking one changes nothing about it, so every word and every choice in it is one the app knows."""
    dicMade = next(fncMake for strOne, _strTitle, fncMake in starts.STARTS if strOne == strId)()
    dicChecked = check.design(dicMade)
    assert check.design(dicChecked) == dicChecked
    assert [len(dicPage["blocks"]) for dicPage in dicChecked["pages"]] == [
        len(dicOne["blocks"]) for dicOne in dicMade["pages"]
    ]
    for dicMine, dicTheirs in zip(dicMade["pages"], dicChecked["pages"], strict=True):
        for dicBlock, dicKept in zip(dicMine["blocks"], dicTheirs["blocks"], strict=True):
            for strName, varValue in dicBlock["with"].items():
                assert holds(dicKept["with"][strName], varValue), (dicBlock["kind"], strName)


@pytest.mark.parametrize("varBad", [None, 7, "x", [], {"pages": 5}, {"pages": [None, 3]}, {"pages": [{"blocks": "no"}]}])
def test_nonsense_becomes_an_empty_website(varBad: object) -> None:
    """Whatever arrives, the answer is a website that can be shown."""
    dicDesign = check.design(varBad)
    assert dicDesign["pages"][0]["slug"] == ""
    assert check.design(dicDesign) == dicDesign


@pytest.mark.parametrize(
    "strBad",
    [
        "javascript:alert(1)",
        " JavaScript:alert(1)",
        "data:text/html,x",
        "vbscript:x",
        "//evil.example",
        "/\t/evil.example",
        "file:///etc",
    ],
)
def test_a_link_can_only_open_a_page(strBad: str) -> None:
    """A link that would run something is dropped."""
    assert check.link(strBad) == ""


def test_an_unknown_element_or_field_is_dropped() -> None:
    """Only what the list of elements knows is kept, with sizes inside their limits."""
    dicDesign = check.design(site(block("script", text="x"), {**block("text", text="Hello", onclick="x"), "wide": 99}))
    (dicBlock,) = dicDesign["pages"][0]["blocks"]
    assert dicBlock["kind"] == "text"
    assert "onclick" not in dicBlock["with"]
    assert 1 <= dicBlock["wide"] <= 12


def test_two_pages_never_share_an_address() -> None:
    """Pages of the same name get a number, and no page takes an address of the app."""
    dicDesign = check.design({"pages": [{"title": strOne} for strOne in ("Home", "News", "News", "Control", "API")]})
    lstSlugs = [dicPage["slug"] for dicPage in dicDesign["pages"]]
    assert lstSlugs[0] == ""
    assert len(set(lstSlugs)) == 5
    assert not check.TAKEN & set(lstSlugs)


def test_an_own_style_cannot_leave_its_sheet(opened: Open) -> None:
    """Words of the visitor's page come from the design, so none of them may end a tag."""
    objKept = opened.host.objDesign
    dicBad = site(block("text", text="</script><script>alert(1)</script>"), top={"name": '"><img src=x onerror=1>'})
    objKept.save(dicBad, objKept.draft()["stamp"], "Annie")
    objKept.publish("Annie")
    strPage = page_of(opened.browser(), "/")
    assert "<script>alert" not in strPage
    assert "<img src=x" not in strPage


def test_every_element_has_a_name_and_an_icon() -> None:
    """The list the page maker shows has nothing empty in it."""
    pthIcons = Path(looks.__file__).parents[3] / "assets" / "icons"
    for dicElement in elements.listed():
        assert dicElement["title"]
        assert (pthIcons / f"{dicElement['icon']}.svg").is_file(), dicElement["icon"]


@pytest.mark.parametrize(
    ("strAddress", "strPart"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube-nocookie.com/embed/dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "youtube-nocookie.com/embed/dQw4w9WgXcQ"),
        ("https://vimeo.com/76979871", "player.vimeo.com/video/76979871"),
        ("https://evil.example/watch?v=dQw4w9WgXcQ", ""),
    ],
)
def test_a_film_plays_without_cookies(strAddress: str, strPart: str) -> None:
    """Only the two known places are played, each in the way that follows nobody."""
    strPlayer = outside.player(strAddress)
    assert strPart in strPlayer if strPart else not strPlayer


# Drafts, versions and files


def test_visitors_see_a_draft_only_after_publishing(kept: Kept) -> None:
    """Saving changes nothing for them. Publishing does, and keeps what was there before."""
    strBefore = kept.live["stamp"]
    dicRow = kept.save(site(block("text", text="One")), strBefore, "Annie")
    assert kept.changed
    assert kept.live["stamp"] == strBefore
    kept.publish("Annie")
    assert not kept.changed
    assert kept.live["design"] == dicRow["design"]
    kept.save(site(block("text", text="Two")), kept.draft()["stamp"], "Bert")
    kept.publish("Bert")
    (dicOld,) = kept.versions()
    assert dicOld["by"] == "Annie"
    assert kept.version(dicOld["id"])["design"] == dicRow["design"]
    with pytest.raises(SiteError):
        kept.version("../live")


def test_two_people_at_once_do_not_overwrite_each_other(kept: Kept) -> None:
    """The second one hears about it."""
    strStamp = kept.draft()["stamp"]
    kept.save(site(), strStamp, "Annie")
    with pytest.raises(SiteError, match="Someone else"):
        kept.save(site(), strStamp, "Bert")


def test_a_damaged_file_shows_the_first_website(kept: Kept) -> None:
    """A file that cannot be read never takes the website down."""
    kept.pthFolder.mkdir(parents=True)
    (kept.pthFolder / "live.json").write_text('{"design": {"pages": [{"blocks": [')
    assert kept.live["design"]["pages"]


def test_a_file_is_what_its_first_bytes_say(kept: Kept, tmp_path: Path) -> None:
    """A page with the name of a picture is stored as something to save, never as something to show."""
    assert ending_of(PNG) == ".png"
    assert ending_of(b"<html>") == ""
    for strName, bytInside, strEnding in (
        ("a.jpg", PNG, ".png"),
        ("b.png", b"<html>x", ".bin"),
        ("c.html", b"<html>x", ".html"),
    ):
        pthPart = tmp_path / "part"
        pthPart.write_bytes(bytInside)
        dicTaken = kept.take(pthPart, strName, blnAny=True)
        assert dicTaken["id"].endswith(strEnding)
        strType = kept.media(dicTaken["id"])[1]
        assert strType == ("image/png" if strEnding == ".png" else "application/octet-stream")
    for strBad in ("../live.json", "live.json", "0" * 16 + ".png"):
        with pytest.raises(SiteError):
            kept.media(strBad)


def test_a_website_moves_to_another_server(kept: Kept, tmp_path: Path) -> None:
    """The file holds the design and its pictures. The pictures get new names there, and the design follows."""
    (tmp_path / "part").write_bytes(PNG)
    strPicture = kept.take(tmp_path / "part", "tower.png", blnAny=False)["id"]
    kept.save(site(block("picture", picture=strPicture)), kept.draft()["stamp"], "Annie")
    pthPacked = bundle.pack(kept, tmp_path / "website.zip")
    objOther = Kept(tmp_path / "other")
    dicDesign = bundle.unpack(objOther, pthPacked, tmp_path)
    strNew = dicDesign["pages"][0]["blocks"][0]["with"]["picture"]
    assert strNew != strPicture
    assert ending_of(objOther.media(strNew)[0].read_bytes()) == ".png"
    assert objOther.names()[strNew]["name"] == "tower.png"


def test_only_the_newest_packed_website_stays(kept: Kept, tmp_path: Path) -> None:
    """Packing again and again never fills the drive."""
    for intTurn in range(3):
        bundle.pack(kept, tmp_path / f"website-{intTurn}.zip")
    assert [pthOne.name for pthOne in tmp_path.glob("website-*.zip")] == ["website-2.zip"]


def test_a_full_drive_takes_no_more_files(kept: Kept, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The server needs room to save, so nothing for the website may use it up."""
    monkeypatch.setattr(folder.shutil, "disk_usage", lambda _: SimpleNamespace(free=folder.SPARE_ROOM - 1))
    with pytest.raises(SiteError, match="not enough room"):
        bundle.pack(kept, tmp_path / "website-1.zip")
    with pytest.raises(SiteError, match="not enough room"):
        folder.check_room(tmp_path, 0)


def test_a_packed_website_writes_nowhere_else(kept: Kept, tmp_path: Path) -> None:
    """A name that leads out of the folder is a reason to refuse all of it, and so is a file that is no website."""
    bytAll = io.BytesIO()
    with zipfile.ZipFile(bytAll, "w") as filAll:
        dicBad = {"../../evil.png": {"name": "evil.png"}}
        filAll.writestr(
            "website.json", json.dumps({"design": site(block("picture", picture="../../evil.png")), "files": dicBad})
        )
        filAll.writestr("media/../../evil.png", PNG)
    pthBad = tmp_path / "bad.zip"
    pthBad.write_bytes(bytAll.getvalue())
    with pytest.raises((SiteError, AirlockError)):
        bundle.unpack(kept, pthBad, tmp_path)
    assert not kept.names()
    assert not list(tmp_path.parent.rglob("evil.png"))
    pthBad.write_bytes(b"PK nothing")
    with pytest.raises(SiteError):
        bundle.unpack(kept, pthBad, tmp_path)


# The site


def test_the_address_leads_to_the_website_or_to_the_control_panel(opened: Open) -> None:
    """With the website on, visitors get it. Without it there is only the sign-in page."""
    objBrowser = opened.browser()
    assert b"/site/home/" in objBrowser.ask("GET", "/")[1]
    assert objBrowser.ask("GET", "/page/server")[0] == 200
    assert objBrowser.ask("GET", "/page/nothing-here")[0] == 404
    opened.objEngine.settings.objSite.blnWebsite = False
    objAnswer = objBrowser.whole("GET", "/")
    assert objAnswer.headers.get("Location", "").endswith("/control") or b"/site/site.js" in objAnswer.read()
    assert objBrowser.ask("GET", "/control")[0] == 200


def test_a_page_for_members_says_nothing_to_strangers(opened: Open) -> None:
    """Neither the page nor an element on it is in the answer, and the menu does not name it."""
    objKept = opened.host.objDesign
    dicDesign = {
        "pages": [
            {"title": "Home", "slug": "", "blocks": [{**block("text", text="For the owner"), "who": "owner"}]},
            {"title": "Meeting point", "slug": "meeting", "who": "members", "blocks": [block("text", text="At the tower")]},
        ]
    }
    objKept.save(dicDesign, objKept.draft()["stamp"], "Annie")
    objKept.publish("Annie")
    objStranger, objViewer, objOwner = opened.browser(), opened.browser("viewer"), opened.browser("owner")
    strHome = page_of(objStranger, "/")
    assert "For the owner" not in strHome
    assert "Meeting point" not in strHome
    assert "At the tower" not in page_of(objStranger, "/page/meeting")
    assert "At the tower" in page_of(objViewer, "/page/meeting")
    assert "For the owner" not in page_of(objViewer, "/")
    assert "For the owner" in page_of(objOwner, "/")


def test_the_website_shows_the_seasons_that_are_over(opened: Open) -> None:
    """Each with its best players, and only as many as the page asks for."""
    objKept = opened.host.objDesign
    objKept.save(site(block("seasons", title="Past seasons", most=2)), objKept.draft()["stamp"], "Annie")
    objKept.publish("Annie")
    lstPlayers = [
        {"name": strName, "level": intLevel, "pals": 3} for strName, intLevel in (("Mia", 50), ("Tom", 41), ("Bo", 9))
    ]
    opened.objEngine.objSeasons.turn("A" * 32, lstPlayers, [{"name": "Night owls", "people": 3, "levels": 100}])
    strPage = page_of(opened.browser(), "/")
    assert all(strWord in strPage for strWord in ("Season 1", "Mia", "Tom", "Night owls"))
    assert "Bo" not in re.findall(r'"name": ?"(\w+)"', strPage)


def test_nobody_else_gets_into_the_page_maker(opened: Open) -> None:
    """Every question of the page maker needs its own right."""
    for strRole in ("viewer", "moderator"):
        objBrowser = opened.browser(strRole)
        assert objBrowser.ask("GET", "/api/design")[0] == 403
        assert objBrowser.ask("POST", "/api/design/publish", {})[0] == 403
        assert objBrowser.ask("PUT", "/api/design/upload?name=a.png", PNG)[0] == 403


def test_making_a_page_from_beginning_to_end(opened: Open) -> None:
    """Open it, upload a picture, save, look, publish, take it down again."""
    objOwner, objStranger = opened.browser("owner"), opened.browser()
    dicAll = objOwner.ask("GET", "/api/design")[1]
    assert {"draft", "elements", "files", "icons", "starts", "themes"} <= set(dicAll)
    intStatus, dicPicture = objOwner.ask("PUT", "/api/design/upload?name=tower.png", PNG)
    assert intStatus == 200
    dicDesign = site(block("picture", picture=dicPicture["id"], caption="The tower"))
    intStatus, dicSaved = objOwner.ask("POST", "/api/design/save", {"design": dicDesign, "before": dicAll["draft"]["stamp"]})
    assert intStatus == 200
    assert "The tower" not in page_of(objStranger, "/")
    assert objOwner.ask("POST", "/api/design/save", {"design": dicDesign, "before": "old"})[0] == 400
    assert objOwner.ask("POST", "/api/design/publish", {"before": dicSaved["stamp"]})[0] == 200
    assert "The tower" in page_of(objStranger, "/")
    objAnswer = objStranger.whole("GET", f"/media/{dicPicture['id']}")
    assert (objAnswer.status, objAnswer.headers["Content-Type"]) == (200, "image/png")
    assert objAnswer.headers["X-Content-Type-Options"] == "nosniff"
    objAnswer.read()
    assert objOwner.ask("POST", "/api/design/switch", {"on": False})[0] == 200
    assert not opened.objEngine.settings.objSite.blnWebsite
    assert objOwner.ask("GET", "/api/design/packed")[1][:2] == b"PK"


def test_only_the_site_itself_can_frame_a_page(opened: Open) -> None:
    """The page maker shows the page in a frame. Another website cannot, and scripts come only from here."""
    objAnswer = opened.browser().whole("GET", "/")
    strRules = objAnswer.headers["Content-Security-Policy"]
    assert "frame-ancestors 'self'" in strRules
    assert "script-src 'self'" in strRules
    assert "unsafe" not in strRules
    assert objAnswer.headers["X-Frame-Options"] == "SAMEORIGIN"
    objAnswer.read()
    objPanel = opened.browser().whole("GET", "/control")
    assert "frame-ancestors 'none'" in objPanel.headers["Content-Security-Policy"]
    objPanel.read()


# From the app into the browser


def key_of(objOpen: Open) -> str:
    """The key inside the address that the app opens."""
    return re.search(r"#here=([^/]+)/", objOpen.host.own_address("overview"))[1]


def test_the_app_opens_the_browser_signed_in(opened: Open) -> None:
    """The key works once. Everything is open then, also what asks for a password otherwise."""
    strKey, objBrowser = key_of(opened), opened.browser()
    assert objBrowser.ask("POST", "/api/here", {"key": strKey})[0] == 200
    dicMe = objBrowser.ask("GET", "/api/me")[1]
    assert dicMe["here"]
    assert "people" in dicMe["pages"]
    assert opened.browser().ask("POST", "/api/here", {"key": strKey})[0] == 400
    # It belongs to this computer, so it needs no second step even where everybody else does.
    opened.objEngine.settings.objSite.strTwoStep = "needed"
    assert objBrowser.ask("GET", "/api/people")[0] == 200
    dicKept = dict(objBrowser.dicCookies)
    objBrowser.ask("POST", "/api/sign-out", {})
    objBrowser.dicCookies = dicKept
    assert objBrowser.ask("GET", "/api/me")[0] == 401


def test_the_key_is_worth_nothing_from_elsewhere(opened: Open) -> None:
    """A program on this computer that passes visitors on says so, and then neither key nor cookie counts."""
    strKey = key_of(opened)
    dicPassed = {"X_Forwarded_For": "203.0.113.9"}
    assert opened.browser().ask("POST", "/api/here", {"key": strKey}, **dicPassed)[0] == 403
    objBrowser: Browser = opened.browser()
    assert objBrowser.ask("POST", "/api/here", {"key": strKey})[0] == 200
    assert objBrowser.ask("GET", "/api/me", **dicPassed)[0] in (401, 403)


def test_the_key_ends_after_a_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    """An old address from the history of the browser opens nothing, and neither does the empty key."""
    objHere = Here()
    with pytest.raises(SiteError):
        objHere.sign_in("", "Firefox", "127.0.0.1")
    strKey, dblNow = objHere.key(), time.time()
    monkeypatch.setattr(time, "time", lambda: dblNow + 61)
    with pytest.raises(SiteError):
        objHere.sign_in(strKey, "Firefox", "127.0.0.1")


def test_whoever_used_the_control_site_before_finds_it_as_it_was(tmp_path: Path) -> None:
    """The website is only there from the beginning for those who did not have the control panel on."""
    for blnOn in (True, False):
        dicOld = to_dict(AppSettings())
        del dicOld["site"]["website"]
        dicOld["features"]["site"] = blnOn
        pthFile = tmp_path / f"{blnOn}.json"
        pthFile.write_text(json.dumps(dicOld))
        assert SettingsStore(pthFile).objValue.objSite.blnWebsite is not blnOn


def test_the_website_stays_on_when_the_app_starts_again(tmp_path: Path) -> None:
    """Whoever turned the website on finds it on the next day."""
    objStore = SettingsStore(tmp_path / "settings.json")
    objStore.objValue.dicFeatures["site"] = True
    objStore.save()
    assert SettingsStore(tmp_path / "settings.json").objValue.objSite.blnWebsite
