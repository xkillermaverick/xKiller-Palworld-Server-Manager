"""The user's own websites with the real programs: each web server, PHP and the database."""

from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from conftest import free_port
from xkpal.core.download import DownloadError
from xkpal.core.hosting import backends
from xkpal.core.hosting.kit import Kit, KitError
from xkpal.core.hosting.makers import APACHE, CADDY, NGINX, Program
from xkpal.core.layout import WINDOWS
from xkpal.core.settings import WebsiteSettings, WebsitesSettings
from xkpal.core.tasks import Task
from xkpal.core.websites import care, copies, wordpress
from xkpal.core.websites.house import House
from xkpal.core.websites.php import errors_file
from xkpal.core.websites.ports import answers

pytestmark = pytest.mark.skipif(
    not os.environ.get("GITHUB_ACTIONS") and not os.environ.get("WEB_PROGRAMS"), reason="needs the real programs"
)
PHP = "php-8.4"
SHOWS = """<?php
header('Content-Type: application/json');
echo json_encode([
    'https' => $_SERVER['HTTPS'] ?? '', 'who' => $_SERVER['REMOTE_ADDR'], 'more' => $_SERVER['PATH_INFO'] ?? '',
    'script' => $_SERVER['SCRIPT_NAME'], 'asked' => $_SERVER['REQUEST_URI'], 'host' => $_SERVER['HTTP_HOST'],
    'proxy' => $_SERVER['HTTP_PROXY'] ?? '', 'posted' => $_POST['a'] ?? '', 'secret' => getenv('XK_SECRET'),
    'outside' => @file_get_contents('OUTSIDE'), 'starts' => function_exists('shell_exec'),
    'writes' => @file_put_contents(__DIR__ . '/written.txt', 'x'), 'query' => $_GET['q'] ?? '',
]);
"""


@pytest.fixture(scope="module")
def programs(tmp_path_factory: pytest.TempPathFactory) -> Kit:
    """The real programs, installed the way the app does it."""
    return Kit(Path(os.environ.get("WEB_PROGRAMS") or tmp_path_factory.mktemp("programs")))


def have(objKit: Kit, *tupPrograms: Program) -> None:
    """Installs what is missing."""
    for objProgram in tupPrograms:
        if sys.platform == "darwin" and objProgram.objPackage and objProgram.in_system() is None:
            pytest.skip("Homebrew needs too long for this.")
        if not objKit.version(objProgram):
            try:
                objKit.install(objProgram, Task("Installing"))
            except DownloadError as excError:
                if sys.platform == "darwin" and "has no download" in str(excError):
                    pytest.skip("Nobody makes this PHP for Intel Macs at the moment.")
                raise


def ask(intPort: int, strPath: str, *, strMethod: str = "GET", bytBody: bytes | None = None, **dicMore: str):
    """Opens an address like a visitor. Gives the code, the text and the headers."""
    dicHeaders = {strName.replace("_", "-"): strValue for strName, strValue in dicMore.items()}
    objAsk = urllib.request.Request(f"http://127.0.0.1:{intPort}{strPath}", bytBody, dicHeaders, method=strMethod)
    try:
        with urllib.request.urlopen(objAsk, timeout=20) as objAnswer:
            return objAnswer.status, objAnswer.read().decode("utf-8", "replace"), objAnswer.headers
    except urllib.error.HTTPError as excError:
        return excError.code, excError.read().decode("utf-8", "replace"), excError.headers


def heard(objHouse: House) -> list[str]:
    """What the web server and each PHP said last, for a test that fails."""
    lstFiles = [errors_file(objHouse.own(strId)) for strId in objHouse.dicStates]
    lstPhps = [pthOne.read_text("utf-8", "replace")[-1500:] for pthOne in lstFiles if pthOne.is_file()]
    return [objHouse.strProblem, objHouse._last_words(), *lstPhps]


