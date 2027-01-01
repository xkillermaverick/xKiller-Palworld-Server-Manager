"""What opens behind the logo in the sidebar, and the question for the brand of a business."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QBuffer, QByteArray, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QLabel, QLineEdit, QMenu

from ..core import account, brand, commercial, free
from ..core.airlock import AirlockError, gate
from ..core.language import Name, shown
from ..core.linked import neighbours
from ..core.settings import BrandSettings
from . import theme
from .license import NeedsLicense
from .links import go, show_place
from .widgets import Ask, button, label, row

if TYPE_CHECKING:
    from .window import Window

SHOWN = 64  # How large the logo stands in the question.
FIELDS = (
    ("strName", "Name", "Wolf Hosting", brand.LONGEST),
    ("strWebsite", "Website", "example.com", 300),
    ("strDiscord", "Discord", "discord.gg/…", 300),
    ("strHelp", "Help", "help@example.com", 300),
)


def fill(mnuHome: QMenu, frmWindow: Window) -> None:
    """Fills the menu behind the logo: the other servers, the websites, the links of the brand, and the brand itself."""
    objEngine, dblRatio = frmWindow.objEngine, frmWindow.devicePixelRatioF()

    def add(strIcon: str, strWords: str, fncDoes: Callable[[], object]) -> None:
        """One line with a small picture."""
        actNew = mnuHome.addAction(shown(strWords), fncDoes)
        actNew.setIcon(QIcon(theme.icon(strIcon, "soft", 16, dblRatio)))

    lstNames = neighbours.here()
    if len(lstNames) > 1:
        for strName in lstNames:
            strIcon = "check" if strName == objEngine.objPaths.strProfile else "server"
            add(strIcon, Name(strName) if strName else "First server", lambda strName=strName: _window(frmWindow, strName))
        mnuHome.addSeparator()
    objSite = objEngine.objFeatures.get("site")
    if objSite is not None and objSite.objServer is not None and objSite.objServer.open:
        add("panels-top-left", "Control panel", lambda: go(objSite.objHost.own_address("overview")))
        if objSite.objHost.options.blnWebsite:
            add("globe", "Your website", lambda: go(objSite.objDoor.address or objSite.objHost.address()))
    for dicLink in brand.links(objEngine):
        # Nobody writes an email to himself.
        if not dicLink["link"].startswith("mailto:"):
            add(dicLink["icon"], dicLink["name"], lambda strLink=dicLink["link"]: go(strLink))
    if objEngine.objLayout is not None and not objEngine.distant:
        pthServer = objEngine.objLayout.pthRoot
        add("folder", "Server folder", lambda: show_place(pthServer))
    mnuHome.addSeparator()
    add("gem", "Your brand", lambda: change(frmWindow))
    add("info", "About", lambda: frmWindow.open("about"))


def _window(frmWindow: Window, strName: str) -> None:
    """Brings the window of another server forward."""
    if strName != frmWindow.objEngine.objPaths.strProfile:
        frmWindow.objBridge.attempt(lambda: neighbours.open_window(strName))


def square(pthPicture: Path, pthWork: Path) -> bytes:
    """Makes a square PNG of any picture. Raises BrandError when it is none."""
    try:
        with gate.closed(pthWork) as pthFolder:
            objChecked = gate.picture_or_film(gate.bring(pthPicture, pthFolder, gate.MOST_PICTURE))
            imgFrom = QImage(str(objChecked.pthFile))
    except AirlockError as excError:
        raise brand.BrandError(str(excError)) from excError
    if imgFrom.isNull():
        raise brand.BrandError("The picture is not one this app can use.")
    imgSmall = imgFrom.scaled(
        brand.SIDE, brand.SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    imgLogo = QImage(brand.SIDE, brand.SIDE, QImage.Format.Format_ARGB32_Premultiplied)
    imgLogo.fill(Qt.GlobalColor.transparent)
    pntCanvas = QPainter(imgLogo)
    pntCanvas.drawImage((brand.SIDE - imgSmall.width()) // 2, (brand.SIDE - imgSmall.height()) // 2, imgSmall)
    pntCanvas.end()
    bytAll = QByteArray()
    objBuffer = QBuffer(bytAll)
    objBuffer.open(QBuffer.OpenModeFlag.WriteOnly)
    imgLogo.save(objBuffer, "PNG")
    return bytes(bytAll)


class YourBrand(Ask):
    """Asks for the name, the logo and the links."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows what is saved."""
        super().__init__(frmWindow, "Your brand", "On the control panel, its sign-in page and in this window.", "Save")
        self.objEngine, self.bytLogo = frmWindow.objEngine, None
        self.lblLogo = QLabel()
        self.btnNone = button("Remove", lambda: self._show(b""))
        self.layFields.addLayout(row(self.lblLogo, button("Choose a picture", self._choose), self.btnNone, 1))
        self.layFields.addSpacing(8)
        self.dicFields: dict[str, QLineEdit] = {}
        for strPlace, strTitle, strSample, intMost in FIELDS:
            txtField = self.dicFields[strPlace] = QLineEdit(getattr(self.objEngine.settings.objBrand, strPlace))
            txtField.setPlaceholderText(strSample)
            txtField.setMaxLength(intMost)
            txtField.setAccessibleName(shown(strTitle))
            lblTitle = label(strTitle, "name")
            lblTitle.setBuddy(txtField)
            self.layFields.addWidget(lblTitle)
            self.layFields.addWidget(txtField)
            self.layFields.addSpacing(6)
        if brand.works(self.objEngine):
            self.layButtons.insertWidget(0, button("Turn off", self._turn_off))
        self._draw(brand.saved_logo(self.objEngine))

    def _draw(self, varLogo: Path | bytes | None) -> None:
        """Shows a logo, or the room without one."""
        pixLogo = QPixmap(str(varLogo)) if isinstance(varLogo, Path) else QPixmap()
        if isinstance(varLogo, bytes):
            pixLogo.loadFromData(varLogo, "PNG")
        dblRatio = self.devicePixelRatioF()
        if not pixLogo.isNull():
            pixLogo = pixLogo.scaledToWidth(round(SHOWN * dblRatio), Qt.TransformationMode.SmoothTransformation)
            pixLogo.setDevicePixelRatio(dblRatio)
        self.lblLogo.setPixmap(pixLogo)
        self.lblLogo.setVisible(not pixLogo.isNull())
        self.btnNone.setVisible(not pixLogo.isNull())

    def _show(self, bytLogo: bytes) -> None:
        """Keeps another logo until it is saved. Without bytes it goes."""
        self.bytLogo = bytLogo
        self._draw(bytLogo or None)

    def _choose(self) -> None:
        """Asks for a picture."""
        strFile, _strKind = QFileDialog.getOpenFileName(
            self, shown("Choose a picture"), "", "Pictures (*.png *.jpg *.jpeg *.webp)"
        )
        if not strFile:
            return
        try:
            self._show(square(Path(strFile), self.objEngine.objPaths.pthRoot))
            self.lblProblem.hide()
        except brand.BrandError as excError:
            self._refuse(excError)

    def _refuse(self, excError: Exception) -> None:
        """Says what is wrong, and stays open."""
        self.lblProblem.setText(shown(str(excError)))
        self.lblProblem.show()

    def _turn_off(self) -> None:
        """Shows the app's own name and logo again."""
        brand.turn_off(self.objEngine)
        self.reject()

    def accept(self) -> None:
        """Saves it. What cannot be used is said right here."""
        objNew = BrandSettings(**{strPlace: txtField.text() for strPlace, txtField in self.dicFields.items()})
        try:
            brand.keep(self.objEngine, objNew, self.bytLogo)
        except (brand.BrandError, OSError) as excError:
            self._refuse(excError)
            return
        super().accept()


def change(frmWindow: Window) -> None:
    """Opens the question for the brand. What it needs is asked first."""
    objEngine = frmWindow.objEngine
    strSwitch = f"business.{brand.SWITCH}"
    if strSwitch not in free.disabled(objEngine) and not commercial.may_use(objEngine, brand.SWITCH):
        objAsk = NeedsLicense(frmWindow, "Your own name and logo are for businesses. Everything else stays free.")
        if objAsk.exec() != NeedsLicense.DialogCode.Accepted:
            return
    if not objEngine.objFeatures.may_use(brand.SWITCH):
        frmWindow.say(account.refusal(objEngine, strSwitch) or account.NOT_FREE, "warn")
        return
    YourBrand(frmWindow).exec()
