"""What everybody may use without a license. The website's owner decides it with one switch for each part, for all apps.

``assets/free.json`` says what counts until the website has answered. It can be changed by hand: ``true`` is free for
everybody, ``false`` needs a license or an activated account. The website answers with the same names, and what it says
counts more. A name never changes once it was in a release.

A few things have no switch, so that nobody is ever shut out of an own server: starting and stopping it, its folder and
how it runs, going back to a backup, app updates, and everything that leads to a license.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from .features import FEATURES
from .files import read_json
from .paths import asset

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


@functools.cache
def usual() -> dict[str, bool]:
    """What is free as long as the website says nothing."""
    varStored = read_json(asset("free.json"))
    dicStored = varStored if isinstance(varStored, dict) else {}
    return {strName: dicStored.get(strName) is not False for strName in FREE}


def is_free(objEngine: Engine, strName: str) -> bool:
    """Says if everybody may use this now. A name nobody ever listed is free."""
    return objEngine.settings.objRemote.dicFree.get(strName, usual().get(strName, True))


def closed_pages(objEngine: Engine) -> set[str]:
    """The pages that this app may not open now."""
    from . import account

    if account.activated(objEngine):
        return set()
    return {strPage for strPage in PAGES if not is_free(objEngine, f"page.{strPage}")}
