"""PHP for one website: its settings, what it may touch, and how it is started.

Every website has a PHP of its own, so one with an error or an old version cannot disturb another one. It gets to its
own folder only, cannot start programs, and knows nothing of the passwords in this app. It still runs as the user of
this computer, so what is in the folder has to come from somebody trusted.
"""

from __future__ import annotations

import contextlib
import os
import ssl
from dataclasses import dataclass
from pathlib import Path

from ..files import write_atomic
from ..hosting import backends, front
from ..hosting.kit import Kit, KitError
from ..layout import WINDOWS
from ..settings import WebsiteSettings
from .kinds import root
from .ports import free_port
from .webserver import Place

# Functions that start other programs. Nearly no website needs them, and nearly every break-in uses them.
_STARTERS = (
    "exec,passthru,shell_exec,system,proc_open,popen,pcntl_exec,pcntl_fork,proc_nice,proc_terminate,"
    "dl,posix_kill,posix_setuid,posix_setgid,posix_seteuid,posix_setegid"
)
# Parts that come as files of their own on Windows. One that a version does not have, or has built in, is left out.
_PARTS = (
    "curl", "fileinfo", "gd", "gd2", "gettext", "gmp", "intl", "mbstring", "exif", "mysqli", "openssl", "pdo_mysql",
    "pdo_sqlite", "pdo_pgsql", "soap", "sockets", "sodium", "sqlite3", "xsl", "zip",
)  # fmt: skip
_LARGEST_LOG = 4 * 1024**2


@dataclass(frozen=True, slots=True)
class Ready:
    """What to start, in which surroundings, and what the web server has to know about it."""

    objPlace: Place
    lstCommand: list[str]
    dicMore: dict[str, str]


def errors_file(pthOwn: Path) -> Path:
    """Where the errors of the website's PHP are written."""
    return pthOwn / "php-errors.txt"


def _first(objSite: WebsiteSettings) -> str:
    """What a WordPress runs before each page: what its owner does not want there. Nothing in its folder is changed."""
    lstLines = []
    if not objSite.blnOldApps:
        lstLines.append(
            "if ( 'xmlrpc.php' === basename( $_SERVER['SCRIPT_FILENAME'] ?? '' ) ) {\n\thttp_response_code( 403 );\n\texit;\n}"
        )
    if not objSite.blnEditsCode:
        strOwn = ""
        with contextlib.suppress(OSError):
            strOwn = (Path(objSite.strFolder) / "wp-config.php").read_text("utf-8", "replace")
        # A second time would be a mistake to PHP.
        if "DISALLOW_FILE_EDIT" not in strOwn:
            lstLines.append("define( 'DISALLOW_FILE_EDIT', true );")
    return "\n".join(lstLines)


def _certificates() -> str:
    """The list of who can be trusted, for a PHP that has none of its own."""
    if strSystem := ssl.get_default_verify_paths().cafile:
        return strSystem
    with contextlib.suppress(ImportError):
        import certifi

        return certifi.where()
    return ""


def surroundings(pthTemp: Path) -> dict[str, str]:
    """What a program needs from the system to start, and nothing that this app knows."""
    if WINDOWS:
        strWindows = os.environ.get("SYSTEMROOT", r"C:\Windows")
        dicPlain = {
            "SystemRoot": strWindows,
            "SystemDrive": os.environ.get("SYSTEMDRIVE", "C:"),
            "PATH": f"{strWindows}\\System32;{strWindows}",
        }
        return {**dicPlain, "TEMP": str(pthTemp), "TMP": str(pthTemp)}
    strPath = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/opt/homebrew/bin"
    return {"PATH": strPath, "LANG": os.environ.get("LANG", "C.UTF-8"), "TMPDIR": str(pthTemp)}


