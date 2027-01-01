"""The brand of a business, changed from the control panel: its name, its logo and its links."""

from __future__ import annotations

import base64
import binascii
from typing import TYPE_CHECKING, Any

from ... import account, brand, commercial
from ...settings import BrandSettings
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def now(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The brand as it is saved, and if it can be used."""
    objEngine = objHost.objEngine
    objBrand = objEngine.settings.objBrand
    return {
        "may": commercial.may_use(objEngine, brand.SWITCH),
        "on": brand.works(objEngine),
        "name": objBrand.strName,
        "website": objBrand.strWebsite,
        "discord": objBrand.strDiscord,
        "help": objBrand.strHelp,
        "logo": brand.saved_logo(objEngine) is not None,
    }


def keep(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Saves the brand. A logo comes as the text a browser makes of a PNG picture. An empty one takes it away."""
    objEngine = objHost.objEngine
    if not commercial.may_use(objEngine, brand.SWITCH):
        raise SiteError(account.NOT_FREE)
    bytLogo = None
    if isinstance(varLogo := dicAsked.get("logo"), str):
        try:
            bytLogo = base64.b64decode(varLogo, validate=True)
        except (binascii.Error, ValueError) as excError:
            raise SiteError("The picture is not one this app can use.") from excError
    objNew = BrandSettings(*(text_of(dicAsked, strName, 300) for strName in ("name", "website", "discord", "help")))
    try:
        brand.keep(objEngine, objNew, bytLogo)
    except brand.BrandError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, "The brand was changed")


def turn_off(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> None:
    """Shows the app's own name and logo again."""
    brand.turn_off(objHost.objEngine)
    objHost.note(objCaller, "The brand was turned off")


ROUTES = (
    Route("GET", "/api/brand", now, "people"),
    Route("POST", "/api/brand", keep, "people"),
    Route("POST", "/api/brand/off", turn_off, "people"),
)
