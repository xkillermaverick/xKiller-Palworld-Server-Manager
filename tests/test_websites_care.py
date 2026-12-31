"""What a website is, whether something in it is dangerous, and the files every website is asked for."""

from __future__ import annotations

import json
import os
import struct
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from xkpal.core.download import DownloadError
from xkpal.core.hosting import backends
from xkpal.core.hosting.kit import Kit
from xkpal.core.settings import WebsiteSettings
from xkpal.core.websites import guard, kinds, rootfiles
from xkpal.core.websites.house import House


def _put(pthFolder: Path, dicFiles: dict[str, str]) -> Path:
    """Writes files, and the folders they are in."""
    for strName, strText in dicFiles.items():
        pthFile = pthFolder / strName
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        pthFile.write_text(strText, "utf-8")
    return pthFolder


@pytest.mark.parametrize(
    ("dicFiles", "strName", "strFolder", "blnDatabase"),
    [
        ({"index.html": "<p>hi</p>"}, "Files", ".", False),
        ({"index.html": '<div id="root"></div>'}, "App", ".", False),
        ({"index.php": "<?php"}, "PHP", ".", False),
        ({"index.php": "<?php", "wp-includes/version.php": ""}, "WordPress", ".", True),
        ({"artisan": "", "public/index.php": "<?php"}, "Laravel", "public", True),
        ({"composer.json": '{"require": {"symfony/runtime": "7"}}', "public/index.php": ""}, "Symfony", "public", True),
        ({"core/lib/Drupal.php": "", "index.php": ""}, "Drupal", ".", True),
        ({"administrator/x": "", "libraries/x": "", "index.php": ""}, "Joomla", ".", True),
        ({"composer.json": "broken", "index.php": ""}, "PHP", ".", False),
    ],
)
def test_the_kind_is_known_by_its_files(
    tmp_path: Path, dicFiles: dict[str, str], strName: str, strFolder: str, blnDatabase: bool
) -> None:
    """The folder for visitors is found too, also when somebody picked it right away."""
    objKind = kinds.look(_put(tmp_path, dicFiles))
    assert (objKind.strName, objKind.pthFolder, objKind.blnDatabase) == (strName, tmp_path / strFolder, blnDatabase)
    assert kinds.look(objKind.pthFolder) == objKind


def test_php_and_database_are_chosen(tmp_path: Path) -> None:
    """Plain files need no PHP, and two websites never share a database."""
    objKit = Kit(tmp_path / "programs")
    assert kinds.best_php(objKit, kinds.Kind("Files", tmp_path)) == ""
    assert kinds.best_php(objKit, kinds.Kind("PHP", tmp_path, blnPhp=True)) == "php-8.4"
    assert kinds.database_name("xKiller Clan!", []) == "xkiller_clan"
    assert kinds.database_name("xKiller Clan!", ["xkiller_clan", "xkiller_clan_2"]) == "xkiller_clan_3"
    assert kinds.database_name("2026", []) == "w_2026"
    assert kinds.database_name("ホーム", []) == "website"


def test_php_reaches_the_code_beside_the_public_folder(tmp_path: Path) -> None:
    """Laravel would not start without it. A folder that is only called public stays closed."""
    pthLaravel = _put(tmp_path / "a", {"composer.json": "{}", "public/index.php": ""})
    pthPlain = _put(tmp_path / "b", {"public/index.php": ""})
    assert kinds.root(pthLaravel / "public") == pthLaravel
    assert kinds.root(pthPlain / "public") == pthPlain / "public"


@pytest.fixture
def broken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> WebsiteSettings:
    """A WordPress with everything in it that should not be there."""
    monkeypatch.setitem(backends.PHP_UNTIL, "8.4", date(2020, 1, 1))
    monkeypatch.setattr(guard, "fetch_json", lambda _strAddress: {"offers": [{"version": "7.0.1"}]})
    pthFolder = _put(
        tmp_path / "site",
        {
            "index.php": "<?php echo 1;",
            "wp-includes/version.php": "<?php\n$wp_version = '6.8.2';",
            "info.php": "<?php phpinfo(); ?>",
            "tools/adminer-5.1.php": "<?php",
            "old/copy.sql": "INSERT",
            ".env": "PASSWORD=x",
            "wp-config.php.bak": "x",
            "wp-content/uploads/2026/logo.php": "<?php echo 1; " * 20,
            "wp-content/uploads/index.php": "<?php // Silence is golden.",
            "wp-content/plugins/x/door.php": "<?php @eval(base64_decode($_POST['a']));",
            "wp-content/plugins/x/door2.php": "<?php $_GET['f']($_POST['c']);",
            "wp-content/plugins/good/good.php": "<?php $x = $_POST['name']; echo base64_decode('YQ=='); evaluate($x);",
        },
    )
    return WebsiteSettings("one", "Site", str(pthFolder), strPhp="php-8.4")