def website(pthFolder: Path, strId: str, **dicMore: object) -> WebsiteSettings:
    """A website with a few files in it, good and bad ones."""
    for strFile, strText in {
        "index.html": "<h1>start</h1>",
        "style.css": "a{}",
        "404.html": "own page for nothing",
        ".env": "PASSWORD=1",
        ".git/config": "[core]",
        ".well-known/security.txt": "Contact: me",
        "backup.sql": "INSERT",
        "wp-config.php.bak": "secret",
        "config.php~": "secret",
        "notes.log": "secret",
        "composer.json": "{}",
        "folder/inside.txt": "deep",
        "plain/index.html": "<h1>plain</h1>",
    }.items():
        (pthFolder / strFile).parent.mkdir(parents=True, exist_ok=True)
        (pthFolder / strFile).write_text(strText)
    return WebsiteSettings(strId, strId, str(pthFolder), intPort=free_port(), **dicMore)


@pytest.fixture
def house(programs: Kit, tmp_path: Path):
    """What keeps them running, with its data in a folder that has a space in its name."""
    objHouse = House(programs, tmp_path / "own data", lambda: None, lambda _objSite: "aPasswordForTests123")
    yield objHouse
    objHouse.stop()


@pytest.mark.parametrize("objServer", [CADDY, NGINX, APACHE], ids=lambda objOne: objOne.strId)
def test_files(objServer: Program, programs: Kit, house: House, tmp_path: Path) -> None:
    """Plain files arrive with the right names and protections, and what nobody should see is not there."""
    have(programs, objServer)
    objSite = website(tmp_path / "my site", "plain")
    (tmp_path / "my site" / "code.php").write_text("<?php $strPassword = 1;")
    objApp = website(tmp_path / "app", "app", blnFirstPage=True)
    house.bring(WebsitesSettings(strWebServer=objServer.strId, lstSites=[objSite, objApp]))
    assert house.dicStates == {"plain": "", "app": ""}, heard(house)
    intPort = objSite.intPort
    intCode, strText, dicHeaders = ask(intPort, "/")
    assert (intCode, strText) == (200, "<h1>start</h1>")
    assert dicHeaders["Content-Type"].startswith("text/html")
    assert dicHeaders["X-Content-Type-Options"] == "nosniff"
    assert dicHeaders["X-Frame-Options"] == "SAMEORIGIN"
    assert not any(strSign.isdigit() for strSign in dicHeaders.get("Server", "")), "the version is nobody's business"
    assert ask(intPort, "/style.css")[2]["Content-Type"].startswith("text/css")
    assert ask(intPort, "/folder/inside.txt")[1] == "deep"
    assert ask(intPort, "/.well-known/security.txt")[1] == "Contact: me"
    for strBad in (
        "/.env", "/.git/config", "/backup.sql", "/wp-config.php.bak", "/config.php~", "/notes.log", "/composer.json",
        "/code.php", "/CODE.PHP", "/code.php/x", "/%2eenv", "/folder/../.env", "/.well-known/../.env", "/.GIT/config",
    ):  # fmt: skip
        intCode, strText, _dicHeaders = ask(intPort, strBad)
        assert intCode in (400, 403, 404), (strBad, intCode, strText)
        assert "secret" not in strText and "PASSWORD" not in strText and "strPassword" not in strText, strBad
    assert ask(intPort, "/nothing")[:2] == (404, "own page for nothing")
    assert ask(objApp.intPort, "/some/page")[:2] == (200, "<h1>start</h1>"), "an app with one page gets its start page"
    assert ask(objApp.intPort, "/.env")[0] == 404
    assert ask(intPort, "/folder/")[0] in (403, 404), "nobody gets a list of files"


