"""What everybody may use without a license. The website's owner decides it with one switch for each part, for all apps.

``assets/free.json`` says what counts until the website has answered. ``true`` is free for
everybody, ``false`` needs a license or an activated account. The website answers with the same names, and what it says
counts more. A name never changes once it was in a release.

The website can also disable a part for everybody, with or without a license, for example when it does damage. It says why.
That can count only from one version of Palworld on, or only up to one version of the app, when the next one repairs it.
It ends by itself when the website has not repeated it for some time, so a website that is gone holds nothing back.

A few things have no switch, so that nobody is ever shut out of an own server: starting and stopping it, its folder and
how it runs, going back to a backup, app updates, and everything that leads to a license.
"""

from __future__ import annotations

import functools
import time
from typing import TYPE_CHECKING

from .. import __version__
from . import versions
from .features import FEATURES
from .files import read_json
from .paths import asset
from .settings import DisabledSettings

if TYPE_CHECKING:
    from .engine import Engine

# The pages of the window and of the control panel that work without an optional part being on.
PAGES = {
    "players": "Players",
    "console": "Console",
    "world": "World settings",
    "tuneup": "Tune-up",
    "worldtools": "World tools",
    "backups": "Backups by hand",
    "paldefender": "PalDefender",
    "appearance": "Appearance",
    "files": "Files on your website",
    "website": "Design of your website",
}

FREE = {
    "discord.status": "Server status in Discord",
    "discord.commands": "Commands in Discord",
    "discord.alerts": "Alerts in Discord",
    **{objFeature.strSwitch: objFeature.strTitle for objFeature in FEATURES if objFeature.strId != "app_updates"},
    **{f"page.{strPage}": strTitle for strPage, strTitle in PAGES.items()},
    "tool.versions": "Older Palworld versions",
    "tool.trial": "Testing updates on a copy",
}

# Pages of the control panel that show an optional part. The switch of that part counts for them.
PARTS = {"timetable": "part.timetable"}

# How long a part stays disabled after the website said so for the last time, in seconds.
_KEPT = 14 * 86400


@functools.cache
def usual() -> dict[str, bool]:
    """What is free as long as the website says nothing."""
    varStored = read_json(asset("free.json"))
    dicStored = varStored if isinstance(varStored, dict) else {}
    return {strName: dicStored.get(strName) is not False for strName in FREE}


def is_free(objEngine: Engine, strName: str) -> bool:
    """Says if everybody may use this now. A name nobody ever listed is free."""
    return objEngine.settings.objRemote.dicFree.get(strName, usual().get(strName, True))


def read_disabled(varSaid: object) -> list[DisabledSettings]:
    """The parts the website disabled. Each is a name, or a name with the versions it counts for."""
    lstFound = []
    for varOne in varSaid if isinstance(varSaid, list) else []:
        dicOne = varOne if isinstance(varOne, dict) else {"name": varOne}
        strName, strPalworld, strApp = (dicOne.get(strField, "") for strField in ("name", "palworld", "app"))
        if strName in FREE and isinstance(strPalworld, str) and isinstance(strApp, str):
            lstFound.append(DisabledSettings(strName, strPalworld[:20], strApp[:20]))
    return lstFound


def disabled(objEngine: Engine) -> set[str]:
    """The parts that nobody can use at the moment."""
    objRemote = objEngine.settings.objRemote
    if time.time() - objRemote.dblHeard >= _KEPT:
        return set()
    return {objOne.strName for objOne in objRemote.lstDisabled if _counts_here(objEngine, objOne)}


def _counts_here(objEngine: Engine, objOne: DisabledSettings) -> bool:
    """Says if it is meant for these versions. One that is not known counts, because this protects somebody."""
    if objOne.strApp and versions.newer(__version__, objOne.strApp):
        return False
    if objOne.strPalworld and objEngine.objLayout is not None:
        strHere = objEngine.objVersions.know(versions.identify(objEngine.objLayout)).called
        return not versions.newer(objOne.strPalworld, strHere)
    return True


def why(objEngine: Engine, strName: str) -> str:
    """The website's own words about a part, or nothing."""
    return objEngine.settings.objRemote.dicWhy.get(strName, "")


def switch_of(strPage: str) -> str:
    """The name of the switch on the website that a page listens to. Nothing for a page that always works."""
    return PARTS.get(strPage) or (f"page.{strPage}" if strPage in PAGES else "")


def closed_pages(objEngine: Engine) -> set[str]:
    """The pages that this app may not open now."""
    from . import account

    return {strPage for strPage in PAGES if not account.works(objEngine, f"page.{strPage}")}
