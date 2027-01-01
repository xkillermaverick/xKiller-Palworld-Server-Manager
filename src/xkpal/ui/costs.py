"""What each server costs and earns in a month, in one window."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QScrollArea, QWidget

from ..core import text
from ..core.language import Name, shown
from ..core.linked.costs import Use, shares
from .forms import Decimal
from .widgets import Ask, Group, Line, Page, label, set_role

if TYPE_CHECKING:
    from ..core.parts.servers import Servers
    from .window import Window

_MOST = 1_000_000


class CostsWindow(Ask):
    """The prices somebody types, and what is left of them."""

    def __init__(self, frmWindow: Window, objPart: Servers) -> None:
        """Starts with what was typed before, and asks the servers what they used."""
        super().__init__(
            frmWindow, "Costs and earnings", "A month, shared by what each server used in the last 7 days.", "Done"
        )
        self.objPart, self.objCosts = objPart, objPart.objBook.costs
        self._lstUse: list[Use] = []
        self._dicLeft: dict[str, QLabel] = {}
        self._dicHelp: dict[str, Line] = {}
        self.btnBack.hide()
        self.setMinimumSize(700, 620)
        wgtInside = Page("")
        self.pnlServers, self.pnlComputers = Group("Servers"), Group("Computers")
        wgtInside.add(self.pnlServers)
        wgtInside.add(self.pnlComputers)
        wgtInside.finish()
        wgtRoll = QScrollArea()
        wgtRoll.setWidgetResizable(True)
        wgtRoll.setFrameShape(QScrollArea.Shape.NoFrame)
        wgtRoll.setWidget(wgtInside)
        self.layFields.addWidget(wgtRoll, 1)
        self.pnlServers.add(label("Asking the servers", "soft"))
        frmWindow.objBridge.run(objPart.used, self.draw)

    def draw(self, lstUse: list[Use]) -> None:
        """Draws a line for each server and each computer."""
        self._lstUse = lstUse
        self.pnlServers.empty()
        self.pnlComputers.empty()
        for objUse in lstUse:
            numPrice = self._field(
                f"Price of {objUse.strTitle}",
                self.objCosts.dicPrices.get(objUse.strId, 0.0),
                lambda dblIs, strId=objUse.strId: self._keep(self.objCosts.dicPrices, strId, dblIs),
            )
            lblLeft = label("", "name", blnWrap=False)
            wgtEnd = QWidget()
            layEnd = QHBoxLayout(wgtEnd)
            layEnd.setContentsMargins(0, 0, 0, 0)
            layEnd.setSpacing(12)
            layEnd.addWidget(lblLeft)
            layEnd.addWidget(numPrice)
            wgtLine = Line(Name(objUse.strTitle), "", wgtEnd)
            self._dicLeft[objUse.strId], self._dicHelp[objUse.strId] = lblLeft, wgtLine
            self.pnlServers.add(wgtLine)
        for strWhere in sorted({objUse.strWhere for objUse in lstUse}):
            varName = Name(strWhere) if strWhere else "This computer"
            for strWhat, dicWhere in (("Rent", self.objCosts.dicRents), ("Watts it draws", self.objCosts.dicWatts)):
                numOne = self._field(
                    strWhat,
                    dicWhere.get(strWhere, 0.0),
                    lambda dblIs, dicWhere=dicWhere, strWhere=strWhere: self._keep(dicWhere, strWhere, dblIs),
                )
                self.pnlComputers.add(Line(strWhat, varName, numOne))
        self.pnlComputers.add(
            Line(
                "Price of a kilowatt-hour",
                "",
                self._field("Price of a kilowatt-hour", self.objCosts.dblPower, self._power, 4),
            )
        )
        txtMoney = QLineEdit(self.objCosts.strMoney)
        txtMoney.setMaxLength(4)
        txtMoney.setMaximumWidth(80)
        txtMoney.setAccessibleName(shown("Currency"))
        txtMoney.textChanged.connect(self._money)
        self.pnlComputers.add(Line("Currency", "", txtMoney))
        self.show_sums()

    @staticmethod
    def _field(strName: str, dblIs: float, fncKeep: Callable[[float], None], intDigits: int = 2) -> Decimal:
        """A field for an amount."""
        numOne = Decimal()
        numOne.setDecimals(intDigits)
        numOne.setRange(0, _MOST)
        numOne.setValue(dblIs)
        numOne.setAccessibleName(shown(strName))
        numOne.valueChanged.connect(fncKeep)
        return numOne

    def _keep(self, dicWhere: dict[str, float], strId: str, dblIs: float) -> None:
        """Takes an amount. 0 is the same as nothing."""
        dicWhere[strId] = dblIs
        if not dblIs:
            del dicWhere[strId]
        self._changed()

    def _power(self, dblIs: float) -> None:
        """Takes the price of electricity."""
        self.objCosts.dblPower = dblIs
        self._changed()

    def _money(self, strSign: str) -> None:
        """Takes the sign of the currency."""
        self.objCosts.strMoney = strSign.strip()
        self._changed()

    def _changed(self) -> None:
        """Saves, and works it out again."""
        self.objPart.objBook.keep_costs()
        self.show_sums()

    def _amount(self, dblIs: float) -> str:
        """An amount of money."""
        return f"{'-' if dblIs < 0 else ''}{self.objCosts.strMoney}{abs(dblIs):,.2f}"

    def show_sums(self) -> None:
        """Writes what each one costs and what is left of its price."""
        dicCosts = shares(self._lstUse, self.objCosts)
        for objUse in self._lstUse:
            dblCost = dicCosts[objUse.strId]
            dblLeft = self.objCosts.dicPrices.get(objUse.strId, 0.0) - dblCost
            strUse = f"{objUse.dblCpu:.0f} % · {shown(text.size(round(objUse.dblMemory)))}"
            lblHelp = self._dicHelp[objUse.strId].lblHelp
            lblHelp.setText(f"{shown(f'Costs {self._amount(dblCost)}')} · {strUse}")
            lblHelp.show()
            lblLeft = self._dicLeft[objUse.strId]
            lblLeft.setText(f"{'+' if dblLeft > 0 else ''}{self._amount(dblLeft)}")
            set_role(lblLeft, "good" if dblLeft >= 0 else "bad")
