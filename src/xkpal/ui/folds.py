"""Parts that can be on or off: a switch with its choices behind it, a card for several, and an inviting first screen."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QVBoxLayout, QWidget

from ..core.language import shown
from . import theme
from .badges import BADGES
from .bridge import Bridge
from .closed import Closed
from .flow import Flow
from .focus import framed
from .forms import Form
from .widgets import Broad, Group, Icon, Line, Mark, Panel, Switch, Tile, button, label

# The size of the picture before the name, and where the words begin behind it.
BADGE = 28
INSET = BADGE + 12


class Arrow(QAbstractButton):
    """Opens and closes the choices of one part."""

    def __init__(self, strName: str, fncAction: Callable[[], object]) -> None:
        """An arrow that points right, or down while the choices are open."""
        super().__init__()
        self.setFixedSize(26, 26)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(shown(f"Choices for {strName}"))
        self.clicked.connect(lambda: fncAction())

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the arrow, on a round ground under the mouse and with a ring for the keyboard."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else Qt.PenStyle.NoPen)
        pntCanvas.setBrush(theme.color("raised") if self.underMouse() else Qt.BrushStyle.NoBrush)
        pntCanvas.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        strIcon = "chevron-down" if self.isChecked() else "chevron-right"
        pntCanvas.drawPixmap(4, 4, theme.icon(strIcon, "soft", 18, self.devicePixelRatioF()))


class Fold(Panel):
    """Something that can be on or off: its switch, and its choices only while it is on.

    On a shelf with others its choices stay behind an arrow, with the most important one beside it.
    """

    def __init__(
        self,
        objBridge: Bridge,
        strTitle: str,
        strText: str,
        blnOn: bool,
        fncChanged: Callable[[bool], None],
        *,
        tupBadge: tuple[str, str] | None = None,
        fncSays: Callable[[], str] | None = None,
    ) -> None:
        """Starts a part that opens when its switch is turned on. ``fncSays`` gives its value for the shelf."""
        super().__init__()
        self.objBridge = objBridge
        self._fncSays = fncSays
        self._blnOpen = fncSays is None
        self.chkPower = Switch(strTitle, blnOn)
        self.chkPower.setAccessibleDescription(shown(strText))
        self.lblSays = label("", "soft", blnWrap=False)
        self.btnArrow = Arrow(strTitle, self._press)
        wgtEnd: QWidget = self.chkPower
        if fncSays is not None:
            wgtEnd = QWidget()
            wgtEnd.setFocusProxy(self.chkPower)
            layEnd = QHBoxLayout(wgtEnd)
            layEnd.setContentsMargins(0, 0, 0, 0)
            layEnd.setSpacing(8)
            layEnd.addWidget(self.lblSays)
            layEnd.addWidget(self.btnArrow)
            layEnd.addWidget(self.chkPower)
            objBridge.sigSettings.connect(self._tell)
        self.wgtMark = wgtBadge = Mark(tupBadge[0], blnOn, BADGE) if tupBadge else None
        self.wgtHead = Line(strTitle, strText, wgtEnd, wgtLead=wgtBadge)
        self.wgtHead.lblName.setProperty("role", "fold")
        self.add(self.wgtHead)
        self.pnlInside = Form(objBridge, blnPlain=True)
        if wgtBadge is not None:
            self.pnlInside.layOuter.setContentsMargins(INSET, 0, 0, 0)
        self.add(self.pnlInside, blnJoined=True)
        if fncSays is not None:
            self.wgtHead.installEventFilter(self)
        self._lay(blnOn)

        def flip(blnNow: bool) -> None:
            """Opens or closes the part and passes on the choice."""
            fncChanged(blnNow)
            self._blnOpen = True
            self._lay(blnNow)
            objBridge.save_soon()

        self.chkPower.toggled.connect(flip)

    def _lay(self, blnOn: bool) -> None:
        """Shows what belongs to a part that is on, or off."""
        self.pnlInside.setVisible(blnOn and self._blnOpen)
        if self.wgtMark is not None:
            self.wgtMark.light(blnOn)
        blnChoices = blnOn and self._fncSays is not None and not self.pnlInside.blnNothing
        self.btnArrow.setVisible(blnChoices)
        self.btnArrow.setChecked(self._blnOpen)
        self.wgtHead.setCursor(Qt.CursorShape.PointingHandCursor if blnChoices else Qt.CursorShape.ArrowCursor)
        self._tell()

    def _tell(self) -> None:
        """Shows the value beside the arrow. While the choices are open they say it themselves."""
        strSays = self._fncSays() if self._fncSays is not None and self.chkPower.isChecked() and not self._blnOpen else ""
        self.lblSays.setText(shown(strSays))
        self.lblSays.setVisible(bool(strSays))

    def _press(self) -> None:
        """Opens or closes the choices."""
        self._blnOpen = not self._blnOpen
        self._lay(self.chkPower.isChecked())

    def reveal(self) -> None:
        """Opens the choices, for example because the search found one of them."""
        self._blnOpen = True
        self._lay(self.chkPower.isChecked())

    def eventFilter(self, objWatched: QObject, evtQt: QEvent) -> bool:
        """The whole line opens the choices, not only its arrow."""
        if objWatched is self.wgtHead and evtQt.type() == QEvent.Type.MouseButtonRelease and self.btnArrow.isVisible():
            self._press()
            return True
        return super().eventFilter(objWatched, evtQt)

    def show_as(self, blnOn: bool) -> None:
        """Shows the switch as it is now, when something else than a click changed it."""
        if self.chkPower.isChecked() != blnOn:
            self.chkPower.blockSignals(True)
            self.chkPower.setChecked(blnOn)
            self.chkPower.dblPlace = float(blnOn)
            self.chkPower.blockSignals(False)
        self._lay(blnOn)

    def paintEvent(self, evtQt: QPaintEvent) -> None:
        """Paints the card. On a shelf that is there already."""
        if self._fncSays is None:
            super().paintEvent(evtQt)


class FeatureForm(Fold):
    """An optional part of the app. With ``lstPoints`` it fills the page with an invitation while it is off."""

    def __init__(
        self,
        objBridge: Bridge,
        strFeatureId: str,
        fncAfter: Callable[[bool], None] | None = None,
        strTitle: str = "",
        *,
        fncSays: Callable[[], str] | None = None,
        lstPoints: Sequence[tuple[str, str]] = (),
    ) -> None:
        """Starts the part for one feature, with the words from the list of features."""
        from ..core.features import BY_ID

        self.strFeatureId = strFeatureId
        self.wgtInvite: Invite | None = None
        objFeature = BY_ID[strFeatureId]
        dicFeatures = objBridge.objEngine.settings.dicFeatures

        def flip(blnOn: bool) -> None:
            """Turns the feature on or off."""
            dicFeatures[strFeatureId] = blnOn
            if fncAfter is not None:
                fncAfter(blnOn)

        super().__init__(
            objBridge,
            strTitle or objFeature.strTitle,
            objFeature.strHelp,
            bool(dicFeatures.get(strFeatureId)),
            flip,
            tupBadge=BADGES[strFeatureId],
            fncSays=fncSays,
        )
        self.wgtClosed = Closed(objBridge, objFeature.strSwitch)
        self.add(self.wgtClosed, blnJoined=True)
        # It belongs right below the switch.
        self._layColumn.removeWidget(self.wgtClosed)
        self._layColumn.insertWidget(1, self.wgtClosed)
        if lstPoints:
            strName, strHelp = strTitle or objFeature.strTitle, objFeature.strHelp
            self.wgtInvite = Invite(BADGES[strFeatureId], strName, strHelp, lstPoints, self.chkPower.click)
            self.add(self.wgtInvite)
            self._lay(self.chkPower.isChecked())

    def _lay(self, blnOn: bool) -> None:
        """Shows the invitation in place of the switch while the feature is off."""
        super()._lay(blnOn)
        if self.wgtInvite is not None:
            self.wgtHead.setVisible(blnOn)
            self.wgtInvite.setVisible(not blnOn)

    @property
    def usable(self) -> bool:
        """Says if it is on and nothing keeps it closed."""
        return self.chkPower.isChecked() and self.wgtClosed.isHidden()

    def showEvent(self, evtShown: QShowEvent) -> None:
        """Looks again each time it comes into view. Another page or the control panel can turn a feature on too."""
        self.show_as(bool(self.objBridge.objEngine.settings.dicFeatures.get(self.strFeatureId)))
        self.wgtClosed.refresh()
        super().showEvent(evtShown)


class Invite(Broad):
    """Stands where a whole page would be while its feature is off: what it is, what it brings, and one button."""

    def __init__(
        self,
        tupBadge: tuple[str, str],
        strTitle: str,
        strText: str,
        lstPoints: Sequence[tuple[str, str]],
        fncOn: Callable[[], object],
    ) -> None:
        """Puts everything in the middle, with room around it."""
        super().__init__()
        layMain = QVBoxLayout(self)
        layMain.setSpacing(0)
        enmMiddle = Qt.AlignmentFlag.AlignHCenter
        layMain.addSpacing(44)
        layMain.addWidget(Tile(*tupBadge, 72), 0, enmMiddle)
        layMain.addSpacing(18)
        lblTitle, lblText = label(strTitle, "title"), label(strText, "lead")
        for lblOne in (lblTitle, lblText):
            lblOne.setAlignment(enmMiddle)
        layMain.addWidget(lblTitle)
        layMain.addSpacing(4)
        layMain.addWidget(lblText)
        layMain.addSpacing(24)
        wgtPoints = QWidget()
        layPoints = Flow(wgtPoints, 26, blnMiddle=True)
        for strIcon, strWords in lstPoints:
            wgtPoint = QWidget()
            layPoint = QHBoxLayout(wgtPoint)
            layPoint.setContentsMargins(0, 0, 0, 0)
            layPoint.setSpacing(8)
            layPoint.addWidget(Icon(strIcon, "ink", 18))
            layPoint.addWidget(label(strWords, blnWrap=False))
            layPoints.addWidget(wgtPoint)
        layMain.addWidget(wgtPoints)
        layMain.addSpacing(28)
        btnOn = button("Turn on", fncOn, "primary")
        btnOn.setAccessibleName(shown(f"Turn on {strTitle}"))
        btnOn.setMinimumWidth(150)
        layMain.addWidget(btnOn, 0, enmMiddle)
        layMain.addSpacing(48)


class Shelf(Group):
    """Several parts on one card under a common heading, each with its switch."""

    def feature(
        self,
        objBridge: Bridge,
        strFeatureId: str,
        fncSays: Callable[[], str],
        fncAfter: Callable[[bool], None] | None = None,
    ) -> Form:
        """Adds a feature. Gives the form for its choices."""
        pnlPart = FeatureForm(objBridge, strFeatureId, fncAfter, fncSays=fncSays)
        self.add(pnlPart)
        return pnlPart.pnlInside
