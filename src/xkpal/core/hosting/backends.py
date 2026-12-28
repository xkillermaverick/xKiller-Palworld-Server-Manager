"""What websites need besides a web server: PHP in every version its makers still give out, and a database.

On Windows both come from their makers. On Linux and Mac there is no such download, so PHP comes from StaticPHP, which
builds it for every system, or from the system's own store together with the database.
"""

from __future__ import annotations

import functools
from datetime import date

from ..download import fetch_json
from ..layout import MAC, WINDOWS
from ..packages import Package
from .makers import ARM, DOORS, Program, Release, from_system

# Until when the makers close security holes: https://www.php.net/supported-versions.php
PHP_UNTIL = {
    "8.6": date(2030, 12, 31),
    "8.5": date(2029, 12, 31),
    "8.4": date(2028, 12, 31),
    "8.3": date(2027, 12, 31),
    "8.2": date(2026, 12, 31),
    "8.1": date(2025, 12, 31),
    "8.0": date(2023, 11, 26),
    "7.4": date(2022, 11, 28),
}
_STATIC = "https://dl.static-php.dev/v3/php-bin"
_WINDOWS_PHP = "https://downloads.php.net/~windows/releases"
_MARIADB = "https://downloads.mariadb.org/rest-api/mariadb"


def ended(objProgram: Program) -> bool:
    """Says if nobody closes the security holes of this PHP any more."""
    dtmEnd = PHP_UNTIL.get(objProgram.strId.removeprefix("php-"))
    return dtmEnd is not None and date.today() > dtmEnd


def _php_for_windows(strLine: str) -> Release | None:
    """The newest PHP of one line from its makers, in the kind that works behind a web server."""
    varRaw = fetch_json(f"{_WINDOWS_PHP}/releases.json")
    dicLine = varRaw.get(strLine) if isinstance(varRaw, dict) else None
    for strKind, dicKind in dicLine.items() if isinstance(dicLine, dict) else ():
        dicFile = dicKind.get("zip") if isinstance(dicKind, dict) else None
        if strKind.startswith("nts-") and strKind.endswith("-x64") and isinstance(dicFile, dict):
            strPath, strSum = str(dicFile.get("path") or ""), str(dicFile.get("sha256") or "")
            if strPath and len(strSum) == 64 and "/" not in strPath:
                return Release(str(dicLine.get("version") or ""), f"{_WINDOWS_PHP}/{strPath}", strSum)
    return None


def _php_from_static(strLine: str) -> Release | None:
    """The newest PHP of one line from StaticPHP: the large set when there is one, and else the usual one."""
    strSystem = f"{'macos' if MAC else 'linux'}-{'aarch64' if ARM else 'x86_64'}"
    for strSet in ("bulk", "common"):
        varList = fetch_json(f"{_STATIC}/{strSet}/versions.json")
        dicFiles = varList.get("version-files") if isinstance(varList, dict) else None
        strFile = str(dicFiles.get(strLine) or "") if isinstance(dicFiles, dict) else ""
        if not strFile or "/" in strFile:
            continue
        varRaw = fetch_json(f"{_STATIC}/{strSet}/{strFile}")
        dicAll = varRaw.get("artifacts") if isinstance(varRaw, dict) else None
        dicHere = dicAll.get(strSystem) if isinstance(dicAll, dict) else None
        dicFound = dicHere.get("fpm") if isinstance(dicHere, dict) else None
        if isinstance(dicFound, dict) and "/" not in (strName := str(dicFound.get("file") or "/")):
            strVersion, strSum = str(varRaw.get("php-version") or ""), str(dicFound.get("sha256") or "")
            if len(strSum) == 64:
                # The large set counts as another build, so it comes as an update once there is one.
                return Release(
                    strVersion,
                    f"{_STATIC}/{strSet}/{strName}",
                    strSum,
                    int(dicFound.get("size") or 0),
                    strBuild="" if strSet == "common" else strSet,
                )
    return None


def _php(strLine: str) -> Program:
    """One line of PHP. Every line is a program of its own, so websites with different ones run side by side."""
    return Program(
        f"php-{strLine}",
        f"PHP {strLine}",
        "",
        "PHP-3.01",
        "https://www.php.net" if WINDOWS else "https://static-php.dev",
        "php-cgi" if WINDOWS else "php-fpm",
        ("-v",),
        functools.partial(_php_for_windows if WINDOWS else _php_from_static, strLine),
        blnVisual=True,
    )