def test_dangerous_files_are_found(broken: WebsiteSettings) -> None:
    """The worst come first, and usual code is left alone."""
    lstFound = guard.look(broken)
    dicFound = {objOne.strPath: objOne.strLevel for objOne in lstFound if objOne.strPath}
    assert dicFound == {
        "info.php": "bad",
        "wp-content/plugins/x/door.php": "bad",
        "wp-content/plugins/x/door2.php": "bad",
        "tools/adminer-5.1.php": "warn",
        "old/copy.sql": "warn",
        ".env": "warn",
        "wp-config.php.bak": "warn",
        "wp-content/uploads/2026/logo.php": "warn",
    }
    assert [objOne.strLevel for objOne in lstFound] == sorted(objOne.strLevel for objOne in lstFound)
    strTitles = " ".join(objOne.strTitle for objOne in lstFound)
    assert "PHP 8.4 is too old" in strTitles
    assert "WordPress 6.8.2 is old" in strTitles


def test_without_internet_it_still_looks(broken: WebsiteSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    """WordPress cannot be asked then. Everything else is on this disk."""

    def fail(_strAddress: str) -> object:
        """No answer."""
        raise DownloadError("no internet")

    monkeypatch.setattr(guard, "fetch_json", fail)
    lstTitles = [objOne.strTitle for objOne in guard.look(broken)]
    assert "Looks like a back door" in lstTitles
    assert not any(strTitle.startswith("WordPress") for strTitle in lstTitles)


def test_the_wrong_folder_of_laravel_is_told(tmp_path: Path) -> None:
    """Its settings would be open to everybody."""
    _put(tmp_path, {"artisan": "", "public/index.php": "<?php"})
    assert guard.look(WebsiteSettings("one", "Shop", str(tmp_path)))[0].strTitle == "Wrong folder for Laravel"
    assert guard.look(WebsiteSettings("one", "Shop", str(tmp_path / "public"))) == []


@pytest.fixture
def pages(tmp_path: Path) -> WebsiteSettings:
    """A website of plain pages."""
    _put(
        tmp_path,
        {
            "index.html": "<title>Home &amp; more</title>",
            "news/index.html": "<html><TITLE>\n News \n</TITLE>",
            "about.html": "no title",
            "404.html": "<title>Lost</title>",
            ".hidden/x.html": "<title>Hidden</title>",
        },
    )
    return WebsiteSettings("one", "Clan <site>", str(tmp_path), strAddress="www.example.com")


def _made(objSite: WebsiteSettings, strFile: str, strSaid: str = "") -> str:
    """Makes one of the files and reads it."""
    objFile = next(objOne for objOne in rootfiles.ALL if objOne.strFile == strFile)
    return rootfiles.make(objSite, objFile, strSaid).read_text("utf-8")


def test_the_lists_have_every_page(pages: WebsiteSettings) -> None:
    """Without what visitors do not get, and with the page for lost visitors left out."""
    strMap = _made(pages, rootfiles.SITEMAP)
    lstPages = [strOne.split("</loc>")[0] for strOne in strMap.split("<loc>")[1:]]
    assert lstPages == [f"https://www.example.com/{strOne}" for strOne in ("about.html", "", "news/")]
    strShort = _made(pages, rootfiles.LLMS, "A clan for Palworld.")
    assert strShort.startswith("# Clan <site>\n\n> A clan for Palworld.\n")
    assert "- [Home & more](https://www.example.com/)\n" in strShort
    assert "- [News](https://www.example.com/news/)\n" in strShort


def test_robots_says_what_was_chosen(pages: WebsiteSettings) -> None:
    """Each choice is another answer, and all of them can be read by machines."""
    strOpen = _made(pages, rootfiles.ROBOTS, rootfiles.EVERYONE)
    assert "Allow: /" in strOpen
    assert "GPTBot" not in strOpen
    strSome = _made(pages, rootfiles.ROBOTS, rootfiles.NO_TRAINING)
    assert "ai-train=no" in strSome
    assert "User-agent: GPTBot\n" in strSome
    assert "Sitemap: https://www.example.com/sitemap.xml" in strSome
    assert _made(pages, rootfiles.ROBOTS, rootfiles.NOBODY) == "User-agent: *\nDisallow: /\n"
    # The one before stays, under a name no web server gives out.
    assert (Path(pages.strFolder) / "robots.txt.old").read_text("utf-8") == strSome


def test_security_txt_runs_out(pages: WebsiteSettings) -> None:
    """It says until when it counts, and the app notices when that is soon."""
    assert not rootfiles.runs_out(pages), "there is none"
    strText = _made(pages, rootfiles.SECURITY, "security@example.com")
    assert "Contact: mailto:security@example.com\n" in strText
    assert "Canonical: https://www.example.com/.well-known/security.txt" in strText
    assert timedelta(days=360) < rootfiles.ends(pages) - datetime.now(UTC) < timedelta(days=365)
    assert not rootfiles.runs_out(pages)
    pthFile = Path(pages.strFolder) / rootfiles.SECURITY
    for strEnd, blnSoon in (("2020-01-01T00:00:00Z", True), ("2020-01-01T00:00:00", True), ("tomorrow", False)):
        pthFile.write_text(f"Contact: x\nexpires: {strEnd}\n", "utf-8")
        assert rootfiles.runs_out(pages) is blnSoon, strEnd


def test_the_page_for_lost_visitors_is_safe(pages: WebsiteSettings) -> None:
    """The name of a website is only ever text on it."""
    strPage = _made(pages, rootfiles.LOST)
    assert "Clan &lt;site&gt;" in strPage
    assert "<site>" not in strPage


def test_who_made_it_and_who_sells_ads(pages: WebsiteSettings) -> None:
    """The people get a file of their own. A second ad service is added, and none is lost or named twice."""
    assert _made(pages, rootfiles.HUMANS, "Anna, Bo").startswith("/* TEAM */\nAnna, Bo\n")
    strOne, strTwo = "google.com, pub-1, DIRECT, f08c47fec0942fa0", "ads.example.com, 7, reseller"
    assert _made(pages, rootfiles.ADS, strOne) == f"{strOne}\n"
    assert _made(pages, rootfiles.ADS, strTwo) == f"{strOne}\n{strTwo}\n"
    assert _made(pages, rootfiles.ADS, strOne) == f"{strOne}\n{strTwo}\n"


def test_the_picture_and_the_app_for_phones(pages: WebsiteSettings) -> None:
    """One picture gives the file every browser asks for and the ones for phones, which the manifest names."""
    pthFolder = Path(pages.strFolder)
    assert "icons" not in json.loads(_made(pages, rootfiles.MANIFEST))
    rootfiles.put_pictures(pages, {48: b"\x89PNG small", 180: b"apple", 192: b"middle", 512: b"large"})
    bytIcon = (pthFolder / "favicon.ico").read_bytes()
    # One picture of 48 pixels, 22 bytes in, as the format wants it.
    assert bytIcon[:8] == b"\0\0\1\0\1\0\x30\x30" and bytIcon[14:22] == struct.pack("<II", 10, 22)
    assert bytIcon[22:] == b"\x89PNG small"
    assert (pthFolder / "apple-touch-icon.png").read_bytes() == b"apple"
    dicSaid = json.loads(_made(pages, rootfiles.MANIFEST))
    assert (dicSaid["name"], dicSaid["start_url"]) == ("Clan <site>", "/")
    assert [dicOne["sizes"] for dicOne in dicSaid["icons"]] == ["192x192", "512x512"]
    rootfiles.put_pictures(pages, {48: b"new", 180: b"apple", 192: b"middle", 512: b"large"})
    assert (pthFolder / "favicon.ico.old").read_bytes() == bytIcon


@pytest.mark.parametrize(
    ("strAsks", "strSaid", "blnFits"),
    [
        ("people", "", False),
        ("people", "Anna", True),
        ("ads", "google.com, pub-1, DIRECT, f08c47fec0942fa0", True),
        ("ads", "google.com pub-1", False),
        ("contact", "a@b.de", True),
        ("contact", "https://example.com/report", True),
        ("contact", "call me", False),
        ("contact", "a@b.de\nExpires: 2099", False),
        ("about", "short", False),
        ("about", "A clan for Palworld.", True),
        ("about", "A clan.\n## Pages", False),
    ],
)
def test_answers_are_checked(strAsks: str, strSaid: str, blnFits: bool) -> None:
    """Nobody can put a second line into a file that way."""
    assert (rootfiles.wrong(rootfiles.RootFile("x", "", strAsks), strSaid) == "") is blnFits


@pytest.mark.skipif(os.name == "nt", reason="Windows has other rights")
def test_new_files_can_be_read_by_the_web_server(pages: WebsiteSettings) -> None:
    """A web server of the system runs as somebody else."""
    _made(pages, rootfiles.SECURITY, "a@b.de")
    assert (Path(pages.strFolder) / rootfiles.SECURITY).stat().st_mode & 0o044


@pytest.mark.parametrize(("strDatabase", "strSaid"), [("press", ""), ("", "It answers with an error. Look at its errors.")])
def test_a_database_that_only_just_started_is_no_error(strDatabase: str, strSaid: str) -> None:
    """The first two pages fail. Only a website with a database is asked again."""
    lstAsked: list[str] = []

    class Page(BaseHTTPRequestHandler):
        """A website whose database needs a moment."""

        def do_GET(self) -> None:
            """Fails twice."""
            lstAsked.append(self.path)
            self.send_response(500 if len(lstAsked) < 3 else 200)
            self.end_headers()

        def log_message(self, *tupWords: object) -> None:
            """Says nothing."""

    objServer = HTTPServer(("127.0.0.1", 0), Page)
    Thread(target=objServer.serve_forever, daemon=True).start()
    objHouse = House.__new__(House)
    objHouse._evtEnding = Event()
    objSite = WebsiteSettings("press", "Press", intPort=objServer.server_port, strDatabase=strDatabase)
    assert objHouse._ask(SimpleNamespace(objSite=objSite, php=True)) == strSaid
    assert len(lstAsked) == (3 if strDatabase else 1)
    objServer.shutdown()
