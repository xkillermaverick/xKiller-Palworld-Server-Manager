"""The tab with the points of the players and the shop: what each pack costs and holds, and who has how much."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLineEdit

from ..core import giving, text
from ..core.language import Name, shown
from ..core.parts import rewards
from ..core.settings import Pack
from .folds import FeatureForm
from .giving import Goods, amount
from .widgets import Ask, Line, Pane, Picked, Switch, Table, button

if TYPE_CHECKING:
    from ..core.parts.rewards import Purse, Rewards
    from .window import Window


class PackForm(Goods):
    """One pack of the shop, new or to change."""

    def __init__(self, frmWindow: Window, objPack: Pack | None = None) -> None:
        """Shows what is in the pack already."""
        super().__init__(frmWindow, "Change the pack" if objPack else "A new pack", "Save")
        objPack = objPack or Pack(intPrice=100)
        self.strId = objPack.strId
        self.txtName = QLineEdit(objPack.strName)
        self.txtName.setMaxLength(40)
        self.numPrice = amount(rewards.MOST_PRICE, objPack.intPrice)
        self.chkOnce = Switch("Once for each player", objPack.blnOnce)
        self.numWait = amount(rewards.MOST_WAIT, objPack.intWait)
        for intPlace, wgtLine in enumerate(
            (
                Line("Name", "", self.txtName),
                Line("Price", "0 makes it a present.", self.numPrice),
                Line("Once for each player", "", self.chkOnce),
                Line("Again after", "In hours.", self.numWait),
            )
        ):
            self.layFields.insertWidget(intPlace, wgtLine)
        for strItem, intCount in objPack.dicItems.items():
            self.add_item(strItem, intCount)
        for strPal, intLevel in objPack.dicPals.items():
            self.add_pal(strPal, intLevel)
        self.numExp.setValue(objPack.intExp)
        self.numPoints.setValue(objPack.intPoints)
        self.numAncient.setValue(objPack.intAncient)

    @property
    def pack(self) -> Pack:
        """What was put together."""
        objGift = self.gift
        return Pack(
            self.strId,
            self.txtName.text(),
            self.numPrice.value(),
            objGift.dicItems,
            dict(objGift.lstPals),
            objGift.intExp,
            objGift.intPoints,
            objGift.intAncient,
            self.chkOnce.isChecked(),
            self.numWait.value(),
        )

    def accept(self) -> None:
        """Keeps the pack. What does not fit is said right here."""
        try:
            rewards.put(self.frmWindow.objEngine, self.pack)
        except ValueError as excError:
            self.problem(str(excError))
            return
        Ask.accept(self)


class RewardsTab:
    """Fills the tab on the Players page."""

    def __init__(self, frmWindow: Window, wgtPane: Pane) -> None:
        """Builds the switch, the shop and the list of points."""
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        objOptions = self.objEngine.settings.objRewards
        self.pnlForm = FeatureForm(self.objBridge, "rewards", lambda _blnOn: self.refresh())
        pnlInside = self.pnlForm.pnlInside
        pnlInside.number("Points for an hour", "", objOptions, "intHour")
        pnlInside.number("Points for the first visit of a day", "", objOptions, "intDay")
        self.wgtNeeds = Line("PalDefender", giving.NEEDED, button("Open PalDefender", lambda: frmWindow.open("paldefender")))
        pnlInside.add(self.wgtNeeds)
        self.tblPacks = Table(
            [
                ("In the shop", lambda objPack: Name(objPack.strName), lambda objPack: objPack.strName.lower()),
                ("Price", lambda objPack: f"{objPack.intPrice:,}", lambda objPack: objPack.intPrice),
                ("What is in it", lambda objPack: rewards.gift(objPack).words, None),
            ],
            "The shop is empty.",
            strIcon="gift",
            intHeight=260,
            strName="In the shop",
        )
        pnlInside.add(self.tblPacks)
        pnlInside.add(
            Picked(
                self.tblPacks,
                "Players type !points, !shop and !buy in the game.",
                button("Change", lambda: self._edit(self.tblPacks.current)),
                button("Remove", self._remove, "danger"),
                lstAlways=[button("Add a pack", lambda: self._edit(None))],
            ),
            blnJoined=True,
        )
        self.tblPurses = Table(
            [
                ("Name", lambda objPurse: Name(objPurse.strName) or "No name", lambda objPurse: objPurse.strName.lower()),
                ("Points", lambda objPurse: f"{int(objPurse.dblPoints):,}", lambda objPurse: objPurse.dblPoints),
                ("Player ID", lambda objPurse: objPurse.strUserId, None),
            ],
            "Nobody has points yet.",
            strIcon="users",
            intHeight=320,
            strName="Points",
            fncFace=lambda objPurse: (objPurse.strName or "?", objPurse.strUserId),
        )
        pnlInside.add(self.tblPurses)
        pnlInside.add(
            Picked(self.tblPurses, "Choose a player to change their points.", button("Change points", self._points)),
            blnJoined=True,
        )
        wgtPane.layColumn.addWidget(self.pnlForm)

    @property
    def _rewards(self) -> Rewards | None:
        """The part that counts, while it is turned on."""
        return self.objEngine.objFeatures.get("rewards")

    def refresh(self) -> None:
        """Shows what is in the shop now and who has how much."""
        self.wgtNeeds.setVisible(not giving.ready(self.objEngine))
        self.tblPacks.fill(list(self.objEngine.settings.objRewards.lstPacks))
        objRewards = self._rewards
        lstPurses = list(objRewards.dicPurses.values()) if objRewards else []
        self.tblPurses.fill(sorted(lstPurses, key=lambda objPurse: -objPurse.dblPoints))

    def _edit(self, objPack: Pack | None) -> None:
        """Opens a pack, or a new one."""
        if PackForm(self.frmWindow, objPack).exec():
            self.refresh()

    def _remove(self) -> None:
        """Takes the chosen pack out of the shop."""
        objPack: Pack = self.tblPacks.current
        if Ask.sure(self.frmWindow, f"Remove {objPack.strName}?", "", "Remove", blnDanger=True):
            rewards.take_away(self.objEngine, objPack.strId)
            self.refresh()

    def _points(self) -> None:
        """Changes how many points the chosen player has."""
        objPurse: Purse = self.tblPurses.current
        frmDialog = Ask(
            self.frmWindow, f"Points of {objPurse.strName}", text.count(int(objPurse.dblPoints), "point"), "Save"
        )
        numPoints = amount(rewards.MOST_PRICE, int(objPurse.dblPoints))
        frmDialog.layFields.addWidget(Line("Points", "", numPoints))
        numPoints.setAccessibleName(shown("Points"))
        if frmDialog.exec() and (objRewards := self._rewards) is not None:
            objRewards.set_points(objPurse.strUserId, numPoints.value())
            self.refresh()
