"""Signing in with an xKiller account. The password is typed on the website, and this app never sees it."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from .widgets import Group, button, label

if TYPE_CHECKING:
    from .window import Window

HELP = "Your browser opens the xKiller Clan website. You sign in there, so this app never sees your password."
# The website is silent or busy for a moment. These are worth another try, anything else ends the sign-in.
PASSING = (0, 429, 500, 502, 503, 504)


class SignInPanel(Group):
    """One button, and after it was pressed the code to compare with the website."""

    def __init__(self, frmWindow: Window, fncSigned: Callable[[Any], None]) -> None:
        """Builds the panel. ``fncSigned`` gets the account once its person said yes on the website."""
        super().__init__("Sign in with your xKiller account", HELP)
        self.objEngine, self.objBridge = frmWindow.objEngine, frmWindow.objBridge
        self._fncSigned = fncSigned
        self._objSign: Any = None
        self.lblEnded = label("", "warn")
        self.add(self.lblEnded)
        self.lblCode = label("", "section")
        self.lblCode.setAccessibleName("Your code")
        self.lblCode.setTextInteractionFlags(self.lblCode.textInteractionFlags().TextSelectableByMouse)
        self.lblHint = label("Say yes on the website only when it shows this code. This page goes on by itself.", "soft")
        self.add(self.lblCode)
        self.add(self.lblHint)
        self.btnSign = button("Sign in", self._begin, "primary")
        self.btnAgain = button("Open the page again", self._open)
        self.btnStop = button("Cancel", self._stop)
        self.add_row(self.btnSign, self.btnAgain, self.btnStop, 1, blnJoined=False)
        self._tmrLook = QTimer(self)
        self._tmrLook.setSingleShot(True)
        self._tmrLook.timeout.connect(self._look)
        self._show()

    def show_ended(self, strWords: str) -> None:
        """Says why an earlier connection ended."""
        self.lblEnded.setText(strWords)
        self.lblEnded.setVisible(bool(strWords))

    def _show(self) -> None:
        """Shows the button, or the code while the website waits for its person."""
        blnWaiting = self._objSign is not None
        self.btnSign.setVisible(not blnWaiting)
        for wgtPart in (self.lblCode, self.lblHint, self.btnAgain, self.btnStop):
            wgtPart.setVisible(blnWaiting)
        self.lblCode.setText(self._objSign.strCode if self._objSign is not None else "")

    def _begin(self) -> None:
        """Asks the website for a sign-in and opens the page."""
        from ..core.parts import remote

        self.btnSign.setEnabled(False)

        def ready(varSign: Any) -> None:
            """The website is waiting, so its page can be opened."""
            self._objSign = varSign
            self._show()
            self._open()
            self._wait()

        self.objBridge.run(lambda: remote.ask_sign_in(self.objEngine), ready, fncEnded=lambda: self.btnSign.setEnabled(True))

    def _open(self) -> None:
        """Opens the page in the browser."""
        if self._objSign is not None:
            QDesktopServices.openUrl(QUrl(self._objSign.page))

    def _wait(self) -> None:
        """Looks again after the time the website asked for."""
        if self._objSign is not None:
            self._tmrLook.start(int(self._objSign.dblEvery * 1000))

    def _stop(self) -> None:
        """Calls the sign-in off."""
        self._tmrLook.stop()
        self._objSign = None
        self._show()

    def _look(self) -> None:
        """Asks the website if its person said yes."""
        from ..core import remote

        objSign = self._objSign
        if objSign is None:
            return
        lstMade: list[Any] = []

        def ask() -> None:
            """One question. A website that is silent for a moment is asked again."""
            try:
                lstMade.append(remote.check_sign_in(objSign))
            except remote.RemoteError as excError:
                if excError.intStatus not in PASSING:
                    raise
                lstMade.append(None)

        def after() -> None:
            """Goes on, waits longer, or gives up. An answer to a sign-in that was called off counts for nothing."""
            if self._objSign is not objSign:
                return
            if lstMade and lstMade[0] is None:
                self._wait()
                return
            self._stop()
            if lstMade:
                self._fncSigned(lstMade[0])

        self.objBridge.run(ask, fncEnded=after)
