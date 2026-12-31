"""The database for websites: MariaDB, only for this computer, with a user and a database of its own for each website.

Nothing about its keeper is saved. At every start the app gives itself a new password, sets the ones of the websites,
and locks the user that could otherwise get in without one.
"""

from __future__ import annotations

import contextlib
import logging
import re
import secrets
import shutil
import time
from collections.abc import Mapping
from pathlib import Path

from ..files import write_atomic
from ..hosting.backends import MARIADB
from ..hosting.helper import Helper
from ..hosting.kit import Kit, KitError
from ..layout import WINDOWS
from ..programs import run_long
from ..tasks import Task
from .php import surroundings
from .ports import free_on_six, greets, is_free

logApp = logging.getLogger(__name__)

_PATIENCE = 60.0  # Seconds until it has to answer. After a power cut it repairs itself first.
_KEEPER = "xkpal_keeper"
_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")


def clean_name(strName: str) -> str:
    """A name a database can have, made from the name of a website."""
    strPlain = re.sub(r"[^a-z0-9]+", "_", strName.lower()).strip("_")[:32].strip("_")
    return strPlain if _NAME.fullmatch(strPlain) and strPlain not in ("mysql", "sys", "test", _KEEPER) else ""


def new_password() -> str:
    """A password for a website. It has no signs that settings files trip over."""
    return secrets.token_urlsafe(24).replace("-", "x").replace("_", "y")


