"""A database server that was on this computer before the app: it only gets databases and users, and stays as it is."""

from __future__ import annotations

import getpass
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import Bench, free_port, until
from test_websites_feature import _website
from xkpal.core.hosting.kit import KitError
from xkpal.core.settings import WebsiteSettings
from xkpal.core.tasks import Task
from xkpal.core.websites import copies, ports
from xkpal.core.websites.theirs import TheirDatabase

ADMIN, HARD = "boss", "p\"a\\s s#w'ö;1"
PASSWORD = "aPasswordForTests123"


FIRST = "CREATE USER '{who}'@'{place}' IDENTIFIED BY '{word}';\nGRANT ALL ON *.* TO '{who}'@'{place}' WITH GRANT OPTION;\n"


def _first(pthHere: Path, strPlace: str = "localhost") -> Path:
    """The orders that make the account of the user, whose password has every sign that settings files trip over."""
    strWord = HARD.replace("\\", "\\\\").replace("'", "\\'")
    (pthHere / "first.sql").write_text(FIRST.format(who=ADMIN, word=strWord, place=strPlace), "utf-8")
    return pthHere / "first.sql"


def _maria(pthHere: Path, intPort: int) -> list[str]:
    """MariaDB as the system has it."""
    strProgram, strMake = shutil.which("mariadbd"), shutil.which("mariadb-install-db")
    if sys.platform != "linux" or not strProgram or not strMake:
        pytest.skip("there is no MariaDB here")
    strUser = f"--user={getpass.getuser()}"
    lstWords = [strMake, "--no-defaults", f"--datadir={pthHere / 'files'}", "--auth-root-authentication-method=normal"]
    subprocess.run([*lstWords, strUser], check=True, capture_output=True)
    return [strProgram, "--no-defaults", strUser, f"--socket={pthHere / 'their.sock'}", f"--init-file={_first(pthHere)}"]


def _mysql(pthHere: Path, intPort: int) -> list[str]:
    """MySQL, which GitHub's Windows has in its programs, together with its own small programs."""
    lstFound = sorted(Path(os.environ.get("PROGRAMFILES", "/nowhere")).glob("MySQL/MySQL Server */bin/mysqld.exe"))
    if not lstFound:
        pytest.skip("there is no MySQL here")
    lstWords = [str(lstFound[-1]), "--no-defaults", f"--datadir={pthHere / 'files'}"]
    subprocess.run([*lstWords, "--initialize-insecure"], check=True, capture_output=True)
    return [str(lstFound[-1]), "--no-defaults", "--console", "--mysqlx=0", f"--init-file={_first(pthHere)}"]


def _boxed(pthHere: Path, intPort: int) -> list[str]:
    """The newest MySQL in a container, asked with the small programs of MariaDB."""
    if sys.platform != "linux" or not os.environ.get("GITHUB_ACTIONS"):
        pytest.skip("only on GitHub")
    pthFirst = _first(pthHere, "%")
    pthFirst.chmod(0o644)
    lstWords = ["docker", "run", "--rm", "-p", f"127.0.0.1:{intPort}:3306", "-e", "MYSQL_ALLOW_EMPTY_PASSWORD=yes"]
    return [*lstWords, "-v", f"{pthFirst}:/docker-entrypoint-initdb.d/first.sql:ro", "mysql:9"]


@pytest.fixture(scope="module", params=[_maria, _mysql, _boxed], ids=["mariadb", "mysql", "mysql-in-a-box"])
def server(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory):
    """A server that somebody runs."""
    pthHere, intPort = tmp_path_factory.mktemp("theirs"), free_port()
    lstWords = request.param(pthHere, intPort)
    if lstWords[0] != "docker":
        lstWords += [f"--datadir={pthHere / 'files'}", f"--port={intPort}", "--bind-address=127.0.0.1"]
    objProgram = subprocess.Popen(lstWords)
    objBoss = TheirDatabase(pthHere / "boss", intPort, ADMIN, lambda: HARD)

    def lets_in() -> bool:
        """It answers a while before the account is there."""
        try:
            objBoss.look()
        except KitError:
            time.sleep(1)
            return False
        return True

    until(lets_in, 180)
    yield intPort
    objProgram.terminate()
    objProgram.wait(60)


@pytest.fixture
def theirs(server: int, tmp_path: Path) -> TheirDatabase:
    """The app's side of it."""
    return TheirDatabase(tmp_path / "database", server, ADMIN, lambda: HARD)


def test_it_gets_databases_and_stays_running(theirs: TheirDatabase, server: int, tmp_path: Path) -> None:
    """Each website gets its own, sees nothing of the others, and the server goes on when the app ends."""
    assert not theirs.running
    theirs.bring(0, 0, {"clan": PASSWORD, "wiki_a": PASSWORD}, tmp_path)
    assert theirs.running and theirs.pid == 0 and theirs.intPort == server
    assert theirs.strName in ("MariaDB", "MySQL")
    theirs.tell("CREATE TABLE clan.names (name TEXT); INSERT INTO clan.names VALUES ('Zoë')")
    pthSaved = tmp_path / "clan.sql"
    theirs.export("clan", pthSaved, Task("Backing up"))
    theirs.tell("DELETE FROM clan.names")
    theirs.load("clan", PASSWORD, pthSaved, Task("Restoring"))
    assert theirs.tell("SELECT COUNT(*) FROM clan.names WHERE name = 'Zoë'") == "1"
    # A file with a mistake in the middle changes nothing.
    pthBad = tmp_path / "bad.sql"
    pthBad.write_text("DROP TABLE names;\nTHIS IS NO SQL;\nCREATE TABLE later (a INT);\n")
    with pytest.raises(KitError):
        theirs.load("clan", PASSWORD, pthBad, Task("Restoring"))
    assert theirs.tell("SELECT COUNT(*) FROM clan.names") == "1"
    # One website cannot reach the other one's.
    pthBad.write_text("CREATE TABLE wiki_a.mine (a INT);\n")
    with pytest.raises(KitError):
        theirs.load("clan", PASSWORD, pthBad, Task("Restoring"))
    assert not [pthOne for pthOne in theirs.pthOwn.iterdir() if pthOne.suffix in (".cnf", ".sql")], "no password stays"
    theirs.forget("wiki_a")
    assert theirs.tell("SHOW DATABASES LIKE 'wiki%'") == ""
    theirs.stop()
    assert not theirs.running
    time.sleep(0.3)
    assert ports.answers(server), "it is not ours, so it goes on"


