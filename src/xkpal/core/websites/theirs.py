"""A MySQL or MariaDB that was on this computer before. The app makes databases and users in it, and leaves the rest alone.

It is never started, stopped or updated from here, and its own backups stay the user's business.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path

from ..files import write_atomic
from ..hosting.kit import KitError
from ..layout import WINDOWS
from ..programs import run_long
from ..tasks import Task
from .database import Database, new_password
from .php import surroundings
from .ports import answers

# Where Windows keeps the small programs, because they are not in the path there.
_PLACES = ("MySQL/MySQL Server */bin", "MariaDB */bin")


_ACCOUNT = "xkpal"


def tool(*tupNames: str) -> Path:
    """One of the small programs. The ones that came with the server know it best."""
    for strName in reversed(tupNames):
        if strFound := shutil.which(strName, path=None if WINDOWS else surroundings(Path.home())["PATH"]):
            return Path(strFound)
        for strPlace in _PLACES if WINDOWS else ():
            pthRoot = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
            if lstFound := sorted(pthRoot.glob(f"{strPlace}/{strName}.exe")):
                return lstFound[-1]
    raise KitError(f"The program {tupNames[-1]} is missing. It comes with MySQL and MariaDB.")


def new_account() -> tuple[str, str, str]:
    """A name and a password for the app, and the command that makes the account. The user runs it, with their own rights."""
    # Some servers only take a password that has a letter of each kind, a number and a sign.
    strPassword = f"{new_password()}-7aB"
    strWho = f"'{_ACCOUNT}'@'localhost'"
    strOrder = (
        f"CREATE USER IF NOT EXISTS {strWho} IDENTIFIED BY '{strPassword}'; ALTER USER {strWho} IDENTIFIED BY "
        f"'{strPassword}'; GRANT ALL ON *.* TO {strWho} WITH GRANT OPTION"
    )
    strProgram = str(tool("mariadb", "mysql"))
    strStart = f'"{strProgram}" -u root -p' if WINDOWS else f"sudo {strProgram}"
    return _ACCOUNT, strPassword, f'{strStart} -e "{strOrder}"'


class TheirDatabase(Database):
    """The same questions as to the app's own database, asked with an account of the user."""

    def __init__(self, pthOwn: Path, intPort: int, strUser: str, fncPassword: Callable[[], str]) -> None:
        """``pthOwn`` only holds files for a moment. ``fncPassword`` gives the password of the account."""
        self.pthOwn, self.intPort, self.pthSocket, self.strName = pthOwn, intPort, None, "MySQL"
        self._strUser, self._fncPassword = strUser, fncPassword
        self._dicUsers: dict[str, str] = {}
        self._tupChoice: tuple[object, ...] = ()

    @property
    def running(self) -> bool:
        """Says if it answers and the websites have their users in it."""
        return bool(self._tupChoice) and answers(self.intPort)

    @property
    def pid(self) -> int:
        """None of ours, so nothing ends it when the app was cut off."""
        return 0

    def _tool(self, *tupNames: str) -> Path:
        """One of the small programs beside it."""
        return tool(*tupNames)

    @contextlib.contextmanager
    def _as_keeper(self):
        """Gives the words a small program needs to get in. The password is in a file, not in the list of programs."""
        strPassword = self._fncPassword()
        if "\n" in f"{strPassword}{self._strUser}":
            raise KitError("The name or the password of the account does not work.")
        strUser, strPassword = (strOne.replace("\\", "\\\\").replace('"', '\\"') for strOne in (self._strUser, strPassword))
        self.pthOwn.mkdir(parents=True, exist_ok=True)
        pthWho = self.pthOwn / "keeper.cnf"
        strText = f'[client]\nuser="{strUser}"\npassword="{strPassword}"\nhost=127.0.0.1\nport={self.intPort}\n'
        write_atomic(
            pthWho, f"{strText}protocol=tcp\ndefault-character-set=utf8mb4\n{self.strMore}".encode(), blnPrivate=True
        )
        try:
            yield [f"--defaults-file={pthWho}"]
        finally:
            pthWho.unlink(missing_ok=True)

    def look(self) -> None:
        """Signs in and finds out what it is. Raises KitError when the account cannot do what the app needs."""
        if not answers(self.intPort):
            raise KitError(f"The database on port {self.intPort} does not answer.")
        # The small programs of MariaDB want a certificate they know. On this computer nobody can listen in between.
        _intCode, strAbout = run_long([str(self._tool("mariadb", "mysql")), "--version"], Task("Database"), dblLimit=30)
        blnMaria = "MariaDB" in strAbout
        self.strMore = "ssl-verify-server-cert=0\n" if blnMaria else ""
        strVersion, strSocket, strWho = self.tell("SELECT VERSION(), @@socket, USER()").split("\t")
        # A server in a container sees the address of the container's network, and lets nobody in from elsewhere.
        strFrom = strWho.rpartition("@")[2]
        self.tupFrom = tuple(dict.fromkeys((*Database.tupFrom, *([strFrom] if re.fullmatch(r"[\w.:-]+", strFrom) else []))))
        self.strName = "MariaDB" if "MariaDB" in strVersion else "MySQL"
        # Without this a copy only goes back into MySQL with the rights of its owner.
        self.lstDump = () if blnMaria or self.strName == "MariaDB" else ("--set-gtid-purged=OFF", "--no-tablespaces")
        self.pthSocket = Path(strSocket) if not WINDOWS and strSocket and Path(strSocket).exists() else None
        strRights = self.tell("SHOW GRANTS")
        if "WITH GRANT OPTION" not in strRights or " ON *.* " not in strRights:
            raise KitError(f"The account {self._strUser} may not make databases and users.")

    def bring(self, intPort: int, intMb: int, dicUsers: Mapping[str, str], pthRun: Path) -> None:
        """Gives each website its database and its user. The first two and the last word are only for the app's own one."""
        self._check(dicUsers)
        if self.running and self._tupChoice == (dict(dicUsers),):
            return
        self.look()
        self._dicUsers = dict(dicUsers)
        pthOrders = self.pthOwn / "orders.sql"
        write_atomic(pthOrders, ("\n".join(self._grants()) + "\n").encode(), blnPrivate=True)
        try:
            with self._as_keeper() as lstWho:
                lstWords = [str(self._tool("mariadb", "mysql")), *lstWho, "--batch"]
                intCode, strSaid = run_long(lstWords, Task("Database"), dblLimit=120, pthInput=pthOrders)
        finally:
            pthOrders.unlink(missing_ok=True)
        if intCode:
            raise KitError(strSaid.strip()[-200:])
        self._tupChoice = (dict(dicUsers),)

    def stop(self) -> None:
        """Nothing ends. The websites just do not use it any more."""
        self._tupChoice = ()