class Database:
    """Makes the files at the first start, keeps it running, and ends it so that nothing is lost."""

    # What only one kind of server wants when a database is written into a file.
    lstDump: tuple[str, ...] = ()
    # Where websites come from: "localhost" is the way through a file, and the number is the way through the port.
    tupFrom: tuple[str, ...] = ("localhost", "127.0.0.1")
    # More lines for the small programs, so that they get in.
    strMore = ""

    def __init__(self, objKit: Kit, pthOwn: Path) -> None:
        """``pthOwn`` holds the databases. It is no part of the programs, so removing those keeps them."""
        self.strName = MARIADB.strName
        self.objKit, self.pthOwn = objKit, pthOwn
        if WINDOWS:
            self.tupFrom = (*Database.tupFrom, "::1")
        self.intPort = 0
        self.pthSocket: Path | None = None
        self._strKeeper = ""
        self._dicUsers: dict[str, str] = {}
        self._tupChoice: tuple[object, ...] = ()
        self._objHelper = Helper("database", lambda _strLine: None, dblPatience=40.0)

    @property
    def running(self) -> bool:
        """Says if it runs now."""
        return self._objHelper.running

    @property
    def pid(self) -> int:
        """Its number in the system, or 0."""
        return self._objHelper.pid

    def _tool(self, *tupNames: str) -> Path:
        """One of the small programs beside it."""
        pthProgram = self.objKit.file(MARIADB)
        for strName in tupNames:
            pthBeside = pthProgram.parent / f"{strName}{'.exe' if WINDOWS else ''}"
            if pthBeside.is_file():
                return pthBeside
            if not WINDOWS and (strFound := shutil.which(strName, path=surroundings(self.pthOwn)["PATH"])):
                return Path(strFound)
        raise KitError(f"{MARIADB.strName} is not complete here: {tupNames[0]} is missing.")

    def _make(self) -> None:
        """Makes the files of an empty database, once."""
        pthFiles = self.pthOwn / "files"
        if (pthFiles / "mysql").is_dir():
            return
        pthNew = self.pthOwn / "new"
        shutil.rmtree(pthNew, ignore_errors=True)
        if WINDOWS:
            lstWords = [str(self._tool("mariadb-install-db", "mysql_install_db")), f"--datadir={pthNew}"]
        else:
            pthNew.mkdir()
            lstWords = [str(self._tool("mariadb-install-db", "mysql_install_db")), "--no-defaults", f"--datadir={pthNew}"]
            lstWords += ["--skip-test-db", "--auth-root-authentication-method=socket"]
        intCode, strSaid = run_long(lstWords, Task("Making the database"), dblLimit=300)
        if intCode or not (pthNew / "mysql").is_dir():
            strLast = next((strLine for strLine in reversed(strSaid.splitlines()) if strLine.strip()), "")
            raise KitError(f"{MARIADB.strName} could not make its files. {strLast}".strip())
        pthNew.rename(pthFiles)

    def _grants(self) -> list[str]:
        """The orders that give each website its database and its user. Only names and passwords made by the app are in there."""
        lstOrders = []
        for strName, strPassword in self._dicUsers.items():
            lstOrders.append(f"CREATE DATABASE IF NOT EXISTS `{strName}` CHARACTER SET utf8mb4;")
            for strFrom in self.tupFrom:
                strUser = f"'{strName}'@'{strFrom}'"
                lstOrders.append(f"CREATE USER IF NOT EXISTS {strUser} IDENTIFIED BY '{strPassword}';")
                lstOrders.append(f"ALTER USER {strUser} IDENTIFIED BY '{strPassword}';")
                # An underscore stands for any letter there, so it needs a sign in front of it.
                lstOrders.append(f"GRANT ALL PRIVILEGES ON `{strName.replace('_', chr(92) + '_')}`.* TO {strUser};")
        return lstOrders

    def _orders(self) -> str:
        """What it does before anybody can reach it."""
        lstOrders = [
            # On Windows it comes with a database for everybody, and lets everybody into each one called "test_…".
            "DROP DATABASE IF EXISTS test;",
            "DELETE FROM mysql.db WHERE User IN ('', 'PUBLIC') AND Db LIKE 'test%';",
            "FLUSH PRIVILEGES;",
            "ALTER USER IF EXISTS 'root'@'localhost' ACCOUNT LOCK;" if WINDOWS else "",
            f"CREATE USER IF NOT EXISTS '{_KEEPER}'@'127.0.0.1' IDENTIFIED BY '{self._strKeeper}';",
            f"ALTER USER '{_KEEPER}'@'127.0.0.1' IDENTIFIED BY '{self._strKeeper}';",
            f"GRANT ALL PRIVILEGES ON *.* TO '{_KEEPER}'@'127.0.0.1';",
            *self._grants(),
        ]
        return "\n".join(filter(None, lstOrders)) + "\n"

    def _check(self, dicUsers: Mapping[str, str]) -> None:
        """Lets nothing through that could be an order of its own."""
        for strName, strPassword in dicUsers.items():
            if not _NAME.fullmatch(strName) or not re.fullmatch(r"[A-Za-z0-9]{12,64}", strPassword):
                raise KitError(f"The database {strName} has a name or a password that does not work.")

    def bring(self, intPort: int, intMb: int, dicUsers: Mapping[str, str], pthRun: Path) -> None:
        """Lets it run with these users, each with the database of the same name. Raises KitError when it does not."""
        self._check(dicUsers)
        tupChoice = (intPort, intMb, dict(dicUsers), str(self.objKit.file(MARIADB)), self.objKit.version(MARIADB))
        if self.running and tupChoice == self._tupChoice:
            return
        self.stop()
        if not is_free(intPort):
            raise KitError(f"Another program uses port {intPort}, which the database needs.")
        self.pthOwn.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            self.pthOwn.chmod(0o700)
        self._make()
        self._copy_before_step()
        self._strKeeper, self._dicUsers = new_password(), dict(dicUsers)
        self.intPort, self.pthSocket = intPort, None if WINDOWS else pthRun / "db.sock"
        pthOrders, pthOut = self.pthOwn / "orders.sql", self.pthOwn / "out"
        pthOut.mkdir(exist_ok=True)
        write_atomic(pthOrders, self._orders().encode(), blnPrivate=True)
        lstWords = [str(self.objKit.file(MARIADB)), "--no-defaults", f"--datadir={self.pthOwn / 'files'}"]
        # On Windows "localhost" means ::1 first. When nobody listens there, every page waits two seconds, and now and
        # then a busy Windows gives no other address at all.
        strBind = "127.0.0.1,::1" if WINDOWS and free_on_six(intPort) else "127.0.0.1"
        lstWords += [f"--port={intPort}", f"--bind-address={strBind}", "--skip-name-resolve", "--local-infile=0"]
        lstWords += [f"--innodb-buffer-pool-size={intMb}M", "--character-set-server=utf8mb4", "--max-connections=80"]
        # Files that websites could write through the database only get into a folder where nobody looks.
        lstWords += [f"--secure-file-priv={pthOut}", f"--init-file={pthOrders}", f"--pid-file={self.pthOwn / 'pid'}"]
        lstWords += [f"--socket={self.pthSocket}"] if self.pthSocket else ["--console"]
        try:
            self._objHelper.start(lstWords, self.pthOwn, surroundings(self.pthOwn), blnAlone=True)
            dblEnd = time.monotonic() + _PATIENCE
            # The file with its orders goes after this, so an open door alone is not enough.
            while not greets(intPort):
                if not self.running:
                    raise KitError(f"{MARIADB.strName} ended. {self._last_words()}".strip())
                if time.monotonic() > dblEnd:
                    self.stop()
                    raise KitError(f"{MARIADB.strName} does not answer.")
                time.sleep(0.2)
        except OSError as excError:
            raise KitError(f"{MARIADB.strName} could not be started: {excError.strerror or excError}.") from excError
        finally:
            self._take_away(pthOrders)
        self._tupChoice = tupChoice
        self._fit()

    def _take_away(self, pthOrders: Path) -> None:
        """Deletes the file with the passwords. Windows only lets that happen once the database has read it."""
        dblEnd = time.monotonic() + _PATIENCE
        while True:
            try:
                pthOrders.unlink(missing_ok=True)
                return
            except PermissionError:
                if time.monotonic() > dblEnd or not self.running:
                    self.stop()
                    pthOrders.unlink(missing_ok=True)
                    return
                time.sleep(0.1)

    def _last_words(self) -> str:
        """The error it wrote last."""
        lstErrors = [strLine for strLine in self._objHelper.objLast if "[ERROR]" in strLine and "Aborting" not in strLine]
        return lstErrors[-1].partition("[ERROR]")[2].strip() if lstErrors else ""

    @contextlib.contextmanager
    def _as_keeper(self):
        """Gives the words a small program needs to get in. The password is in a file, not in the list of programs."""
        pthWho = self.pthOwn / "keeper.cnf"
        strText = f"[client]\nuser={_KEEPER}\npassword={self._strKeeper}\nhost=127.0.0.1\nport={self.intPort}\n"
        write_atomic(pthWho, f"{strText}protocol=tcp\n".encode(), blnPrivate=True)
        try:
            yield [f"--defaults-file={pthWho}"]
        finally:
            pthWho.unlink(missing_ok=True)

    def _copy_before_step(self) -> None:
        """Copies the files before a newer line changes them, because no line can go back. Only the last copy stays."""
        pthFiles, strBefore = self.pthOwn / "files", ""
        with contextlib.suppress(OSError):
            strBefore = (self.pthOwn / "line.txt").read_text("utf-8").strip()
        if strBefore in ("", self._line()) or not re.fullmatch(r"[\d.]+", strBefore):
            return
        pthCopy, pthNew = self.pthOwn / f"before-{strBefore}", self.pthOwn / "copying"
        shutil.rmtree(pthNew, ignore_errors=True)
        try:
            shutil.copytree(pthFiles, pthNew, ignore=shutil.ignore_patterns("*.sock"))
        except OSError as excError:
            # A full disk is no reason to keep every website closed. The step itself is safe.
            shutil.rmtree(pthNew, ignore_errors=True)
            logApp.warning("The databases were not copied before the step to %s: %s", self._line(), excError)
            return
        for pthOld in self.pthOwn.glob("before-*"):
            shutil.rmtree(pthOld, ignore_errors=True)
        pthNew.rename(pthCopy)

    def _line(self) -> str:
        """The line in use, such as 11.8."""
        return ".".join(self.objKit.version(MARIADB).split(".")[:2])

    def _fit(self) -> None:
        """After a step to a newer line its own tables need a change, which this small program knows."""
        pthLine, strLine = self.pthOwn / "line.txt", self._line()
        with contextlib.suppress(OSError):
            if pthLine.read_text("utf-8") == strLine:
                return
        if pthLine.exists():
            with self._as_keeper() as lstWho:
                run_long([str(self._tool("mariadb-upgrade", "mysql_upgrade")), *lstWho], Task("Updating"), dblLimit=1800)
        write_atomic(pthLine, strLine.encode())

    def export(self, strName: str, pthTarget: Path, objTask: Task) -> None:
        """Writes one database into a file, as it is at this moment. Websites keep working meanwhile."""
        with self._as_keeper() as lstWho:
            lstWords = [str(self._tool("mariadb-dump", "mysqldump")), *lstWho, "--single-transaction", "--routines"]
            # Without the time in it, two copies of the same database are the same.
            lstWords += [
                "--triggers",
                "--hex-blob",
                "--skip-dump-date",
                *self.lstDump,
                f"--result-file={pthTarget}",
                strName,
            ]
            intCode, strSaid = run_long(lstWords, objTask, dblLimit=3600)
        if intCode or not pthTarget.is_file():
            pthTarget.unlink(missing_ok=True)
            raise KitError(f"The database {strName} could not be saved. {strSaid.strip()[-200:]}".strip())

    def load(self, strName: str, strPassword: str, pthSource: Path, objTask: Task) -> None:
        """Fills a database from such a file. Everything in it goes first, and comes back when the file does not work."""
        pthNow = self.pthOwn / "before-load.sql"
        self.export(strName, pthNow, objTask)
        try:
            self._fill(strName, strPassword, pthSource, objTask)
        except BaseException:
            self._fill(strName, strPassword, pthNow, Task("Database"))
            raise
        finally:
            pthNow.unlink(missing_ok=True)

    def _fill(self, strName: str, strPassword: str, pthSource: Path, objTask: Task) -> None:
        """Does it as the user of the website, so that nothing in the file can reach another database."""
        self.tell(f"DROP DATABASE IF EXISTS `{strName}`; CREATE DATABASE `{strName}` CHARACTER SET utf8mb4")
        pthWho = self.pthOwn / "website.cnf"
        # What its tables do by themselves belongs to the user as the website signs in: through a file, or the port.
        strWay = f"socket={self.pthSocket}" if self.pthSocket else f"host=127.0.0.1\nport={self.intPort}\nprotocol=tcp"
        strWho = f"[client]\nuser={strName}\npassword={strPassword}\n{strWay}\ndefault-character-set=utf8mb4\n{self.strMore}"
        write_atomic(pthWho, strWho.encode(), blnPrivate=True)
        try:
            # Read this way, it stops at the first mistake. Half of a database would look like a whole one.
            lstWords = [str(self._tool("mariadb", "mysql")), f"--defaults-file={pthWho}", "--batch", strName]
            intCode, strSaid = run_long(lstWords, objTask, dblLimit=3600, pthInput=pthSource)
        finally:
            pthWho.unlink(missing_ok=True)
        if intCode:
            raise KitError(f"The database {strName} could not be restored. {strSaid.strip()[-200:]}".strip())

    def tell(self, strOrder: str) -> str:
        """Gives it one order as its keeper, and returns what it says."""
        with self._as_keeper() as lstWho:
            lstWords = [str(self._tool("mariadb", "mysql")), *lstWho, "--batch", "--skip-column-names", "-e", strOrder]
            intCode, strSaid = run_long(lstWords, Task("Asking the database"), dblLimit=120)
        if intCode:
            raise KitError(strSaid.strip()[-200:])
        return strSaid.strip()

    def forget(self, strName: str) -> None:
        """Deletes the database of a website and its user."""
        if not _NAME.fullmatch(strName):
            return
        lstOrders = [f"DROP DATABASE IF EXISTS `{strName}`"]
        lstOrders += [f"DROP USER IF EXISTS '{strName}'@'{strFrom}'" for strFrom in self.tupFrom]
        self.tell("; ".join(lstOrders))

    def stop(self) -> None:
        """Ends it. On Windows it only gets the time to write everything down when it is asked by its own program."""
        if WINDOWS and self.running and self._strKeeper:
            with contextlib.suppress(Exception), self._as_keeper() as lstWho:
                run_long([str(self._tool("mariadb-admin", "mysqladmin")), *lstWho, "shutdown"], Task("Closing"), dblLimit=30)
                dblEnd = time.monotonic() + 40
                while self.running and time.monotonic() < dblEnd:
                    time.sleep(0.1)
        self._objHelper.stop()
        self._tupChoice = ()
