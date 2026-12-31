"""A new WordPress in an empty folder: fetched from its makers, and connected to its database.

Whoever opens a new WordPress first becomes its owner. So nobody but this computer can open it before that is done.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import secrets
import shutil
import zipfile
from pathlib import Path

from ..download import DownloadError, download, fetch_bytes, fetch_json
from ..files import open_zip, remove_tree, replace_with_retry, write_atomic
from ..hosting.kit import KitError
from ..settings import WebsiteSettings
from ..tasks import Task
from .database import Database

_VERSIONS = "https://api.wordpress.org/core/version-check/1.7/?locale="
_HOME = "https://downloads.wordpress.org/release/"
_PLAIN = "en_US"
# The languages of this app, under the names WordPress has for them.
_LANGUAGES = {
    "de": "de_DE", "es": "es_ES", "es-419": "es_MX", "fr": "fr_FR", "id": "id_ID", "it": "it_IT", "ja": "ja",
    "ko": "ko_KR", "pl": "pl_PL", "pt-BR": "pt_BR", "ru": "ru_RU", "th": "th", "tr": "tr_TR", "vi": "vi",
    "zh-Hans": "zh_CN", "zh-Hant": "zh_TW",
}  # fmt: skip
# Systems put these into folders by themselves.
_NOTHING = frozenset((".ds_store", "desktop.ini", "thumbs.db", ".directory", "lost+found"))
_KEYS = tuple(f"{strOne}_{strTwo}" for strTwo in ("KEY", "SALT") for strOne in ("AUTH", "SECURE_AUTH", "LOGGED_IN", "NONCE"))
_LARGEST = 512 * 1024**2
_NEW = ".xk-new"
_SETTINGS = r"""<?php
// How WordPress gets to its database. Whoever can read this file can read the whole website.
define( 'DB_NAME', '{name}' );
define( 'DB_USER', '{name}' );
define( 'DB_PASSWORD', '{password}' );
define( 'DB_HOST', 'localhost' );
define( 'DB_CHARSET', 'utf8mb4' );
define( 'DB_COLLATE', '' );
$table_prefix = 'wp_';

// Made by chance for this website. New ones sign everybody out.
{keys}

// The website has more than one address: on this computer, in this network, and its name. It answers under the one
// that was used, but only when it is a number, this computer, or the name that is set in xKiller Palworld Server Manager.
if ( get_cfg_var( 'xkpal.website' ) && isset( $_SERVER['HTTP_HOST'] ) ) {
	$xk_host = strtolower( $_SERVER['HTTP_HOST'] );
	$xk_name = (string) get_cfg_var( 'xkpal.address' );
	if ( $xk_host !== $xk_name && ! preg_match( '/^(localhost|[0-9.]+|\[[0-9a-f:]+\])(:[0-9]+)?$/', $xk_host ) ) {
		$xk_host = $xk_name !== '' ? $xk_name : 'localhost:' . (int) $_SERVER['SERVER_PORT'];
	}
	$xk_home = ( ! empty( $_SERVER['HTTPS'] ) && $_SERVER['HTTPS'] !== 'off' ? 'https://' : 'http://' ) . $xk_host;
	define( 'WP_HOME', $xk_home );
	define( 'WP_SITEURL', $xk_home );
}

define( 'WP_DEBUG', false );

