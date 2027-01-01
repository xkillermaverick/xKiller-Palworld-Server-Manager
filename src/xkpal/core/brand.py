"""A business's own brand: its name, its logo and its links, in the window and on the control panel.

It needs a commercial license, as renting out servers does (``commercial.py``). When the license ends, the app looks
like itself again, and the brand is kept until there is one again. The page About always says whose work the app is.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import doubt, webpicture
from .airlock import AirlockError, gate
from .files import replace_with_retry
from .logo import LogoChanged
from .settings import BrandSettings
from .site.design import check

if TYPE_CHECKING:
    from .engine import Engine

SWITCH = "brand"  # What this part is called in the features and in the switches of the website.
FILE = "brand.png"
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
    """Says if the app shows the brand now."""
    return objEngine.objFeatures.is_on(SWITCH)


def name(objEngine: Engine) -> str:
    """What stands beside the logo. Empty while there is no brand."""
    return objEngine.settings.objBrand.strName if works(objEngine) else ""


def saved_logo(objEngine: Engine) -> Path | None:
    """The logo somebody saved, whether it is shown now or not."""
    pthLogo = objEngine.objPaths.pthRoot / FILE
    return pthLogo if webpicture.usable(pthLogo) else None


def logo(objEngine: Engine) -> Path | None:
    """The logo to show instead of the app's own."""
    return saved_logo(objEngine) if works(objEngine) else None


def links(objEngine: Engine) -> list[dict[str, str]]:
    """Where the menu behind the logo leads, besides the pages of the app."""
    if not works(objEngine):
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
    """Saves the brand and turns it on. The logo stays with None, and goes with empty bytes."""
    objClean = replace(objNew, strName=" ".join(check.words(objNew.strName, LONGEST).split()))
    for strPlace, _strTitle, _strIcon in LINKS:
        setattr(objClean, strPlace, address(getattr(objClean, strPlace)))
    if bytLogo:
        _take(objEngine.objPaths.pthRoot, bytLogo)
    elif bytLogo is not None:
        (objEngine.objPaths.pthRoot / FILE).unlink(missing_ok=True)
    objEngine.settings.objBrand = objClean
    objEngine.settings.dicFeatures[SWITCH] = True
    objEngine.save_settings()
    objEngine.objBus.publish(LogoChanged())


def turn_off(objEngine: Engine) -> None:
    """The app looks like itself again. The brand is kept."""
    objEngine.settings.dicFeatures[SWITCH] = False
    objEngine.save_settings()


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
