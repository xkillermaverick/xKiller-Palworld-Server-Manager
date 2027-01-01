"""Your own logo, name and links.

On the control panel, at the top left and on its sign-in page, anybody can have them. The app itself and everything that
shows while something loads say xKiller Clan, unless there is a commercial license (``commercial.py``). When the license
ends, they say so again, and what was typed is kept. The page About always says whose work the app is.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import commercial, doubt, webpicture
from .airlock import AirlockError, gate
from .files import replace_with_retry
from .logo import LogoChanged
from .settings import BrandSettings
from .site.design import check

if TYPE_CHECKING:
    from .engine import Engine

SWITCH = "brand"  # What this part is called in the features and in the switches of the website.
FILE = "brand.png"
CLAN = "xKiller Clan"
LONGEST = 40
SIDE = 256  # The logo is made this wide and high before it comes here.
# The links a brand can have: where it is kept, what it is called, and its picture.
LINKS = (
    ("strWebsite", "Website", "globe"),
    ("strDiscord", "Discord", "message-circle"),
    ("strHelp", "Help", "circle-question-mark"),
)


class BrandError(Exception):
    """Something about the brand cannot be used. The words are for the user."""


def works(objEngine: Engine) -> bool:
    """Says if the app itself and the loading screens show it now, which takes a license."""
    return objEngine.objFeatures.is_on(SWITCH)


def on_panel(objEngine: Engine) -> bool:
    """Says if the control panel shows it now."""
    return objEngine.settings.objBrand.blnPanel or works(objEngine)


def name(objEngine: Engine) -> str:
    """What stands beside the logo in the app. Empty when it is the app's own."""
    return objEngine.settings.objBrand.strName if works(objEngine) else ""


def panel_name(objEngine: Engine) -> str:
    """What stands beside the logo on the control panel. Empty when it is that of the server."""
    return objEngine.settings.objBrand.strName if on_panel(objEngine) else ""


def saved_logo(objEngine: Engine) -> Path | None:
    """The logo somebody saved, whether it is shown now or not."""
    pthLogo = objEngine.objPaths.pthRoot / FILE
    return pthLogo if webpicture.usable(pthLogo) else None


def logo(objEngine: Engine) -> Path | None:
    """The logo to show instead of the app's own, in the app and while something loads."""
    return saved_logo(objEngine) if works(objEngine) else None


def panel_logo(objEngine: Engine) -> Path | None:
    """The logo to show on the control panel instead of the app's own."""
    return saved_logo(objEngine) if on_panel(objEngine) else None


def loading(objEngine: Engine) -> str:
    """What stands below the logo while something loads."""
    objBrand = objEngine.settings.objBrand
    return (objBrand.strLoading or objBrand.strName if works(objEngine) else "") or CLAN


def links(objEngine: Engine) -> list[dict[str, str]]:
    """Where the menu behind the logo leads, besides the pages of the app."""
    if not on_panel(objEngine):
        return []
    objBrand = objEngine.settings.objBrand
    return [
        {"name": strTitle, "icon": strIcon, "link": strLink}
        for strPlace, strTitle, strIcon in LINKS
        if (strLink := getattr(objBrand, strPlace))
    ]


def address(strTyped: str) -> str:
    """A web address or an email address as a link. Raises BrandError for everything else."""
    strClean = strTyped = strTyped.strip()[:300]
    if not strClean:
        return ""
    if "@" in strClean and "/" not in strClean and ":" not in strClean:
        strClean = f"mailto:{strClean}"
    strLink = check.link(strClean)
    if not strLink.startswith(("https://", "http://", "mailto:")):
        raise BrandError(f"{strTyped} is not a web address or an email address.")
    return strLink


def keep(objEngine: Engine, objNew: BrandSettings, bytLogo: bytes | None = None) -> None:
    """Saves it and shows it. The logo stays with None, and goes with empty bytes."""
    objClean = replace(
        objNew,
        strName=" ".join(check.words(objNew.strName, LONGEST).split()),
        strLoading=" ".join(check.words(objNew.strLoading, LONGEST).split()),
        blnPanel=True,
    )
    for strPlace, _strTitle, _strIcon in LINKS:
        setattr(objClean, strPlace, address(getattr(objClean, strPlace)))
    if bytLogo:
        _take(objEngine.objPaths.pthRoot, bytLogo)
    elif bytLogo is not None:
        (objEngine.objPaths.pthRoot / FILE).unlink(missing_ok=True)
    objEngine.settings.objBrand = objClean
    # Without a license it ends at the control panel.
    objEngine.settings.dicFeatures[SWITCH] = commercial.may_use(objEngine, SWITCH)
    objEngine.save_settings()
    objEngine.objBus.publish(LogoChanged())


def turn_off(objEngine: Engine) -> None:
    """Everything looks like the app again. What was typed is kept."""
    objEngine.settings.dicFeatures[SWITCH] = objEngine.settings.objBrand.blnPanel = False
    objEngine.save_settings()
    objEngine.objBus.publish(LogoChanged())


def _take(pthRoot: Path, bytLogo: bytes) -> None:
    """Checks a logo in a closed folder, and keeps only its dots, painted again."""
    with gate.closed(pthRoot) as pthFolder:
        pthNew = pthFolder / FILE
        pthNew.write_bytes(bytLogo)
        if doubt.picture(bytLogo) or not webpicture.usable(pthNew):
            raise BrandError("The picture is not one this app can use.")
        try:
            gate.picture_or_film(pthNew)
        except AirlockError as excError:
            raise BrandError(str(excError)) from excError
        replace_with_retry(pthNew, pthRoot / FILE)