@pytest.mark.parametrize("objServer", [CADDY, NGINX, APACHE], ids=lambda objOne: objOne.strId)
def test_php(objServer: Program, programs: Kit, house: House, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PHP runs, knows who asks, and stays in its folder. It does not run where visitors put files."""
    import json

    monkeypatch.setenv("XK_SECRET", "of this app")
    objPhp = backends.php(PHP)
    assert objPhp is not None
    have(programs, objServer, objPhp)
    (tmp_path / "outside.txt").write_text("not for the website")
    strShows = SHOWS.replace("OUTSIDE", (tmp_path / "outside.txt").as_posix())
    objSite = website(tmp_path / "my site", "shop", strPhp=PHP)
    objPress = website(tmp_path / "press", "press", strPhp=PHP, blnFirstPage=True)
    for pthFolder in (tmp_path / "my site", tmp_path / "press"):
        (pthFolder / "index.html").unlink()
        (pthFolder / "folder" / "uploads").mkdir()
        for strFile in ("index.php", "code.php", "folder/index.php", "uploads.php", "folder/uploads/bad.php", "picture.jpg"):
            (pthFolder / strFile).write_text(strShows)
        (pthFolder / "broken.php").write_text("<?php throw new Exception('strange thing');")
        (pthFolder / "phpinfo.phtml").write_text(strShows)
    house.bring(WebsitesSettings(strWebServer=objServer.strId, lstSites=[objSite, objPress]))
    assert house.dicStates == {"shop": "", "press": ""}, heard(house)
    intPort = objSite.intPort
    dicSaid = json.loads(ask(intPort, "/")[1])
    assert dicSaid["script"] == "/index.php"
    assert (dicSaid["https"], dicSaid["who"], dicSaid["secret"]) == ("", "127.0.0.1", False)
    assert dicSaid["outside"] is False, "it only gets to its own folder"
    assert dicSaid["starts"] is False
    assert dicSaid["writes"] == 1
    assert json.loads(ask(intPort, "/folder/")[1])["script"] == "/folder/index.php"
    dicSaid = json.loads(ask(intPort, "/code.php/more/here?q=1%202", Proxy="http://evil")[1])
    assert (dicSaid["script"], dicSaid["more"], dicSaid["query"], dicSaid["proxy"]) == ("/code.php", "/more/here", "1 2", "")
    assert dicSaid["asked"] == "/code.php/more/here?q=1%202"
    # From the shared front: the real visitor, and the encrypted address.
    dicSaid = json.loads(ask(intPort, "/", X_Forwarded_For="203.0.113.7", X_Forwarded_Proto="https", Host="a.example")[1])
    assert (dicSaid["https"], dicSaid["who"], dicSaid["host"]) == ("on", "203.0.113.7", "a.example")
    assert json.loads(ask(intPort, "/code.php", strMethod="POST", bytBody=b"a=5")[1])["posted"] == "5"
    assert "<?php" in ask(intPort, "/picture.jpg")[1], "a picture is never run"
    for strBad in (
        "/picture.jpg/x.php",
        "/folder/uploads/bad.php",
        "/folder/Uploads/bad.php/x",
        "/nothing.php",
        "/phpinfo.phtml",
    ):
        intCode, strText, _dicHeaders = ask(intPort, strBad)
        assert intCode in (403, 404), (strBad, intCode, strText)
        assert "<?php" not in strText and '"script"' not in strText, strBad
    intCode, strText, dicHeaders = ask(intPort, "/broken.php")
    assert intCode == 500
    assert "strange thing" not in strText, "visitors do not get to read errors"
    assert "X-Powered-By" not in dicHeaders
    assert "strange thing" in (house.own("shop") / "php-errors.txt").read_text()
    assert ask(intPort, "/not/there")[:2] == (404, "own page for nothing")
    for strPlain in ("/plain/", "/plain"):
        assert ask(intPort, strPlain)[:2] == (200, "<h1>plain</h1>")
        assert ask(objPress.intPort, strPlain)[:2] == (200, "<h1>plain</h1>")
    assert json.loads(ask(objPress.intPort, "/folder")[1])["script"] == "/folder/index.php"
    dicSaid = json.loads(ask(objPress.intPort, "/2026/12/my-post/?q=x")[1])
    assert (dicSaid["script"], dicSaid["query"], dicSaid["asked"]) == ("/index.php", "x", "/2026/12/my-post/?q=x")
    assert ask(objPress.intPort, "/folder/uploads/bad.php")[0] == 404

    # A change of one website leaves the PHP of the other one alone.
    intBefore = house._dicPhps["press"].objHelper.pid
    objSite.blnPhpInUploads = True
    house.bring(WebsitesSettings(strWebServer=objServer.strId, lstSites=[objSite, objPress]))
    assert house._dicPhps["press"].objHelper.pid == intBefore
    assert json.loads(ask(intPort, "/folder/uploads/bad.php")[1])["script"] == "/folder/uploads/bad.php"


def test_htaccess(programs: Kit, house: House, tmp_path: Path) -> None:
    """Apache follows the rules websites bring along."""
    have(programs, APACHE)
    objSite = website(tmp_path / "rules", "rules")
    (tmp_path / "rules" / ".htaccess").write_text(
        "RewriteEngine On\nRewriteRule ^old$ /style.css [L]\n<Files closed.txt>\nRequire all denied\n</Files>\n"
    )
    (tmp_path / "rules" / "closed.txt").write_text("closed")
    house.bring(WebsitesSettings(strWebServer="apache", lstSites=[objSite]))
    assert house.dicStates == {"rules": ""}, heard(house)
    assert ask(objSite.intPort, "/old")[1] == "a{}"
    assert ask(objSite.intPort, "/closed.txt")[0] == 403


DATABASE = """<?php
mysqli_report(MYSQLI_REPORT_OFF);
$objLink = new mysqli('WHERE', 'NAME', 'PASSWORD', 'NAME');
if ($objLink->connect_error) { die('no: ' . $objLink->connect_error); }
$objLink->query('CREATE TABLE IF NOT EXISTS words (word VARCHAR(50))');
$objLink->query("INSERT INTO words VALUES ('grün')");
echo $objLink->query('SELECT COUNT(*) FROM words')->fetch_row()[0], ' ';
echo $objLink->query('SHOW DATABASES')->num_rows, ' ';
echo $objLink->query("SELECT 1 INTO OUTFILE 'OUTSIDE'") ? 'wrote' : 'kept';
"""


def says(objHouse: House, objSite: WebsiteSettings, strPage: str) -> str:
    """What such a page says, with everything that helps when it could not reach the database."""
    strSaid = ask(objSite.intPort, strPage)[1]
    if not strSaid.startswith("no: "):
        return strSaid
    objBase = objHouse.objDatabase
    lstMore = [
        objHouse.dicStates,
        objBase.intPort,
        objBase.running,
        answers(objBase.intPort),
        list(objBase._objHelper.objLast),
    ]
    return f"{strSaid} {lstMore} {[ask(objSite.intPort, strPage)[1] for _ in range(3)]}"


def test_database(programs: Kit, house: House, tmp_path: Path) -> None:
    """Each website has a database of its own, finds it under the usual name, and nothing is lost by a restart."""
    objPhp = backends.php(PHP if WINDOWS else "php-system")
    assert objPhp is not None
    have(programs, CADDY, objPhp, backends.MARIADB)
    lstSites = []
    for strName in ("first_one", "other"):
        objSite = website(tmp_path / strName, strName, strPhp=objPhp.strId, strDatabase=strName)
        for strWhere in ("localhost", "127.0.0.1"):
            strText = DATABASE.replace("WHERE", strWhere).replace("NAME", strName)
            strText = strText.replace("PASSWORD", "aPasswordForTests123").replace("OUTSIDE", (tmp_path / "x").as_posix())
            (tmp_path / strName / f"{strWhere}.php").write_text(strText, encoding="utf-8")
        strText = "<?php echo (new mysqli('localhost', 'NAME', 'aPasswordForTests123', 'NAME'))->host_info;"
        (tmp_path / strName / "hello.php").write_text(strText.replace("NAME", strName), encoding="utf-8")
        lstSites.append(objSite)
    objAll = WebsitesSettings(intDatabasePort=free_port(), lstSites=lstSites)
    house.bring(objAll)
    assert house.dicStates == {"first_one": "", "other": ""}, list(house.objDatabase._objHelper.objLast)
    # The database itself and the two the system always shows would be more than one's own and "information_schema".
    assert says(house, lstSites[0], "/localhost.php") == "1 2 kept"
    assert says(house, lstSites[0], "/127.0.0.1.php") == "2 2 kept"
    assert says(house, lstSites[1], "/localhost.php") == "1 2 kept"
    # The usual name is as fast as the number. On Windows it took two seconds each time.
    lstTook = []
    for _ in range(3):
        dblBegan = time.monotonic()
        ask(lstSites[1].intPort, "/hello.php")
        lstTook.append(time.monotonic() - dblBegan)
    assert min(lstTook) < 1, lstTook
    house.objDatabase.export("first_one", tmp_path / "saved.sql", Task("Saving"))
    assert "CREATE TABLE `words`" in (tmp_path / "saved.sql").read_text("utf-8")
    assert not list((tmp_path / "own data" / "database").glob("*.cnf")), "no password stays behind"
    assert not (tmp_path / "own data" / "database" / "orders.sql").exists()
    house.stop()
    house.bring(objAll)
    assert says(house, lstSites[0], "/localhost.php") == "3 2 kept"
    # Back to how it was after two words, as the website's own user. A file that is broken changes nothing.
    house.objDatabase.load("first_one", "aPasswordForTests123", tmp_path / "saved.sql", Task("Restoring"))
    assert says(house, lstSites[0], "/localhost.php") == "3 2 kept"
    (tmp_path / "bad.sql").write_text("DROP TABLE words;\nCREATE TABLE half (a INT);\nNONSENSE;\n", "utf-8")
    with pytest.raises(KitError, match="could not be restored"):
        house.objDatabase.load("first_one", "aPasswordForTests123", tmp_path / "bad.sql", Task("Restoring"))
    assert says(house, lstSites[0], "/localhost.php") == "4 2 kept"
    (tmp_path / "bad.sql").write_text("DROP DATABASE other;\n", "utf-8")
    with pytest.raises(KitError, match="could not be restored"):
        house.objDatabase.load("first_one", "aPasswordForTests123", tmp_path / "bad.sql", Task("Restoring"))
    assert says(house, lstSites[1], "/localhost.php") == "2 2 kept"
    assert not list((tmp_path / "own data" / "database").glob("*.sql")), "no copy of it stays behind"
    house.objDatabase.forget("other")
    assert says(house, lstSites[1], "/localhost.php").startswith("no: ")
    assert says(house, lstSites[0], "/localhost.php") == "5 2 kept"


def test_wordpress(programs: Kit, house: House, tmp_path: Path) -> None:
    """A new one is fetched, connected and set up, answers under each of its addresses, and comes back from a backup."""
    objPhp = backends.php(PHP if WINDOWS else "php-system")
    assert objPhp is not None
    have(programs, CADDY, objPhp, backends.MARIADB)
    pthFolder = tmp_path / "press"
    pthFolder.mkdir()
    objSite = WebsiteSettings("press", "Press", str(pthFolder), intPort=free_port(), strPhp=objPhp.strId, blnFirstPage=True)
    objSite.strDatabase, objSite.strAddress, objSite.blnSetup, objSite.blnHome = "press", "www.example.com", True, True
    wordpress.set_up(objSite, "aPasswordForTests123", "de", Task("Setting up"))
    assert not (pthFolder / ".xk-new").exists()
    # While its makers pack the German one again, the app takes the English one.
    blnGerman = "de_DE" in (pthFolder / "wp-includes" / "version.php").read_text("utf-8")
    assert (pthFolder / "wp-content" / "languages" / "de_DE.mo").is_file() == blnGerman
    with pytest.raises(KitError, match="empty"):
        wordpress.set_up(objSite, "aPasswordForTests123", "de", Task("Setting up"))
    objAll = WebsitesSettings(intDatabasePort=free_port(), lstSites=[objSite])
    house.bring(objAll)
    assert house.dicStates == {"press": ""}, (heard(house), ask(objSite.intPort, "/")[:2])
    intPort = objSite.intPort
    assert not wordpress.has_owner(house.objDatabase, objSite)
    assert 'name="admin_password"' in ask(intPort, "/")[1]
    dicForm = {"weblog_title": "Clan Grün", "user_name": "boss", "admin_email": "boss@example.com", "blog_public": "0"}
    dicForm |= {"admin_password": "Long-Password-7731", "admin_password2": "Long-Password-7731", "language": "de_DE"}
    bytForm = urllib.parse.urlencode(dicForm).encode()
    assert ask(intPort, "/wp-admin/install.php?step=2", strMethod="POST", bytBody=bytForm)[0] == 200
    assert wordpress.has_owner(house.objDatabase, objSite)
    objSite.blnSetup = False
    intPid = house._dicPhps["press"].objHelper.pid
    house.bring(objAll)
    assert house._dicPhps["press"].objHelper.pid == intPid, "PHP goes on without a break"
    strPage = ask(intPort, "/")[1]
    assert "Clan Grün" in strPage and f"http://127.0.0.1:{intPort}/" in strPage
    # Its name counts, and one that somebody made up does not.
    assert "https://www.example.com/" in ask(intPort, "/", Host="www.example.com", X_Forwarded_Proto="https")[1]
    strPage = ask(intPort, "/", Host="evil.example.net")[1]
    assert "evil.example.net" not in strPage
    assert ask(intPort, "/wp-config.php")[1] == ""

    objCopy = copies.make(objSite, house.objDatabase, tmp_path / "kept", Task("Saving"))
    assert objCopy is not None
    house.objDatabase.tell("UPDATE press.wp_options SET option_value='Hacked' WHERE option_name='blogname'")
    (pthFolder / "wp-content" / "themes").rename(tmp_path / "themes")
    assert "Hacked" in ask(intPort, "/feed/")[1] or "Clan Grün" not in ask(intPort, "/")[1]
    copies.put_back(objSite, "aPasswordForTests123", house.objDatabase, objCopy, tmp_path / "kept", Task("Restoring"))
    house.bring(objAll)
    assert "Clan Grün" in ask(intPort, "/")[1]


def test_wordpress_stays_new(programs: Kit, house: House, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app sets an old one up with its owner, updates all of it, and closes what nobody needs."""
    objPhp = backends.php(PHP if WINDOWS else "php-system")
    assert objPhp is not None
    have(programs, CADDY, objPhp, backends.MARIADB)
    pthFolder = tmp_path / "press"
    pthFolder.mkdir()
    objSite = WebsiteSettings("press", "Press", str(pthFolder), intPort=free_port(), strPhp=objPhp.strId, blnFirstPage=True)
    objSite.strDatabase, objSite.blnSetup, objSite.blnEditsCode, objSite.blnOldApps = "press", True, False, False
    monkeypatch.setattr(wordpress, "_newest", lambda _strLanguage: f"{wordpress._HOME}wordpress-6.8.zip")
    wordpress.set_up(objSite, "aPasswordForTests123", "en", Task("Setting up"))
    objAll = WebsitesSettings(intDatabasePort=free_port(), lstSites=[objSite])
    house.bring(objAll)
    assert house.dicStates == {"press": ""}, heard(house)

    lstCopies: list[str] = []
    objCare = care.Care(house, lambda objOne, _objTask: lstCopies.append(objOne.strId), lambda *_tupMore: None)
    objOwner = care.Owner("Clan", "boss", "boss@example.com", "Long-Password-7731", "Europe/Berlin")
    objCare.install(objSite, objOwner)
    assert wordpress.has_owner(house.objDatabase, objSite)
    with pytest.raises(KitError, match="owner already"):
        objCare.install(objSite, objOwner)
    objSite.blnSetup = False
    intPort = objSite.intPort
    assert "<title>Clan</title>" in ask(intPort, "/")[1]
    assert ask(intPort, "/hello-world/")[0] == 200, "addresses can be read"
    assert ask(intPort, "/xmlrpc.php", strMethod="POST", bytBody=b"<x/>")[0] == 403
    dicForm = {"log": "boss", "pwd": "Long-Password-7731", "testcookie": "1"}
    bytForm = urllib.parse.urlencode(dicForm).encode()
    objOpener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    strHome = f"http://127.0.0.1:{intPort}"
    objOpener.open(f"{strHome}/wp-login.php").close()
    with objOpener.open(f"{strHome}/wp-login.php", bytForm) as objAnswer:
        assert "wp-admin" in objAnswer.url, "the owner can sign in"
    with pytest.raises(urllib.error.HTTPError, match="403"):
        objOpener.open(f"{strHome}/wp-admin/plugin-editor.php")

    assert objCare.due(objSite)
    objResult = objCare.keep_new(objSite, Task("Updating"))
    assert not objResult.lstBad, objResult.lstBad
    assert "WordPress" in {dicOne["name"] for dicOne in objResult.lstWell}, objResult
    assert len(objResult.lstWell) > 1, "its themes and plug-ins too"
    assert lstCopies == ["press"]
    assert int(objCare.notes("press").strVersion.split(".")[0]) >= 7
    assert not objCare.due(objSite)
    assert "<title>Clan</title>" in ask(intPort, "/")[1]
    assert "database update" not in ask(intPort, "/wp-admin/upgrade.php")[1].lower()
    assert objCare.keep_new(objSite, Task("Updating")) == care.Result()
    assert lstCopies == ["press"], "nothing new needs no backup"
    assert not [pthOne for pthOne in (tmp_path / "own data").iterdir() if pthOne.name.endswith("-care")]