def _ini(objSite: WebsiteSettings, pthProgram: Path, pthOwn: Path, intDatabase: int, pthDatabase: Path | None) -> str:
    """The settings of PHP itself."""
    pthTemp = pthOwn / "temp"
    lstAllowed = [str(root(Path(objSite.strFolder).resolve())) + os.sep, str(pthTemp.resolve()) + os.sep]
    pthFirst = pthOwn.resolve() / "first.php"
    if strFirst := _first(objSite):
        write_atomic(pthFirst, f"<?php\n// Written by the app at each start. Changes here are lost.\n{strFirst}\n".encode())
        lstAllowed.append(str(pthFirst))
    strAllowed = os.pathsep.join(lstAllowed)
    dicAll: dict[str, str | int] = {
        "memory_limit": f"{objSite.intMemoryMb}M",
        "upload_max_filesize": f"{objSite.intUploadMb}M",
        # A form has a little more in it than the file.
        "post_max_size": f"{objSite.intUploadMb + 8}M",
        "max_file_uploads": 50,
        "max_execution_time": objSite.intSeconds,
        "max_input_time": objSite.intSeconds,
        "max_input_vars": 5000,
        "expose_php": 0,
        "display_errors": 0,
        "display_startup_errors": 0,
        "log_errors": 1,
        "error_log": f'"{errors_file(pthOwn)}"',
        "error_reporting": "E_ALL & ~E_DEPRECATED",
        "open_basedir": f'"{strAllowed}"',
        "upload_tmp_dir": f'"{pthTemp}"',
        "sys_temp_dir": f'"{pthTemp}"',
        "session.save_path": f'"{pthTemp}"',
        "session.use_strict_mode": 1,
        "session.cookie_httponly": 1,
        "session.cookie_samesite": "Lax",
        "allow_url_include": 0,
        "enable_dl": 0,
        # Finds the script in front of more words, as in /index.php/news. The web server only lets scripts through that
        # are there, so a picture with PHP in it still never runs.
        "cgi.fix_pathinfo": 1,
        "cgi.force_redirect": 0,
        "default_charset": '"UTF-8"',
        # Not for PHP. A website can ask for them, as the WordPress of this app does.
        "xkpal.website": 1,
        "xkpal.address": f'"{front.clean_name(objSite.strAddress)}"',
    }
    if strFirst:
        dicAll["auto_prepend_file"] = f'"{pthFirst}"'
    if not objSite.blnStartsPrograms:
        dicAll["disable_functions"] = f'"{_STARTERS}"'
    if intDatabase:
        # Most websites ask for "localhost". This way they find the database there without knowing its port.
        dicAll["mysqli.default_port"] = intDatabase
        if pthDatabase is not None:
            dicAll["mysqli.default_socket"] = dicAll["pdo_mysql.default_socket"] = f'"{pthDatabase}"'
    if strTrusted := _certificates():
        dicAll["openssl.cafile"] = dicAll["curl.cainfo"] = f'"{strTrusted}"'
    lstLines = [f"{strName} = {varValue}" for strName, varValue in dicAll.items()]
    if WINDOWS:
        pthParts = pthProgram.parent / "ext"
        lstLines.append(f'extension_dir = "{pthParts}"')
        lstLines += [f"extension = {strPart}" for strPart in _PARTS if (pthParts / f"php_{strPart}.dll").is_file()]
        if (pthParts / "php_opcache.dll").is_file():
            lstLines.append("zend_extension = opcache")
    lstLines += ["opcache.enable = 1", "opcache.memory_consumption = 64", "opcache.validate_timestamps = 1"]
    return "; Written by the app at each start. Changes here are lost.\n" + "\n".join(lstLines) + "\n"


def _pool(objSite: WebsiteSettings, pthSocket: Path) -> str:
    """The settings of the part that keeps a few of them ready, on Linux and Mac."""
    return f"""[global]
daemonize = no
error_log = /dev/stderr
log_level = warning
[website]
listen = {pthSocket}
listen.mode = 0600
pm = ondemand
pm.max_children = {objSite.intWorkers}
pm.process_idle_timeout = 60s
pm.max_requests = 500
request_terminate_timeout = {objSite.intSeconds + 5}s
clear_env = yes
catch_workers_output = yes
decorate_workers_output = no
security.limit_extensions = .php
"""


def prepare(
    objKit: Kit,
    objSite: WebsiteSettings,
    pthOwn: Path,
    pthRun: Path,
    intDatabase: int = 0,
    pthDatabase: Path | None = None,
) -> Ready:
    """Writes the settings for one website. ``pthOwn`` is its folder in the app, ``pthRun`` a short one for this start.

    ``intDatabase`` and ``pthDatabase`` say where the database listens.
    """
    objProgram = backends.php(objSite.strPhp)
    if objProgram is None:
        raise KitError("This PHP is not offered on this system.")
    if not WINDOWS and not os.geteuid():
        raise KitError("PHP does not run for an administrator. Start the app as a normal user.")
    pthProgram = objKit.file(objProgram)
    (pthOwn / "temp").mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        pthOwn.chmod(0o700)
        if errors_file(pthOwn).stat().st_size > _LARGEST_LOG:
            errors_file(pthOwn).unlink()
    pthIni = pthOwn / "php.ini"
    write_atomic(pthIni, _ini(objSite, pthProgram, pthOwn, intDatabase, pthDatabase).encode())
    if WINDOWS:
        intPort = free_port()
        dicMore = {
            **surroundings(pthOwn / "temp"),
            "PHP_FCGI_CHILDREN": str(objSite.intWorkers),
            "PHP_FCGI_MAX_REQUESTS": "500",
            "FCGI_WEB_SERVER_ADDRS": "127.0.0.1",
        }
        lstCommand = [str(pthProgram), "-b", f"127.0.0.1:{intPort}", "-c", str(pthIni)]
        return Ready(Place(objSite, intPhpPort=intPort), lstCommand, dicMore)
    pthSocket = pthRun / f"{objSite.strId}.sock"
    pthPool = pthOwn / "php-fpm.conf"
    write_atomic(pthPool, _pool(objSite, pthSocket).encode())
    # The system's own settings load the parts of PHP, and ours come after them.
    dicMore = surroundings(pthOwn / "temp")
    if objProgram.blnInPlace:
        dicMore["PHP_INI_SCAN_DIR"] = f"{os.pathsep}{pthOwn / 'last'}"
        (pthOwn / "last").mkdir(exist_ok=True)
        write_atomic(pthOwn / "last" / "last.ini", pthIni.read_bytes())
    lstCommand = [str(pthProgram), "-F", "-y", str(pthPool), "-c", str(pthIni)]
    return Ready(Place(objSite, pthSocket=pthSocket), lstCommand, dicMore)
