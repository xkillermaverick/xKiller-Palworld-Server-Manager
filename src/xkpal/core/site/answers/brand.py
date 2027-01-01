"""The own logo, name and links, changed from the control panel. Anybody can have them there."""

from __future__ import annotations

import base64
import binascii
from typing import TYPE_CHECKING, Any

from ... import brand, commercial
from ...settings import BrandSettings
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def now(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """What is saved. ``may`` says if it also counts for the app itself and for the loading screens."""
    objEngine = objHost.objEngine
    objBrand = objEngine.settings.objBrand
    return {
        "may": commercial.may_use(objEngine, brand.SWITCH),
        "on": brand.on_panel(objEngine),
        "name": objBrand.strName,
        "website": objBrand.strWebsite,
        "discord": objBrand.strDiscord,
        "help": objBrand.strHelp,
        "loading": objBrand.strLoading,
        "logo": brand.saved_logo(objEngine) is not None,
    }


def keep(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Saves the brand. A logo comes as the text a browser makes of a PNG picture. An empty one takes it away."""
    objEngine = objHost.objEngine
    bytLogo = None
    if isinstance(varLogo := dicAsked.get("logo"), str):
        try:
            bytLogo = base64.b64decode(varLogo, validate=True)
        except (binascii.Error, ValueError) as excError:
            raise SiteError("The picture is not one this app can use.") from excError
    objNew = BrandSettings(*(text_of(dicAsked, strName, 300) for strName in ("name", "website", "discord", "help")))
    objNew.strLoading = objEngine.settings.objBrand.strLoading
    if commercial.may_use(objEngine, brand.SWITCH) and isinstance(dicAsked.get("loading"), str):
        objNew.strLoading = text_of(dicAsked, "loading", 300)
    try:
        brand.keep(objEngine, objNew, bytLogo)
    except brand.BrandError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, "The logo and the name were changed")


def turn_off(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> None:
    """Shows the app's own name and logo again."""
    brand.turn_off(objHost.objEngine)
    objHost.note(objCaller, "The own logo and name were turned off")


ROUTES = (
    Route("GET", "/api/brand", now, "people"),
    Route("POST", "/api/brand", keep, "people"),
    Route("POST", "/api/brand/off", turn_off, "people"),
)