def test_a_backup_of_a_website_with_it(theirs: TheirDatabase, tmp_path: Path) -> None:
    """The same backups as with the app's own database."""
    objSite = _website(tmp_path / "one", "one", strDatabase="shop")
    theirs.bring(0, 0, {"shop": PASSWORD}, tmp_path)
    theirs.tell(
        "CREATE TABLE IF NOT EXISTS shop.things (a INT); DELETE FROM shop.things; INSERT INTO shop.things VALUES (7)"
    )
    objCopy = copies.make(objSite, theirs, tmp_path / "kept", Task("Backing up"), copies.BY_HAND, blnEvenSame=True)
    assert objCopy is not None
    theirs.tell("DROP TABLE shop.things")
    copies.put_back(objSite, PASSWORD, theirs, objCopy, tmp_path / "kept", Task("Restoring"))
    assert theirs.tell("SELECT a FROM shop.things") == "7"


def test_wrong_words_say_so(server: int, tmp_path: Path) -> None:
    """A wrong password, a user who may not make databases, and a port where nobody is."""
    with pytest.raises(KitError, match="Access denied"):
        TheirDatabase(tmp_path / "a", server, ADMIN, lambda: "wrong").look()
    with pytest.raises(KitError, match="does not answer"):
        TheirDatabase(tmp_path / "b", free_port(), ADMIN, lambda: HARD).look()
    objBoss = TheirDatabase(tmp_path / "c", server, ADMIN, lambda: HARD)
    objBoss.look()
    objBoss.bring(0, 0, {"small": PASSWORD}, tmp_path)
    with pytest.raises(KitError, match="may not make databases"):
        TheirDatabase(tmp_path / "d", server, "small", lambda: PASSWORD).look()
    objBoss.forget("small")


def test_the_choice(bench: Bench, server: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """MySQL in the way is no reason any more, the choice is tried first, and websites with data are never left behind."""
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    objWork = bench.objEngine.objFeatures.get("websites")
    monkeypatch.setattr(
        "xkpal.core.parts.websites.backends.MARIADB", SimpleNamespace(strName="MariaDB", rival=lambda: "MySQL")
    )
    objSite: WebsiteSettings = _website(tmp_path / "one", strDatabase="clan")
    objSite.blnOn = False
    assert "MySQL is on this computer" in objWork.why_not(objSite)
    with pytest.raises(KitError, match="Access denied"):
        objWork.use_theirs(server, ADMIN, "wrong", Task("Trying"))
    assert not objWork.options.blnTheirs
    objWork.use_theirs(server, ADMIN, HARD, Task("Trying"))
    assert (objWork.options.blnTheirs, objWork.options.intTheirPort, objWork.options.strTheirUser) == (True, server, ADMIN)
    assert HARD not in bench.objEngine.objPaths.settings.read_text("utf-8")
    assert objWork.why_not(objSite) == ""
    assert objWork.needed(objSite) == []
    objWork.options.lstSites.append(objSite)
    with pytest.raises(KitError, match="Site one"):
        objWork.use_ours()
    objWork.options.lstSites.clear()
    objWork.use_ours()
    assert not objWork.options.blnTheirs and not isinstance(objWork.objHouse.objDatabase, TheirDatabase)


def test_the_window_for_it(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """The command fills in the account it makes, a problem stays in the window, and success closes it."""
    from PySide6.QtGui import QGuiApplication

    from test_site_page import spin
    from xkpal.ui.theirdatabase import DatabaseChoice

    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    objWork = bench.objEngine.objFeatures.get("websites")
    monkeypatch.setattr("xkpal.core.websites.theirs.tool", lambda *_tupNames: Path("/usr/bin/mysql"))
    lstTried = []

    def use_theirs(intPort: int, strUser: str, strPassword: str, _objTask: Task) -> None:
        """Refuses the first one."""
        lstTried.append((intPort, strUser, strPassword))
        if len(lstTried) == 1:
            raise KitError("Access denied")

    monkeypatch.setattr(objWork, "use_theirs", use_theirs)
    frmChoice = DatabaseChoice(window, objWork)
    frmChoice.show()
    assert frmChoice.wgtOurs.chkMark.isChecked() and not frmChoice.pnlAccount.isVisible()
    frmChoice.wgtTheirs.chkMark.click()
    frmChoice.btnGo.click()
    assert frmChoice.lblProblem.text() and not lstTried
    frmChoice._copy()
    strPassword = frmChoice.txtPassword.text()
    assert strPassword in QGuiApplication.clipboard().text() and "GRANT ALL ON *.*" in QGuiApplication.clipboard().text()
    frmChoice.btnGo.click()
    spin(lambda: frmChoice.btnGo.isEnabled())
    assert "Access denied" in frmChoice.lblProblem.text() and frmChoice.isVisible()
    frmChoice.btnGo.click()
    spin(lambda: not frmChoice.isVisible())
    assert lstTried[-1] == (3306, "xkpal", strPassword)
