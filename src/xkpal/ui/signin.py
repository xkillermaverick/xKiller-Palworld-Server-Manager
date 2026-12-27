"""Signing in with an xKiller account, or with a product key.

The password is typed on the website, and this app never sees it. Nothing is sent before a button is pressed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

from .. import services
from ..core.language import shown
from . import theme
from .widgets import Card, button, label, row

if TYPE_CHECKING:
    from .window import Window

HELP = "Your browser opens the xKiller Clan website. You sign in there, so this app never sees your password."
HINT = "Say yes on the website only when it shows this code. This page goes on by itself."
# The website is silent or busy for a moment. These are worth another try, anything else ends the sign-in.
PASSING = (0, 429, 500, 502, 503, 504)


class CodeView(QWidget):
    """The pair code, one sign to a tile, large enough to read from across the room."""

    WIDE, HIGH, GAP, DASH = 38, 50, 6, 22

    def __init__(self) -> None:
        """Starts without a code."""
        super().__init__()
        self._strCode = ""
        self.setFixedHeight(self.HIGH + 2)

    def show_code(self, strCode: str) -> None:
        """Shows another code. It is read out sign by sign."""
        self._strCode = strCode
        self.setAccessibleName(shown(f"Pair code {' '.join(strCode)}"))
        self.updateGeometry()
        self.update()

    def _step(self, strSign: str) -> int:
        """The room one sign needs."""
        return self.DASH if strSign == "-" else self.WIDE + self.GAP

    def sizeHint(self) -> QSize:
        """As wide as the code."""
        return QSize(sum(map(self._step, self._strCode)) + 2, self.HIGH + 2)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the tiles, smaller when the window is narrow."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        dblScale = min(1.0, self.width() / max(1, self.sizeHint().width()))
        pntCanvas.scale(dblScale, dblScale)
        pntCanvas.setFont(theme.display_font(26))
        intLeft = 1
        for strSign in self._strCode:
            if strSign == "-":
                pntCanvas.setPen(QPen(theme.color("faint"), 2))
                intMiddle = 1 + self.HIGH // 2
                pntCanvas.drawLine(intLeft + 3, intMiddle, intLeft + self.DASH - self.GAP - 5, intMiddle)
            else:
                recTile = QRectF(intLeft, 1, self.WIDE, self.HIGH)
                pntCanvas.setPen(QPen(theme.color("hair"), 1))
                pntCanvas.setBrush(theme.color("field"))
                pntCanvas.drawRoundedRect(recTile, 9, 9)
                pntCanvas.setPen(theme.color("text"))
                pntCanvas.drawText(recTile, Qt.AlignmentFlag.AlignCenter, shown(strSign))
            intLeft += self._step(strSign)


class KeyEntry(QWidget):
    """A field for a product key, behind a link until somebody has one."""

    def __init__(self, frmWindow: Window, fncKeyed: Callable[[], None], *, blnOpen: bool = False) -> None:
        """Starts as a link, or with the field open. ``fncKeyed`` runs once a key was accepted."""
        super().__init__()
        self.objEngine, self.objBridge = frmWindow.objEngine, frmWindow.objBridge
        self._fncKeyed, self._blnOpen = fncKeyed, blnOpen
        layDown = QVBoxLayout(self)
        layDown.setContentsMargins(0, 6, 0, 0)
        layDown.setSpacing(8)
        self.btnKey = button("I have a product key", self._show_field, "link")
        layDown.addWidget(self.btnKey, 0, Qt.AlignmentFlag.AlignLeft)
        self.wgtField = QWidget()
        layField = QVBoxLayout(self.wgtField)
        layField.setContentsMargins(0, 0, 0, 0)
        layField.setSpacing(8)
        self.txtKey = QLineEdit()
        self.txtKey.setPlaceholderText(shown("Product key"))
        self.txtKey.setAccessibleName(shown("Product key"))
        self.txtKey.setMaxLength(80)
        self.txtKey.setMaximumWidth(460)
        self.btnGo = button("Activate", self._use)
        self.btnGo.setEnabled(False)
        self.txtKey.textChanged.connect(lambda strWords: self.btnGo.setEnabled(bool(strWords.strip())))
        self.txtKey.returnPressed.connect(self._use)
        layField.addLayout(row(self.txtKey, self.btnGo, 1))
        layField.addWidget(label("A key activates this app on one computer. It signs nobody in.", "soft"))
        layDown.addWidget(self.wgtField)
        self._show()

    def _show(self) -> None:
        """Shows the link or the field."""
        self.btnKey.setVisible(not self._blnOpen)
        self.wgtField.setVisible(self._blnOpen)

    def _show_field(self) -> None:
        """Opens the field and puts the cursor in it."""
        self._blnOpen = True
        self._show()
        self.txtKey.setFocus()

    def _use(self) -> None:
        """Sends the key. It is wiped from the field once it was accepted, and is never kept."""
        from ..core import account

        strKey = self.txtKey.text().strip()
        if not strKey:
            return
        self.btnGo.setEnabled(False)

        def done(_varNothing: Any) -> None:
            """The key counts."""
            self.txtKey.clear()
            self._fncKeyed()

        self.objBridge.run(
            lambda: account.use_key(self.objEngine, strKey),
            done,
            strSaid="This app is activated.",
            fncEnded=lambda: self.btnGo.setEnabled(bool(self.txtKey.text().strip())),
        )


class SignInPanel(Card):
    """A button to sign in, a code for another device, and a field for a product key."""

    # The browser came back. This arrives from another thread.
    sigRang = Signal()

    def __init__(self, frmWindow: Window, fncSigned: Callable[[Any], None], fncKeyed: Callable[[], None]) -> None:
        """Builds the panel. ``fncSigned`` gets what the website says about the account, ``fncKeyed`` follows a key."""
        super().__init__("Sign in with your xKiller account", HELP)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._fncSigned = fncSigned
        self._objCode: Any = None
        self._objBell: Any = None
        self.layOuter.addSpacing(6)
        self.btnSign = button("Sign in", lambda: self._begin(blnHere=True), "primary")
        self.btnSign.setMinimumSize(150, 40)
        self.btnOther = button("Use another device", lambda: self._begin(blnHere=False))
        self.btnOther.setMinimumHeight(40)
        self.wgtStart = QWidget()
        layStart = row(self.btnSign, self.btnOther, 1)
        layStart.setContentsMargins(0, 0, 0, 0)
        self.wgtStart.setLayout(layStart)
        self.add(self.wgtStart)
        self.wgtCode = CodeView()
        self.lblWhere = label("")
        self.lblHint = label(HINT, "soft")
        for wgtPart in (self.wgtCode, self.lblWhere, self.lblHint):
            self.add(wgtPart)
        self.btnOpen = button("Open the page", self._open)
        self.btnCopy = button("Copy the code", self._copy)
        self.btnStop = button("Cancel", self._stop)
        self.wgtSteps = QWidget()
        laySteps = row(self.btnOpen, self.btnCopy, self.btnStop, 1)
        laySteps.setContentsMargins(0, 6, 0, 0)
        self.wgtSteps.setLayout(laySteps)
        self.add(self.wgtSteps)

        self.wgtKey = KeyEntry(frmWindow, fncKeyed)
        self.add(self.wgtKey)

        self._tmrLook = QTimer(self)
        self._tmrLook.setSingleShot(True)
        self._tmrLook.timeout.connect(self._look)
        self.sigRang.connect(self._rang)
        self._show()

    def _show(self) -> None:
        """Shows the buttons, or the code while the website waits for its person."""
        blnWaiting = self._objCode is not None
        self.wgtStart.setVisible(not blnWaiting)
        for wgtPart in (self.wgtCode, self.lblWhere, self.lblHint, self.wgtSteps):
            wgtPart.setVisible(blnWaiting)
        self.wgtCode.show_code(self._objCode.strCode if self._objCode is not None else "")

    def hold(self, *, blnOffline: bool, blnKeyed: bool) -> None:
        """Rests while offline mode is on. Whoever has a key already is not asked for another."""
        if blnOffline and self._objCode is not None:
            self._stop()
        self.btnSign.setEnabled(not blnOffline)
        self.btnOther.setEnabled(not blnOffline)
        self.wgtKey.setEnabled(not blnOffline)
        self.wgtKey.setVisible(not blnKeyed)
        self._show()

    # Signing in

    def _begin(self, *, blnHere: bool) -> None:
        """Asks the website for a code, and opens its page when the person signs in on this computer."""
        from ..core import account, doorbell

        self.btnSign.setEnabled(False)
        self.btnOther.setEnabled(False)
        strPlace = f"Go to {services.PAIR_WORDS} on any device and type this code."
        self.lblWhere.setText(shown(f"Or go to {services.PAIR_WORDS} and type this code." if blnHere else strPlace))
        self.btnOpen.setText(shown("Open the page again" if blnHere else "Open the page here"))

        def ready(varCode: Any) -> None:
            """The website is waiting, so its page can be opened."""
            self._objCode = varCode
            self._objBell = doorbell.open_bell(self.sigRang.emit)
            self._show()
            if blnHere:
                self._open()
            self._wait()

        def ended() -> None:
            """The buttons can be used again."""
            self.btnSign.setEnabled(True)
            self.btnOther.setEnabled(True)

        self.objBridge.run(lambda: account.ask_code(self.objEngine), ready, fncEnded=ended)

    def _open(self) -> None:
        """Opens the page in the browser."""
        if self._objCode is None:
            return
        intPort = self._objBell.intPort if self._objBell is not None else 0
        if not QDesktopServices.openUrl(QUrl(self._objCode.page(intPort))):
            self.frmWindow.say("No browser could be opened here. Type the code on another device.", "warn")

    def _copy(self) -> None:
        """Puts the code on the clipboard."""
        if self._objCode is not None:
            QGuiApplication.clipboard().setText(self._objCode.strCode)
            self.frmWindow.say("The code was copied.", "good")

    def _wait(self) -> None:
        """Looks again after the time the website asked for."""
        if self._objCode is not None:
            self._tmrLook.start(int(self._objCode.dblEvery * 1000))

    def _stop(self) -> None:
        """Calls the sign-in off, and stops waiting for the browser."""
        self._tmrLook.stop()
        self._objCode = None
        if self._objBell is not None:
            self._objBell.close()
            self._objBell = None
        self._show()

    def _rang(self) -> None:
        """The browser came back from the website, so the answer is probably there."""
        if self._objCode is None:
            return
        self.frmWindow.bring_forward()
        self._tmrLook.stop()
        self._look()

    def _look(self) -> None:
        """Asks the website if its person said yes, and signs in when that is so."""
        from ..core import account, remote

        objCode = self._objCode
        if objCode is None:
            return
        lstSaid: list[Any] = []

        def ask() -> None:
            """One question. A website that is silent for a moment is asked again."""
            try:
                objPass = remote.look_code(objCode)
            except remote.RemoteError as excError:
                if excError.intStatus not in PASSING:
                    raise
                objPass = None
            # Somebody who pressed Cancel meanwhile is not signed in after all.
            if objPass is not None and self._objCode is not objCode:
                remote.leave(objPass.strToken)
                return
            lstSaid.append(account.sign_in(self.objEngine, objPass) if objPass is not None else None)

        def after() -> None:
            """Goes on, waits longer, or gives up. An answer to a sign-in that was called off counts for nothing."""
            if self._objCode is not objCode:
                return
            if lstSaid and lstSaid[0] is None:
                if not self._tmrLook.isActive():
                    self._wait()
                return
            self._stop()
            if lstSaid:
                self._fncSigned(lstSaid[0])

        self.objBridge.run(ask, fncEnded=after)
