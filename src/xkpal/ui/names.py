"""Shows where people get a name for their server or website, free or paid."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..core.hosting.namehosts import GIVERS
from .links import go
from .widgets import Ask, Line, Panel, button


def show(wgtParent: QWidget) -> None:
    """Opens the list. Each place opens in the browser."""
    frmList = Ask(wgtParent, "Get a name", "Free names end in the name of the service. A paid one is only yours.", "Done")
    pnlList = Panel(blnPlain=True)
    for objSeller in GIVERS:
        btnOpen = button("Open", lambda strPage=objSeller.strPage: go(strPage))
        btnOpen.setAutoDefault(False)
        pnlList.add(Line(objSeller.strName, objSeller.strText, btnOpen), blnJoined=objSeller is GIVERS[0])
    frmList.layFields.addWidget(pnlList)
    frmList.btnBack.hide()
    frmList.exec()
