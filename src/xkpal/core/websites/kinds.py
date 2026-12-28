"""Looks into a folder and says what kind of website it is, so that nobody has to know what it needs."""

from __future__ import annotations

import contextlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from ..hosting import backends
from ..hosting.kit import Kit

# The oldest PHP that is offered by itself, in the order people should take them.
_USUAL = ("php-8.4", "php-8.5", "php-8.3")


@dataclass(frozen=True, slots=True)
class Kind:
    """What was found, and what a website of this kind needs."""

    strName: str
    # The folder visitors may see. Some keep it inside, so that nobody can open the rest.
    pthFolder: Path
    blnPhp: bool = False
    blnFirstPage: bool = False
    blnDatabase: bool = False

    @property
    def strWords(self) -> str:
        """What a page says about it."""
        return {
            "Files": "No PHP was found in it.",
            "PHP": "It has PHP pages.",
            "App": "A web app was found in it.",
        }.get(self.strName, f"{self.strName} was found in it.")


WORDPRESS = Kind("WordPress", Path(), blnPhp=True, blnFirstPage=True, blnDatabase=True)


def _composer(pthFolder: Path) -> str:
    """The names of everything a PHP website is made of, or nothing."""
    with contextlib.suppress(OSError, ValueError):
        varRaw = json.loads((pthFolder / "composer.json").read_text("utf-8"))
        dicNeeds = varRaw.get("require") if isinstance(varRaw, dict) else None
        return " ".join(dicNeeds) if isinstance(dicNeeds, dict) else ""
    return ""


def look(pthFolder: Path) -> Kind:
    """The kind of a website by the files that only this kind has."""
    # Somebody may have chosen the part for visitors already.
    for pthRoot in (pthFolder, pthFolder.parent):
        pthPublic = pthRoot / "public"
        if pthFolder not in (pthRoot, pthPublic) or not (pthPublic / "index.php").is_file():
            continue
        if (pthRoot / "artisan").is_file():
            return Kind("Laravel", pthPublic, blnPhp=True, blnFirstPage=True, blnDatabase=True)
        if (pthRoot / "symfony.lock").is_file() or "symfony/" in _composer(pthRoot):
            return Kind("Symfony", pthPublic, blnPhp=True, blnFirstPage=True, blnDatabase=True)
    if (pthFolder / "wp-includes").is_dir():
        return replace(WORDPRESS, pthFolder=pthFolder)
    if (pthFolder / "core" / "lib" / "Drupal.php").is_file():
        return Kind("Drupal", pthFolder, blnPhp=True, blnFirstPage=True, blnDatabase=True)
    if (pthFolder / "administrator").is_dir() and (pthFolder / "libraries").is_dir():
        return Kind("Joomla", pthFolder, blnPhp=True, blnFirstPage=True, blnDatabase=True)
    if (pthFolder / "phpbb").is_dir() and (pthFolder / "viewtopic.php").is_file():
        return Kind("phpBB", pthFolder, blnPhp=True, blnDatabase=True)
    if any(pthFolder.glob("*.php")):
        return Kind("PHP", pthFolder, blnPhp=True)
    # An app with a single page: everything it shows is made by its script.
    with contextlib.suppress(OSError):
        strStart = (pthFolder / "index.html").read_text("utf-8", "replace")[:20_000]
        if re.search(r'<div id="(root|app)">\s*</div>', strStart):
            return Kind("App", pthFolder, blnFirstPage=True)
    return Kind("Files", pthFolder)


def root(pthFolder: Path) -> Path:
    """The folder that holds a whole website. Laravel and others keep their code beside the part for visitors."""
    pthAround = pthFolder.parent
    blnInside = pthFolder.name.casefold() == "public" and (pthAround / "composer.json").is_file()
    return pthAround if blnInside else pthFolder


def best_php(objKit: Kit, objKind: Kind) -> str:
    """The PHP to begin with: one that is here already, or else the usual one."""
    if not objKind.blnPhp:
        return ""
    if objKind.blnDatabase and backends.SYSTEM_PHP in backends.ALL_PHPS:
        # The others lack the part that WordPress and others talk to their database with.
        return backends.SYSTEM_PHP.strId
    lstHave = [strId for strId in _USUAL if (objOne := backends.php(strId)) is not None and objKit.version(objOne)]
    return lstHave[0] if lstHave else _USUAL[0]


def database_name(strName: str, lstTaken: list[str]) -> str:
    """A name for a database that no other website has."""
    strPlain = re.sub(r"[^a-z0-9]+", "_", strName.casefold()).strip("_")[:24] or "website"
    strPlain = strPlain if strPlain[0].isalpha() else f"w_{strPlain}"
    return next(
        strTry
        for intOne in range(1, 1000)
        if (strTry := strPlain if intOne == 1 else f"{strPlain}_{intOne}") not in lstTaken
    )
