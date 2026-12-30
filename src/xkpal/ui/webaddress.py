"""The website's address on the internet: which kind it is, setting it up, and how it is doing."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget

from ..core.hosting import door, front
from ..core.hosting.makers import CLOUDFLARED
from ..core.hosting.tunnel import NameTaken
from ..core.language import shown
from ..core.tasks import Cancelled, Task
from . import names
from .links import go
from .ownserver import OwnServer
from .programs import Pick, ask_install, ask_server, needs
from .widgets import EDGE, Ask, Group, Option, button, label, row, set_role

if TYPE_CHECKING:
    from ..core.parts.site import Site
    from .window import Window

logApp = logging.getLogger(__name__)

WAYS = (
    ("", "None", "Only this network, or a port you forward yourself."),
    (door.DIRECT, "Your domain", "Your router has to forward the ports 80 and 443."),
    (door.TUNNEL, "Your domain through Cloudflare", "Nothing to change in your router."),
    (door.OWN, "Your own web server", "nginx, Apache, Caddy or IIS on this computer."),
    (door.QUICK, "Free address from Cloudflare", "No account needed. It changes each time the app starts."),
)
_NAMED = (door.TUNNEL, door.DIRECT, door.OWN)
# What Cloudflare says about the free one. People should know it before they build on it.
_FREE = "Cloudflare means it for trying things out, and does not promise that it is always there."


class WebAddress(Group):
    """Picks one of them, asks for the name when one is needed, and says how it is going."""

    def __init__(self, frmWindow: Window, fncSite: Callable[[], Site | None], fncAfter: Callable[[], None]) -> None:
        """``fncSite`` gives the running site, and ``fncAfter`` is called when something changed."""
        super().__init__("Address on the internet")
        self.frmWindow, self.objBridge = frmWindow, frmWindow.objBridge
        self.objOptions = frmWindow.objEngine.settings.objSite
        self._fncSite, self._fncAfter = fncSite, fncAfter
        self._objTask: Task | None = None
        self._strPage = ""
        self.dicWays: dict[str, Option] = {}
        for strWay, strTitle, strText in WAYS:
            self.dicWays[strWay] = Option(strTitle, strText, lambda strWay=strWay: self._pick(strWay))
            self.add(self.dicWays[strWay])
        self.lblState = label("")
        self.add(self.lblState)
        self.btnPage = button("Open the page", lambda: go(self._strPage), "primary")
        self.btnName = button("Change name", lambda: self._pick(self.objOptions.strDoor, blnAgain=True))
        self.btnServer = button("Change web server", self._change_server)
        self.btnOwn = button("Show settings", self._show_own)
        self.btnCancel = button("Cancel", self._cancel)
        self.lstButtons = [self.btnPage, self.btnOwn, self.btnName, self.btnServer, self.btnCancel]
        self.wgtButtons = QWidget()
        layButtons = row(*self.lstButtons, 1)
        layButtons.setContentsMargins(EDGE[0], 1, EDGE[2], EDGE[3] + 2)
        self.wgtButtons.setLayout(layButtons)
        self.add(self.wgtButtons, blnJoined=True)
        self.refresh()

    # What is shown

    def refresh(self) -> None:
        """Shows which one is used, and if visitors get through."""
        blnBusy = self._objTask is not None
        for strWay, wgtOption in self.dicWays.items():
            wgtOption.chkMark.setChecked(strWay == self.objOptions.strDoor)
            wgtOption.setEnabled(not blnBusy)
        strWords, strRole = self._words()
        self.lblState.setText(shown(strWords))
        set_role(self.lblState, strRole)
        self.lblState.setVisible(bool(strWords))
        self.btnPage.setVisible(blnBusy and bool(self._strPage))
        self.btnCancel.setVisible(blnBusy)
        self.btnName.setVisible(not blnBusy and self.objOptions.strDoor in _NAMED)
        self.btnOwn.setVisible(not blnBusy and self.objOptions.strDoor == door.OWN)
        self.btnServer.setVisible(not blnBusy and self.objOptions.strDoor == door.DIRECT)
        self.wgtButtons.setVisible(any(not btnOne.isHidden() for btnOne in self.lstButtons))

    def _words(self) -> tuple[str, str]:
        """How it is going, and how good that is."""
        if self._objTask is not None:
            strDetail, _, strPage = self._objTask.strDetail.partition(": https://")
            self._strPage = f"https://{strPage}" if strPage else ""
            return strDetail or "Getting ready", "soft"
        objSite = self._fncSite()
        # Once it works, the address is at the top of the page.
        if not self.objOptions.strDoor or objSite is None or objSite.objDoor.address:
            return "", "soft"
        return (objSite.objDoor.strProblem, "warn") if objSite.objDoor.strProblem else ("Opening the address", "soft")

    # Choosing

    def _pick(self, strWay: str, *, blnAgain: bool = False) -> None:
        """Sets up the one that was picked."""
        objSite = self._fncSite()
        if objSite is None or self._objTask is not None or (strWay == self.objOptions.strDoor and not blnAgain):
            self.refresh()
            return
        strName = self._ask_name(strWay) if strWay in _NAMED else ""
        objPick: Pick | None = Pick(self.objOptions.strWebServer, "")
        objKit = objSite.objDoor.objKit
        tupNew = () if objKit.version(CLOUDFLARED) else (CLOUDFLARED,)
        # Nothing is installed without a question, and only what was picked needs something.
        if strWay == door.QUICK:
            strText = " ".join(shown(strPart) for strPart in (_FREE, needs(tupNew)) if strPart)
            blnGo = Ask.sure(self.frmWindow, "Use a free address?", strText, "Install" if tupNew else "Use it")
        elif strWay == door.TUNNEL:
            blnGo = bool(strName) and ask_install(self.frmWindow, tupNew)
        elif strWay == door.DIRECT and strName and not blnAgain:
            objPick = ask_server(self.frmWindow, objKit, self.objOptions.strWebServer)
            blnGo = objPick is not None
        else:
            blnGo = bool(strName) or not strWay
        if blnGo:
            self._set_up(objSite, strWay, strName, objPick if strWay == door.DIRECT and not blnAgain else None)
        else:
            self.refresh()

    def _show_own(self) -> None:
        """Shows what belongs into the settings of the user's web server."""
        OwnServer(self.frmWindow, {self.objOptions.strDoorName: self.objOptions.intOwnPort}).exec()

    def _change_server(self) -> None:
        """Lets another web server do the same."""
        objSite = self._fncSite()
        if objSite is None or self._objTask is not None:
            return
        objPick = ask_server(self.frmWindow, objSite.objDoor.objKit, self.objOptions.strWebServer)
        if objPick is not None:
            self._set_up(objSite, door.DIRECT, self.objOptions.strDoorName, objPick)

    def _ask_name(self, strWay: str) -> str:
        """Asks for the name until it is one, or until the user backs out."""
        strText = (
            "The domain has to be at Cloudflare. You choose it in the browser next."
            if strWay == door.TUNNEL
            else "At your domain, let this name lead to your internet address."
        )
        strStart = self.objOptions.strDoorName
        tupMore = ("Get a domain", lambda: names.show(self.frmWindow))
        while (
            strTyped := Ask.words(
                self.frmWindow, "What is the address?", strText, "Next", strStart, "play.example.com", tupMore=tupMore
            )
        ) is not None:
            if strName := front.clean_name(strTyped):
                return strName
            strText, strStart = "That is not a name. It looks like play.example.com.", strTyped
        return ""

    def _set_up(
        self, objSite: Site, strWay: str, strName: str, objPick: Pick | None = None, *, blnReplace: bool = False
    ) -> None:
        """Gets the program and opens the address, on another thread."""
        objTask = self._objTask = Task("Opening the address")
        lstTaken: list[str] = []

        def work() -> None:
            """The slow part."""
            try:
                objSite.set_address(
                    strWay,
                    strName,
                    objTask,
                    strServer=objPick.strId if objPick else "",
                    strLine=objPick.strLine if objPick else None,
                    blnReplace=blnReplace,
                )
            except NameTaken as excError:
                lstTaken.append(str(excError))
            except Cancelled:
                logApp.info("Setting up the address was cancelled")

        def ended() -> None:
            """Shows how it went, and asks when the name leads somewhere else."""
            self._objTask, self._strPage = None, ""
            self.refresh()
            self._fncAfter()
            if strWay == door.OWN and self.objOptions.strDoor == door.OWN:
                self._show_own()
            if lstTaken and Ask.sure(
                self.frmWindow,
                "Lead the name here?",
                f"{lstTaken[0]} Whatever is there now cannot be reached under this name any more.",
                "Lead it here",
                blnDanger=True,
            ):
                self._set_up(objSite, strWay, strName, objPick, blnReplace=True)

        self.objBridge.run(work, fncEnded=ended)
        self.refresh()

    def _cancel(self) -> None:
        """Stops setting it up."""
        if self._objTask is not None:
            self._objTask.cancel()