if ( ! defined( 'ABSPATH' ) ) {
	define( 'ABSPATH', __DIR__ . '/' );
}
require_once ABSPATH . 'wp-settings.php';
"""


def fits(pthFolder: Path) -> bool:
    """Says if there is nothing in a folder, so that a new website can go there."""
    with contextlib.suppress(OSError):
        return all(pthOne.name.casefold() in _NOTHING for pthOne in pthFolder.iterdir())
    return False


def _newest(strLanguage: str) -> str:
    """Where the newest version in a language is, or else in English."""
    strWanted = _LANGUAGES.get(strLanguage, _PLAIN)
    varSaid = fetch_json(_VERSIONS + strWanted)
    lstOffers = varSaid.get("offers") if isinstance(varSaid, dict) else None
    dicFound = {}
    for dicOne in lstOffers if isinstance(lstOffers, list) else ():
        if isinstance(dicOne, dict) and str(dicOne.get("download", "")).startswith(_HOME):
            dicFound.setdefault(dicOne.get("locale"), str(dicOne["download"]))
    if strUrl := dicFound.get(strWanted) or dicFound.get(_PLAIN):
        return strUrl
    raise DownloadError("The makers of WordPress do not say where it is.")


def _fetch(strLanguage: str, pthPacked: Path, objTask: Task) -> Path:
    """Downloads it and compares it with its checksum.

    The files in other languages are packed again whenever a translation changes, and for a while the sum is still the one
    of the file before. So a second try comes a little later, and then the English one, which never changes.
    """
    for strWanted, dblWait in ((strLanguage, 5.0), (strLanguage, 0.0), ("en", 0.0)):
        strUrl = _newest(strWanted)
        strSum = fetch_bytes(f"{strUrl}.sha1", intLimit=4096).decode("ascii", "replace").strip().lower()
        download(strUrl, pthPacked, objTask, intLimit=_LARGEST, strName="WordPress")
        with pthPacked.open("rb") as filPacked:
            # Its makers offer no better sum. Nobody can change the file on the way, because the connection is encrypted.
            if hashlib.file_digest(filPacked, lambda: hashlib.sha1(usedforsecurity=False)).hexdigest() == strSum:
                return pthPacked
        pthPacked.unlink()
        objTask.sleep(dblWait)
    raise DownloadError("The download does not match its published checksum, so it was deleted.")


def set_up(objSite: WebsiteSettings, strPassword: str, strLanguage: str, objTask: Task) -> None:
    """Puts WordPress into the empty folder of a website. The folder is empty again when that fails."""
    pthFolder = Path(objSite.strFolder)
    if not fits(pthFolder):
        raise KitError("WordPress needs an empty folder.")
    pthNew = pthFolder / _NEW
    try:
        pthNew.mkdir()
        objTask.update("Downloading WordPress")
        pthPacked = _fetch(strLanguage, pthNew / "wordpress.zip", objTask)
        objTask.update("Unpacking")
        with open_zip(pthPacked) as filZip:
            if sum(objItem.file_size for objItem in filZip.infolist()) > 2 * _LARGEST:
                raise DownloadError("The download of WordPress is too large.")
            # It never writes outside the folder, whatever the names in the file say.
            filZip.extractall(pthNew)
        pthInside = pthNew / "wordpress"
        if not (pthInside / "wp-settings.php").is_file():
            raise DownloadError("The download of WordPress is damaged.")
        strKeys = "\n".join(f"define( '{strKey}', '{secrets.token_urlsafe(48)}' );" for strKey in _KEYS)
        strText = _SETTINGS.replace("{name}", objSite.strDatabase).replace("{password}", strPassword)
        write_atomic(pthInside / "wp-config.php", strText.replace("{keys}", strKeys).encode(), blnPrivate=True)
        objTask.check()
        lstMoved = []
        try:
            for pthOne in list(pthInside.iterdir()):
                replace_with_retry(pthOne, pthFolder / pthOne.name)
                lstMoved.append(pthFolder / pthOne.name)
        except OSError:
            for pthOne in lstMoved:
                remove_tree(pthOne) if pthOne.is_dir() else pthOne.unlink()
            raise
    except zipfile.BadZipFile as excError:
        raise KitError("The download of WordPress is damaged.") from excError
    except DownloadError as excError:
        raise KitError(str(excError)) from excError
    except OSError as excError:
        raise KitError(f"WordPress could not be written: {excError.strerror or excError}") from excError
    finally:
        shutil.rmtree(pthNew, ignore_errors=True)


def has_owner(objDatabase: Database, objSite: WebsiteSettings) -> bool:
    """Says if somebody finished the setup, so that there is a user."""
    if not re.fullmatch(r"\w+", objSite.strDatabase):
        return False
    if not objDatabase.tell(f"SHOW TABLES IN `{objSite.strDatabase}` LIKE 'wp_users'"):
        return False
    return objDatabase.tell(f"SELECT COUNT(*) > 0 FROM `{objSite.strDatabase}`.wp_users") == "1"  # noqa: S608
