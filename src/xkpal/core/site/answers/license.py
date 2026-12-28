"""The commercial license on the control panel, for a server whose own screen nobody looks at."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import account, commercial
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def to_read(objHost: Host, objCaller: Caller) -> dict[str, Any] | None:
    """What somebody who looks after this app has to read now, as in the window, and if it can be a false alarm.

    ``sent`` says if the website's owner hears of a false alarm.
    """
    if objCaller.linked or objCaller.objMember.strCustomer or not objCaller.objPerson.may("people"):
        return None
    objEngine = objHost.objEngine
    if strWords := objEngine.objLicense.notice:
        return {"words": strWords, "report": False}
    if strWords := objEngine.objReminder.notice:
        return {"words": strWords, "report": objEngine.objUsage.can_report, "sent": objEngine.objUsage.activation}
    return None


def use(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Enters a product key."""
    try:
        account.use_key(objHost.objEngine, text_of(dicAsked, "key", 600).strip())
    except (RuntimeError, OSError) as excError:
        raise SiteError(str(excError)) from excError
    if not commercial.licensed(objHost.objEngine):
        raise SiteError("This product key is not a commercial license.")
    objHost.note(objCaller, "Product key entered")


def report(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Says that this is no business. The website's owner looks at it."""
    if not objHost.objEngine.objUsage.can_report:
        raise SiteError("This was looked at already.")
    objHost.objEngine.objUsage.report(text_of(dicAsked, "note", 300))
    objHost.note(objCaller, "False alarm reported")


def read(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> None:
    """Puts the words away until the next time."""
    for objPart in (objHost.objEngine.objLicense, objHost.objEngine.objReminder):
        if objPart.notice:
            objPart.read()
            return


ROUTES = (
    Route("POST", "/api/license/use", use, "people"),
    Route("POST", "/api/license/report", report, "people"),
    Route("POST", "/api/license/read", read, "people"),
)
