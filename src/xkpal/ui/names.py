"""Shows where people get a name for their server or website, free or paid."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .. import services
from ..core.hosting.namehosts import GIVERS
from .links import go
from .widgets import Ask, Line, Panel, button

if TYPE_CHECKING:
    from .window import Window

# This has to stand beside the button itself: https://www.ftc.gov/business-guidance/resources/ftcs-endorsement-guides-what-people-are-asking
PAID = "Paid links. xKiller Clan gets a commission when you buy there."


def show(frmWindow: Window) -> None:
    """Opens the list. Each place opens in the browser. None of these links pays anybody."""
    frmList = Ask(frmWindow, "Get a name", "Free names end in the name of the service. A paid one is only yours.", "Done")
    frmList.setMinimumWidth(560)
    pnlList = Panel(blnPlain=True)
    for objSeller in GIVERS:
        btnOpen = button("Open", lambda strPage=objSeller.strPage: go(strPage))
        btnOpen.setAutoDefault(False)
        pnlList.add(Line(objSeller.strName, objSeller.strText, btnOpen), blnJoined=objSeller is GIVERS[0])
    if frmWindow.objEngine.objWebsite.partners:
        btnOffers = button("Open", lambda: go(services.PARTNERS))
        btnOffers.setAutoDefault(False)
        pnlList.add(Line("Offers on xkillerclan.com", PAID, btnOffers))
    frmList.layFields.addWidget(pnlList)
    frmList.btnBack.hide()
    frmList.exec()