SYSTEM_PHP = Program(
    "php-system",
    "PHP of your system",
    "",
    "PHP-3.01",
    "https://www.php.net",
    "php-fpm",
    ("-v",),
    lambda: from_system(SYSTEM_PHP),
    Package(
        "PHP",
        "https://www.php.net/manual/en/install.php",
        dicLinux={
            "apt-get": tuple(
                f"php-{strPart}"
                for strPart in ("fpm", "mysql", "sqlite3", "mbstring", "gd", "intl", "xml", "zip", "curl", "bcmath")
            ),
            "dnf": tuple(
                f"php-{strPart}" for strPart in ("fpm", "mysqlnd", "pdo", "mbstring", "gd", "intl", "xml", "bcmath")
            ),
            "zypper": tuple(
                f"php8-{strPart}"
                for strPart in ("fpm", "mysql", "sqlite", "mbstring", "gd", "intl", "zip", "curl", "openssl", "fileinfo")
            ),
            "pacman": ("php-fpm", "php-gd", "php-intl", "php-sqlite"),
        },
        strMac="php",
        # Debian names its service after the version.
        strService="$(cd /usr/lib/systemd/system && ls php*-fpm.service)",
    ),
    ("php-fpm", *(f"php-fpm{strLine}" for strLine in PHP_UNTIL), "php-fpm8"),
    blnInPlace=True,
)
PHPS = tuple(_php(strLine) for strLine in PHP_UNTIL if WINDOWS or strLine in ("8.5", "8.4", "8.3", "8.2"))
# On Windows every PHP is there in full. Elsewhere the one of the system has parts the others lack, such as for WordPress.
ALL_PHPS = PHPS if WINDOWS else (*PHPS, SYSTEM_PHP)


def _mariadb_lines() -> list[tuple[str, str]]:
    """The lines of MariaDB that get fixes for years and still do, the newest first, each with the last day of that."""
    strToday = date.today().isoformat()
    varRaw = fetch_json(f"{_MARIADB}/")
    lstLines = varRaw.get("major_releases") if isinstance(varRaw, dict) else None
    return [
        (str(dicOne.get("release_id") or ""), str(dicOne.get("release_eol_date") or ""))
        for dicOne in (lstLines if isinstance(lstLines, list) else [])
        if dicOne.get("release_status") == "Stable"
        and dicOne.get("release_support_type") == "Long Term Support"
        and str(dicOne.get("release_eol_date") or strToday) >= strToday
    ]


def _mariadb(strLine: str) -> Release | None:
    """The newest MariaDB of one line for Windows."""
    varRaw = fetch_json(f"{_MARIADB}/{strLine}/")
    dicFound = varRaw.get("releases") if isinstance(varRaw, dict) else None
    for strVersion, dicOne in dicFound.items() if isinstance(dicFound, dict) else ():
        for dicFile in dicOne.get("files") or []:
            strName, dicSums = str(dicFile.get("file_name") or ""), dicFile.get("checksum") or {}
            if strName == f"mariadb-{strVersion}-winx64.zip" and len(str(dicSums.get("sha256sum") or "")) == 64:
                return Release(strVersion, f"{_MARIADB}/{strVersion}/{strName}", dicSums["sha256sum"], strLine=strLine)
    return None


def _newest_mariadb() -> Release | None:
    """The newest one of the newest line."""
    return next((objOne for strLine, _strEnd in _mariadb_lines() if (objOne := _mariadb(strLine)) is not None), None)


MARIADB = Program(
    "mariadb",
    "MariaDB",
    "The database most websites want. It does everything MySQL does.",
    "GPL-2.0",
    "https://mariadb.org",
    "bin/mariadbd",
    ("--version",),
    _newest_mariadb if WINDOWS else lambda: from_system(MARIADB),
    Package(
        "MariaDB",
        "https://mariadb.org/download/",
        "mariadb-server",
        {"pacman": ("mariadb",), "apk": ("mariadb", "mariadb-client"), "zypper": ("mariadb",), "xbps-install": ("mariadb",)},
        strMac="mariadb",
        strService="mariadb",
    ),
    ("mariadbd", "mysqld"),
    strRival="MySQL",
    blnVisual=True,
    fncOffered=(
        (lambda: [objOne for strLine, _strEnd in _mariadb_lines() if (objOne := _mariadb(strLine)) is not None])
        if WINDOWS
        else None
    ),
    blnInPlace=not WINDOWS,
)
# Everything the app can install for websites and their addresses.
ALL = (*DOORS, *ALL_PHPS, MARIADB)


def php(strId: str) -> Program | None:
    """The PHP a website uses, by the name in its settings."""
    return next((objOne for objOne in ALL_PHPS if objOne.strId == strId), None)
